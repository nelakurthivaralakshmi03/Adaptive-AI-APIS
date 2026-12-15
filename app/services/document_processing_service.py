import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import func, text

from app.database.connection import SessionLocal
from app.models.document_models import (
    ProcessingJob, Subject, SyllabusDocument, SyllabusLearningOutcome, SyllabusTopic, SyllabusUnit,
    Textbook, TextbookChunk, TopicChunkMapping,
)
from app.services.embedding_service import calculate_similarity, generate_embeddings
from app.services.faiss_service import create_faiss_index
from app.services.pdf_extraction import extract_pdf_pages
from app.services.syllabus_extraction import extract_syllabus_image
from app.services.text_chunking import split_into_chunks


RELEVANCE_THRESHOLD = 0.35


def completed_job_version(job_id):
    with SessionLocal() as db:
        return (
            db.query(Textbook.version)
            .join(ProcessingJob, ProcessingJob.textbook_id == Textbook.textbook_id)
            .filter(ProcessingJob.job_id == job_id, ProcessingJob.job_status == "COMPLETED")
            .scalar()
        )


def process_document_job(job_id, subject_code, subject_name,
                         textbook_path, syllabus_path, textbook_hash, report):
    version = completed_job_version(job_id)
    if version is not None:
        return version

    started_at = datetime.now(timezone.utc)
    report("EXTRACTING_SYLLABUS_IMAGE", 10)
    extraction = extract_syllabus_image(syllabus_path)
    syllabus_text = extraction["full_text"]
    if not syllabus_text.strip():
        raise ValueError("No text could be extracted from the syllabus image.")

    report("IDENTIFYING_SYLLABUS_TOPICS", 20)
    units = extraction["units"]
    if not units:
        headings = [item["text"] for item in extraction["findings"]
                    if item["kind"] == "unit_heading_review"]
        if headings:
            raise ValueError(f"Syllabus unit headings require review: {'; '.join(headings)}")
        raise ValueError("No syllabus units detected.")
    topics = [topic for unit in units for topic in unit["topics"]]
    if not topics:
        raise ValueError("No syllabus topics were detected from the image.")

    report("EXTRACTING_TEXTBOOK_PDF", 30)
    textbook = extract_pdf_pages(textbook_path)
    report("CREATING_TEXTBOOK_CHUNKS", 45)
    chunks = split_into_chunks(textbook["extracted_pages"], chunk_size=700, overlap=100)
    if not chunks:
        raise ValueError("No usable textbook chunks were generated.")

    report("GENERATING_EMBEDDINGS", 55)
    topic_embeddings = generate_embeddings(topics)
    chunk_embeddings = generate_embeddings([chunk["chunk_text"] for chunk in chunks])

    report("MATCHING_SYLLABUS_TOPICS", 70)
    scores = calculate_similarity(chunk_embeddings, topic_embeddings)
    matches = [
        (index, topic_indexes)
        for index, row in enumerate(scores)
        if len(topic_indexes := np.flatnonzero(row >= RELEVANCE_THRESHOLD))
    ]
    if not matches:
        raise ValueError("No relevant textbook chunks found.")

    return persist_results(
        job_id, subject_code, subject_name, textbook_path, syllabus_path,
        textbook_hash, textbook["total_pages"], syllabus_text, units, chunks,
        chunk_embeddings, scores, matches, started_at, report,
        extraction_findings=extraction["findings"],
    )


def persist_results(job_id, subject_code, subject_name, textbook_path, syllabus_path,
                    textbook_hash, total_pages, syllabus_text, units, chunks,
                    embeddings, scores, matches, started_at, report, *, extraction_findings=None):
    index_root = Path(os.getenv("FAISS_DIRECTORY", "faiss_storage")).resolve()
    index_path = index_root / subject_code / "jobs" / str(job_id) / "index.faiss"
    staged_path = index_path.with_suffix(".staged")
    report("PREPARING_FAISS_INDEX", 82)
    indexes = [index for index, _ in matches]
    # Index IDs are stable per job. PostgreSQL records the corresponding IDs.
    vector_ids = [chunks[index]["chunk_number"] for index in indexes]

    try:
        create_faiss_index(embeddings[indexes], vector_ids, str(staged_path))
        report("SAVING_POSTGRESQL_DATA", 92)
        with SessionLocal.begin() as db:
            # Serialize version allocation and subject creation for this code.
            db.execute(
                text("SELECT pg_advisory_xact_lock(18683, hashtext(:code))"),
                {"code": subject_code},
            )
            subject = db.query(Subject).filter_by(subject_code=subject_code).one_or_none()
            if subject is None:
                subject = Subject(subject_code=subject_code, subject_name=subject_name)
                db.add(subject)
                db.flush()
            elif subject.subject_name.upper() != subject_name:
                raise ValueError(f"Subject {subject_code} already has a different name.")

            textbook_version = db.query(func.max(Textbook.version)).filter_by(
                subject_id=subject.subject_id,
            ).scalar()
            syllabus_version = db.query(func.max(SyllabusDocument.version)).filter_by(
                subject_id=subject.subject_id,
            ).scalar()
            version = max(textbook_version or 0, syllabus_version or 0) + 1

            textbook = Textbook(
                subject_id=subject.subject_id, file_name=Path(textbook_path).name,
                file_path=textbook_path, file_hash=textbook_hash, total_pages=total_pages,
                version=version, processing_status="COMPLETED",
            )
            syllabus = SyllabusDocument(
                subject_id=subject.subject_id, file_name=Path(syllabus_path).name,
                file_path=syllabus_path, extracted_text=syllabus_text,
                extraction_findings=extraction_findings,
                version=version, processing_status="COMPLETED",
            )
            db.add_all([textbook, syllabus])
            db.flush()

            topic_records = []
            for unit_data in units:
                unit = SyllabusUnit(
                    syllabus=syllabus, unit_number=unit_data["unit_number"],
                    unit_title=unit_data["unit_title"],
                    unit_description=unit_data["unit_description"],
                    period_count=unit_data.get("period_count"),
                )
                db.add(unit)
                for order, outcome in enumerate(unit_data.get("learning_outcomes", ()), 1):
                    db.add(SyllabusLearningOutcome(
                        unit=unit, outcome_order=order, outcome_text=outcome,
                    ))
                for order, name in enumerate(unit_data["topics"], 1):
                    topic = SyllabusTopic(unit=unit, topic_name=name, topic_order=order)
                    db.add(topic)
                    topic_records.append(topic)

            for (index, topic_indexes), vector_id in zip(matches, vector_ids):
                chunk = TextbookChunk(
                    textbook=textbook, **chunks[index],
                    faiss_vector_id=vector_id, faiss_index_name=str(index_path),
                    relevance_score=float(scores[index, topic_indexes].max()),
                )
                db.add(chunk)
                for topic_index in topic_indexes:
                    db.add(TopicChunkMapping(
                        chunk=chunk, topic=topic_records[topic_index],
                        relevance_score=float(scores[index, topic_index]),
                    ))

            db.add(ProcessingJob(
                job_id=job_id, subject_id=subject.subject_id,
                textbook_id=textbook.textbook_id, syllabus_id=syllabus.syllabus_id,
                job_status="COMPLETED", current_stage="COMPLETED",
                progress_percentage=100, started_at=started_at,
                completed_at=datetime.now(timezone.utc),
            ))
            db.flush()
            os.replace(staged_path, index_path)
        return version
    except Exception:
        # A lost connection during COMMIT can hide a successful commit.
        # Verify the outcome before removing an index that committed rows may reference.
        version = completed_job_version(job_id)
        if version is not None:
            return version
        index_path.unlink(missing_ok=True)
        raise
    finally:
        staged_path.unlink(missing_ok=True)

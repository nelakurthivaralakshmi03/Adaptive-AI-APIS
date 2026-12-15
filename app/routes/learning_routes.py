from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database.connection import get_db
from app.models.document_models import Subject, SyllabusDocument, SyllabusUnit


router = APIRouter(prefix="/api/v1/subjects", tags=["Student APIs"])


@router.get("/{subject_code}/topics")
def get_subject_topics(subject_code: str, db: Session = Depends(get_db)):
    syllabus = db.scalars(
        select(SyllabusDocument)
        .join(SyllabusDocument.subject)
        .where(
            Subject.subject_code == subject_code.strip().upper(),
            SyllabusDocument.processing_status == "COMPLETED",
        )
        .order_by(SyllabusDocument.version.desc(), SyllabusDocument.syllabus_id.desc())
        .limit(1)
        .options(
            selectinload(SyllabusDocument.subject),
            selectinload(SyllabusDocument.units).selectinload(SyllabusUnit.topics),
        )
    ).one_or_none()
    if syllabus is None:
        raise HTTPException(404, "No processed syllabus found for this subject.")

    return {
        "subject_code": syllabus.subject.subject_code,
        "subject_name": syllabus.subject.subject_name,
        "syllabus_version": syllabus.version,
        "units": [
            {
                "unit_id": unit.unit_id,
                "unit_number": unit.unit_number,
                "unit_title": unit.unit_title,
                "topics": [
                    {"topic_id": topic.topic_id, "topic_name": topic.topic_name}
                    for topic in unit.topics
                ],
            }
            for unit in sorted(syllabus.units, key=lambda unit: unit.unit_number)
        ],
    }

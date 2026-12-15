import os
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.document_models import (
    ProcessingJob, Subject, SyllabusDocument, SyllabusTopic, SyllabusUnit, TextbookChunk,
    TopicChunkMapping,
)
from app.models.quiz_models import QuizAttempt, QuizUnitCompletion, UnitQuiz
from app.services.quiz_generation import QuizGenerationError, generate_questions


professor_router = APIRouter(prefix="/api/v1", tags=["Professor APIs"])
student_router = APIRouter(prefix="/api/v1", tags=["Student APIs"])
SubjectUnit = "/professor/subjects/{subject_code}/units/{unit_id}"


class QuizSettings(BaseModel):
    question_count: int = Field(ge=1, le=20)
    pass_percentage: int = Field(ge=0, le=100)


class StudentAccess(BaseModel):
    roll_number: Annotated[str, StringConstraints(
        strip_whitespace=True, pattern=r"^[Aa][0-9]{11}$",
    )]


class Submission(StudentAccess):
    answers: list[Annotated[int, Field(strict=True, ge=0, le=3)]] = Field(min_length=1, max_length=20)


def require_professor(x_professor_key: Annotated[str | None, Header()] = None):
    expected = os.getenv("QUIZ_PROFESSOR_KEY")
    if not expected:
        raise HTTPException(503, "Set QUIZ_PROFESSOR_KEY to enable professor quiz actions.")
    if not x_professor_key or not compare_digest(x_professor_key.encode(), expected.encode()):
        raise HTTPException(403, "A valid professor key is required.")


def find_unit(db, subject_code, unit_id):
    unit = db.scalar(
        select(SyllabusUnit)
        .join(SyllabusUnit.syllabus)
        .join(SyllabusDocument.subject)
        .where(SyllabusUnit.unit_id == unit_id,
               Subject.subject_code == subject_code.strip().upper(),
               SyllabusDocument.processing_status == "COMPLETED")
    )
    if unit is None:
        raise HTTPException(404, "Unit not found for this subject.")
    return unit


@professor_router.put(SubjectUnit + "/topics/{topic_id}/completion", dependencies=[Depends(require_professor)])
def complete_final_topic(subject_code: str, unit_id: int, topic_id: int,
                         db: Session = Depends(get_db)):
    unit = find_unit(db, subject_code, unit_id)
    if not unit.topics or unit.topics[-1].topic_id != topic_id:
        raise HTTPException(409, "Select the final topic in this unit to unlock quiz creation.")
    db.execute(insert(QuizUnitCompletion).values(unit_id=unit_id).on_conflict_do_nothing())
    db.commit()
    return {"unit_id": unit_id, "topic_id": topic_id, "quiz_creation_available": True}


def textbook_excerpts(db, unit):
    ranked = (
        select(TextbookChunk.chunk_id, TextbookChunk.chunk_text, TextbookChunk.page_start,
               TextbookChunk.page_end, SyllabusTopic.topic_name,
               TopicChunkMapping.relevance_score,
               func.row_number().over(
                   partition_by=SyllabusTopic.topic_id,
                   order_by=(TopicChunkMapping.relevance_score.desc(), TextbookChunk.chunk_id),
               ).label("rank"))
        .join(TopicChunkMapping, TopicChunkMapping.chunk_id == TextbookChunk.chunk_id)
        .join(SyllabusTopic, SyllabusTopic.topic_id == TopicChunkMapping.topic_id)
        .join(ProcessingJob, ProcessingJob.textbook_id == TextbookChunk.textbook_id)
        .where(SyllabusTopic.unit_id == unit.unit_id,
               ProcessingJob.syllabus_id == unit.syllabus_id,
               ProcessingJob.job_status == "COMPLETED")
        .subquery()
    )
    excerpts = {}
    rows = db.execute(select(ranked).where(ranked.c.rank <= 3).order_by(
        ranked.c.rank, ranked.c.relevance_score.desc(), ranked.c.chunk_id,
    ))
    remaining = int(os.getenv("QUIZ_EXCERPT_CHAR_LIMIT", "30000"))
    for row in rows:
        if row.chunk_id in excerpts:
            if row.topic_name not in excerpts[row.chunk_id]["topics"]:
                excerpts[row.chunk_id]["topics"].append(row.topic_name)
            continue
        if remaining <= 0:
            break
        excerpt = row.chunk_text[:remaining]
        excerpts[row.chunk_id] = {
            "chunk_id": row.chunk_id, "topics": [row.topic_name], "text": excerpt,
            "page_start": row.page_start, "page_end": row.page_end,
        }
        remaining -= len(excerpt)
    return excerpts


@professor_router.post(SubjectUnit + "/quizzes", status_code=201, dependencies=[Depends(require_professor)])
def create_quiz(subject_code: str, unit_id: int, settings: QuizSettings,
                db: Session = Depends(get_db)):
    unit = find_unit(db, subject_code, unit_id)
    if db.get(QuizUnitCompletion, unit_id) is None:
        raise HTTPException(409, "Mark the final topic complete before creating a quiz.")
    title = unit.unit_title
    excerpts = textbook_excerpts(db, unit)
    if not excerpts:
        raise HTTPException(409, "This unit has no matched textbook excerpts.")
    db.rollback()  # Release the database connection before requesting generation.
    try:
        questions = generate_questions(title, list(excerpts.values()), settings.question_count)
    except QuizGenerationError as error:
        raise HTTPException(502, str(error)) from error

    for question in questions:
        source = excerpts[question["source_chunk_id"]]
        question["source_pages"] = [source["page_start"], source["page_end"]]
        question["topics"] = source["topics"]
    quiz = UnitQuiz(unit_id=unit_id, pass_percentage=settings.pass_percentage, questions=questions)
    db.add(quiz)
    db.flush()
    quiz_id = quiz.quiz_id
    db.commit()
    return {"quiz_id": quiz_id, "unit_id": unit_id, **settings.model_dump()}


@student_router.get("/students/subjects/{subject_code}/quizzes")
def available_quizzes(subject_code: str, db: Session = Depends(get_db)):
    rows = db.execute(
        select(UnitQuiz.quiz_id, UnitQuiz.pass_percentage,
               func.jsonb_array_length(UnitQuiz.questions).label("question_count"),
               SyllabusUnit.unit_id, SyllabusUnit.unit_number, SyllabusUnit.unit_title,
               SyllabusDocument.version.label("syllabus_version"))
        .select_from(UnitQuiz)
        .join(SyllabusUnit, SyllabusUnit.unit_id == UnitQuiz.unit_id)
        .join(SyllabusUnit.syllabus)
        .join(SyllabusDocument.subject)
        .where(Subject.subject_code == subject_code.strip().upper())
        .order_by(SyllabusDocument.version.desc(), SyllabusUnit.unit_number, UnitQuiz.quiz_id)
    )
    return [dict(row._mapping) for row in rows]


def get_quiz(db, quiz_id):
    quiz = db.get(UnitQuiz, quiz_id)
    if quiz is None:
        raise HTTPException(404, "Quiz not found.")
    return quiz


@student_router.post("/students/quizzes/{quiz_id}/access")
def access_quiz(quiz_id: int, student: StudentAccess, db: Session = Depends(get_db)):
    quiz = get_quiz(db, quiz_id)
    return {
        "quiz_id": quiz_id,
        "roll_number": student.roll_number[-3:],
        "pass_percentage": quiz.pass_percentage,
        "questions": [
            {"question_number": number, "prompt": question["prompt"], "options": question["options"]}
            for number, question in enumerate(quiz.questions, 1)
        ],
    }


@student_router.post("/students/quizzes/{quiz_id}/submit")
def submit_quiz(quiz_id: int, submission: Submission, db: Session = Depends(get_db)):
    quiz = get_quiz(db, quiz_id)
    total = len(quiz.questions)
    if len(submission.answers) != total:
        raise HTTPException(422, f"Submit exactly {total} answer choices in question order.")
    incorrect = []
    for number, (question, selected) in enumerate(zip(quiz.questions, submission.answers), 1):
        correct = question["correct_index"]
        if selected != correct:
            incorrect.append({
                "question_number": number, "prompt": question["prompt"],
                "selected_answer": question["options"][selected],
                "correct_answer": question["options"][correct],
                "explanation": question["explanation"], "example": question["example"],
                "source_pages": question["source_pages"], "topics": question["topics"],
            })
    score = total - len(incorrect)
    result = {
        "quiz_id": quiz_id, "roll_number": submission.roll_number[-3:],
        "correct_count": score, "question_count": total,
        "score_percentage": round(score * 100 / total, 2),
        "pass_percentage": quiz.pass_percentage,
        "passed": score * 100 >= quiz.pass_percentage * total,
        "incorrect_answers": incorrect,
    }
    saved = db.scalar(
        insert(QuizAttempt)
        .values(quiz_id=quiz_id, registration_number=submission.roll_number.upper(), result=result)
        .on_conflict_do_nothing(index_elements=["quiz_id", "registration_number"])
        .returning(QuizAttempt.attempt_id)
    )
    if saved is None:
        raise HTTPException(409, "This roll number has already submitted the quiz.")
    db.commit()
    return result

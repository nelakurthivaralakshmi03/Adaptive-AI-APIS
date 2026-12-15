from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB

from app.database.connection import Base


class QuizUnitCompletion(Base):
    __tablename__ = "quiz_unit_completions"

    unit_id = Column(Integer, ForeignKey("syllabus_units.unit_id"), primary_key=True)


class UnitQuiz(Base):
    __tablename__ = "unit_quizzes"
    __table_args__ = (CheckConstraint("pass_percentage BETWEEN 0 AND 100"),)

    quiz_id = Column(Integer, primary_key=True)
    unit_id = Column(Integer, ForeignKey("syllabus_units.unit_id"), nullable=False, index=True)
    pass_percentage = Column(Integer, nullable=False)
    questions = Column(JSONB, nullable=False)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (UniqueConstraint("quiz_id", "registration_number"),)

    attempt_id = Column(Integer, primary_key=True)
    quiz_id = Column(Integer, ForeignKey("unit_quizzes.quiz_id"), nullable=False)
    registration_number = Column(String(12), nullable=False)
    result = Column(JSONB, nullable=False)

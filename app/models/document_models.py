
from sqlalchemy import (
    Column, Integer, BigInteger, String, Text,
    DateTime, Float, ForeignKey, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database.connection import Base


class Subject(Base):
    __tablename__ = "subjects"

    subject_id = Column(Integer, primary_key=True, index=True)
    subject_code = Column(String, unique=True, nullable=False)
    subject_name = Column(String, nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, server_default=func.now())

    textbooks = relationship("Textbook", back_populates="subject")
    syllabus_documents = relationship(
        "SyllabusDocument", back_populates="subject"
    )


class Textbook(Base):
    __tablename__ = "textbooks"

    textbook_id = Column(Integer, primary_key=True, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.subject_id"), nullable=False)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    file_hash = Column(String)
    total_pages = Column(Integer)
    version = Column(Integer, nullable=False)
    processing_status = Column(String, nullable=False)
    uploaded_at = Column(DateTime, server_default=func.now())

    subject = relationship("Subject", back_populates="textbooks")
    chunks = relationship("TextbookChunk", back_populates="textbook")


class SyllabusDocument(Base):
    __tablename__ = "syllabus_documents"

    syllabus_id = Column(Integer, primary_key=True, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.subject_id"), nullable=False)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    extracted_text = Column(Text)
    extraction_findings = Column(JSONB)
    version = Column(Integer, nullable=False)
    processing_status = Column(String, nullable=False)
    uploaded_at = Column(DateTime, server_default=func.now())

    subject = relationship("Subject", back_populates="syllabus_documents")
    units = relationship("SyllabusUnit", back_populates="syllabus")


class SyllabusUnit(Base):
    __tablename__ = "syllabus_units"

    unit_id = Column(Integer, primary_key=True, index=True)
    syllabus_id = Column(
        Integer, ForeignKey("syllabus_documents.syllabus_id"), nullable=False
    )
    unit_number = Column(Integer, nullable=False)
    unit_title = Column(String, nullable=False)
    unit_description = Column(Text)
    period_count = Column(Integer)

    syllabus = relationship("SyllabusDocument", back_populates="units")
    topics = relationship("SyllabusTopic", back_populates="unit",
                          order_by="SyllabusTopic.topic_order, SyllabusTopic.topic_id")
    learning_outcomes = relationship("SyllabusLearningOutcome", back_populates="unit",
                                     order_by="SyllabusLearningOutcome.outcome_order")


class SyllabusTopic(Base):
    __tablename__ = "syllabus_topics"
    __table_args__ = (UniqueConstraint("unit_id", "topic_order"),)

    topic_id = Column(Integer, primary_key=True, index=True)
    unit_id = Column(Integer, ForeignKey("syllabus_units.unit_id"), nullable=False)
    topic_name = Column(String, nullable=False)
    topic_order = Column(Integer)
    topic_description = Column(Text)
    keywords = Column(Text)

    unit = relationship("SyllabusUnit", back_populates="topics")
    mappings = relationship("TopicChunkMapping", back_populates="topic")


class SyllabusLearningOutcome(Base):
    __tablename__ = "syllabus_learning_outcomes"
    __table_args__ = (UniqueConstraint("unit_id", "outcome_order"),)

    outcome_id = Column(Integer, primary_key=True)
    unit_id = Column(Integer, ForeignKey("syllabus_units.unit_id"), nullable=False)
    outcome_order = Column(Integer, nullable=False)
    outcome_text = Column(Text, nullable=False)

    unit = relationship("SyllabusUnit", back_populates="learning_outcomes")


class TextbookChunk(Base):
    __tablename__ = "textbook_chunks"

    chunk_id = Column(BigInteger, primary_key=True, index=True)
    textbook_id = Column(Integer, ForeignKey("textbooks.textbook_id"), nullable=False)
    chunk_text = Column(Text, nullable=False)
    page_start = Column(Integer, nullable=False)
    page_end = Column(Integer, nullable=False)
    chunk_number = Column(Integer, nullable=False)
    faiss_vector_id = Column(BigInteger)
    faiss_index_name = Column(String)
    relevance_score = Column(Float)
    created_at = Column(DateTime, server_default=func.now())

    textbook = relationship("Textbook", back_populates="chunks")
    mappings = relationship("TopicChunkMapping", back_populates="chunk")


class TopicChunkMapping(Base):
    __tablename__ = "topic_chunk_mappings"

    mapping_id = Column(BigInteger, primary_key=True, index=True)
    topic_id = Column(Integer, ForeignKey("syllabus_topics.topic_id"), nullable=False)
    chunk_id = Column(BigInteger, ForeignKey("textbook_chunks.chunk_id"), nullable=False)
    relevance_score = Column(Float)
    created_at = Column(DateTime, server_default=func.now())

    topic = relationship("SyllabusTopic", back_populates="mappings")
    chunk = relationship("TextbookChunk", back_populates="mappings")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    job_id = Column(BigInteger, primary_key=True, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.subject_id"), nullable=False)
    textbook_id = Column(Integer, ForeignKey("textbooks.textbook_id"), nullable=False)
    syllabus_id = Column(Integer, ForeignKey("syllabus_documents.syllabus_id"), nullable=False)
    job_status = Column(String, nullable=False)
    current_stage = Column(String)
    progress_percentage = Column(Integer, nullable=False, default=0)
    error_message = Column(Text)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())

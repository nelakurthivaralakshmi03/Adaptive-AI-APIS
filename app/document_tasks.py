import logging
from contextlib import contextmanager

from sqlalchemy import text

from app.celery_app import celery_app
from app.database.connection import engine
from app.services.job_status_service import write_status


logger = logging.getLogger(__name__)


@contextmanager
def lock_job(job_id: int):
    # The session lock lasts through processing and the final database commit.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        acquired = connection.execute(
            text("SELECT pg_try_advisory_lock(:job_id)"), {"job_id": job_id}
        ).scalar_one()
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    connection.execute(
                        text("SELECT pg_advisory_unlock(:job_id)"), {"job_id": job_id}
                    )
                except Exception:
                    connection.invalidate()
                    logger.exception("Could not explicitly release job lock %s", job_id)


@celery_app.task(name="adaptivelearnai.process_documents")
def process_documents(job_id: int, subject_code: str, subject_name: str,
                      textbook_path: str, syllabus_path: str, textbook_hash: str):
    progress = 0

    def report(stage, percentage):
        nonlocal progress
        write_status(job_id, "PROCESSING", stage, percentage)
        progress = percentage

    lock_checked = False
    try:
        with lock_job(job_id) as acquired:
            lock_checked = True
            if not acquired:
                # Another delivery owns this job and will publish its status.
                return

            try:
                from app.services.document_processing_service import process_document_job

                version = process_document_job(
                    job_id, subject_code, subject_name,
                    textbook_path, syllabus_path, textbook_hash, report,
                )
            except Exception as error:
                write_status(
                    job_id, "FAILED", "FAILED", progress, error_message=str(error)
                )
                raise

            # The status API can read completion from PostgreSQL if this write fails.
            write_status(job_id, "COMPLETED", "COMPLETED", 100, version=version)
    except Exception as error:
        if not lock_checked:
            try:
                write_status(job_id, "FAILED", "FAILED", progress, error_message=str(error))
            except Exception:
                logger.exception("Could not save failure status for job %s", job_id)
        logger.exception("Document job %s failed", job_id)
        raise

import hashlib
import logging
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, File, HTTPException, UploadFile
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from app.database.connection import SessionLocal
from app.document_tasks import process_documents
from app.models.document_models import ProcessingJob, SyllabusDocument, Textbook
from app.services.job_status_service import read_status, write_status
from app.services.syllabus_extraction import PIPELINE_VERSION


router = APIRouter(prefix="/api/v1/documents", tags=["Professor APIs"])
logger = logging.getLogger(__name__)
MAX_FILE_SIZE = 100 * 1024 * 1024
FILE_SIGNATURES = {
    "pdf": b"%PDF-",
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff",
    "jpeg": b"\xff\xd8\xff",
}


def parse_filename(filename, document_type):
    extensions = "pdf" if document_type == "TEXTBOOK" else "png|jpg|jpeg"
    pattern = rf"(CSM[0-9]{{3}})_{document_type}_([A-Z0-9]+(?:[_-][A-Z0-9]+)*)\.({extensions})"
    match = re.fullmatch(pattern, filename or "", re.IGNORECASE | re.ASCII)
    if not match or len(filename) > 255:
        raise HTTPException(400, f"Invalid {document_type.lower()} filename.")
    code, name, extension = match.groups()
    return code.upper(), name.upper(), extension.lower()


def read_file(upload, extension):
    content = upload.file.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(413, f"{upload.filename} exceeds the 100 MB limit.")
    if not content.startswith(FILE_SIGNATURES[extension]):
        raise HTTPException(400, f"Invalid file format for {upload.filename}.")
    return content


def save_file(path, content):
    temporary_path = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def get_completed_status(job_id):
    with SessionLocal() as db:
        result = (
            db.query(Textbook.version, SyllabusDocument.extraction_findings)
            .select_from(Textbook)
            .join(ProcessingJob, ProcessingJob.textbook_id == Textbook.textbook_id)
            .join(SyllabusDocument, SyllabusDocument.syllabus_id == ProcessingJob.syllabus_id)
            .filter(ProcessingJob.job_id == job_id, ProcessingJob.job_status == "COMPLETED")
            .one_or_none()
        )
    if result is None:
        return None
    response = {
        "job_id": str(job_id), "status": "COMPLETED", "stage": "COMPLETED",
        "progress_percentage": 100, "version": result.version,
    }
    review = [finding for finding in (result.extraction_findings or [])
              if finding["kind"].endswith("_review")]
    if review:
        response["syllabus_review"] = review
    return response


@router.post("/upload", status_code=202)
def upload_documents(textbook: UploadFile = File(...), syllabus: UploadFile = File(...)):
    code, name, textbook_extension = parse_filename(textbook.filename, "TEXTBOOK")
    syllabus_code, syllabus_name, syllabus_extension = parse_filename(syllabus.filename, "SYLLABUS")
    if (code, name) != (syllabus_code, syllabus_name):
        raise HTTPException(400, "Textbook and syllabus subject codes and names must match.")

    textbook_content = read_file(textbook, textbook_extension)
    syllabus_content = read_file(syllabus, syllabus_extension)
    textbook_hash = hashlib.sha256(textbook_content).hexdigest()
    syllabus_hash = hashlib.sha256(syllabus_content).hexdigest()
    identity = f"{code}:{name}:{textbook_hash}:{syllabus_hash}:syllabus-v{PIPELINE_VERSION}"
    digest = hashlib.sha256(identity.encode()).digest()
    job_id = (int.from_bytes(digest[:8], "big") & ((1 << 62) - 1)) + (1 << 62)

    status_url = f"/api/v1/documents/jobs/{job_id}"
    try:
        status = read_status(job_id)
        if status and status["status"] == "COMPLETED":
            return {"job_id": str(job_id), "status": "COMPLETED", "status_url": status_url}

        directory = Path(os.getenv("UPLOAD_DIRECTORY", "uploads")).resolve() / code / str(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        textbook_path = directory / f"{code}_TEXTBOOK_{name}.pdf"
        syllabus_path = directory / f"{code}_SYLLABUS_{name}.{syllabus_extension}"
        if not textbook_path.is_file():
            save_file(textbook_path, textbook_content)
        if not syllabus_path.is_file():
            save_file(syllabus_path, syllabus_content)

        write_status(job_id, "PENDING", "QUEUED", 0, only_if_missing=True)
        process_documents.apply_async(
            args=[job_id, code, name, str(textbook_path), str(syllabus_path), textbook_hash],
            task_id=str(job_id),
        )
    except (RedisError, OperationalError) as error:
        logger.exception("Could not queue document job %s", job_id)
        raise HTTPException(503, "The document queue is unavailable. Retry the upload.") from error
    except OSError as error:
        logger.exception("Could not save uploads for job %s", job_id)
        raise HTTPException(500, "Could not save the uploaded documents.") from error

    return {"job_id": str(job_id), "status_url": status_url}


@router.get("/jobs/{job_id}")
def get_job_status(job_id: int):
    if not 0 < job_id < (1 << 63):
        raise HTTPException(404, "Processing job not found.")
    try:
        status = read_status(job_id)
    except RedisError:
        status = get_completed_status(job_id)
        if status is None:
            raise HTTPException(503, "Job status is temporarily unavailable.")
        return status

    if status and status["status"] in {"PENDING", "PROCESSING"}:
        if status["stage"] != "SAVING_POSTGRESQL_DATA":
            return status
    status = get_completed_status(job_id) or status
    if status is None:
        raise HTTPException(404, "Processing job not found.")
    return status

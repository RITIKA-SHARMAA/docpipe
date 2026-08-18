import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app import storage
from app.config import Settings, get_settings
from app.db import get_db
from app.models import Job, JobStatus
from app.pipeline import process_job
from app.schemas import JobCreated, JobResult, JobStatusResponse

app = FastAPI(
    title="DocPipe",
    version="0.1.0",
    summary="Upload a PDF, get OCR'd text back by job id.",
)

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def _load_job(db: Session, job_id: uuid.UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="job not found"
        )
    return job


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/documents",
    response_model=JobCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_document(
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File(description="PDF to process")],
) -> JobCreated:
    """Accept a PDF, store it, OCR it, and return its job id.

    Returns 202 because this is the contract the async version will keep. The
    OCR has in fact already finished by the time the response is written.
    """
    try:
        temp_path, _size = storage.stage_upload(file.file, settings.max_upload_bytes)
    except storage.NotAPdf as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except storage.UploadTooLarge as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)
        ) from exc

    job = Job(filename=file.filename or "upload.pdf", status=JobStatus.pending)
    db.add(job)
    try:
        db.commit()
        db.refresh(job)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    job.storage_path = str(storage.commit_upload(temp_path, settings.storage_dir, job.id))
    db.commit()

    process_job(db, job, settings)
    return JobCreated(job_id=job.id, status=job.status)


@app.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job(job_id: uuid.UUID, db: DbSession) -> Job:
    return _load_job(db, job_id)


@app.get("/jobs/{job_id}/result", response_model=JobResult)
def get_job_result(job_id: uuid.UUID, db: DbSession) -> JobResult:
    job = _load_job(db, job_id)
    if job.status is not JobStatus.completed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"job is {job.status.value}, result not available",
        )
    return JobResult(
        job_id=job.id, page_count=job.page_count, text=job.result_text or ""
    )

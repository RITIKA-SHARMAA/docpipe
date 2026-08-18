"""Job execution.

Synchronous and inline for now: `process_job` runs inside the POST /documents
request, so a job is terminal by the time the 202 is written. The status
transitions are still recorded so this function can move to a worker later
without changing the API or the schema.
"""

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Job, JobStatus
from app.ocr import OcrError, ocr_pdf

logger = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 2000


def process_job(db: Session, job: Job, settings: Settings) -> Job:
    """OCR the job's stored PDF and record the outcome. Never raises."""
    job.status = JobStatus.processing
    db.commit()

    try:
        text, page_count = ocr_pdf(
            Path(job.storage_path), settings.ocr_dpi, settings.ocr_language
        )
    except OcrError as exc:
        logger.warning("job %s failed: %s", job.id, exc)
        job.status = JobStatus.failed
        job.error = str(exc)[:MAX_ERROR_LENGTH]
    except Exception as exc:  # unexpected: still a failed job, not a 500
        logger.exception("job %s raised an unexpected error", job.id)
        job.status = JobStatus.failed
        job.error = f"unexpected error: {exc}"[:MAX_ERROR_LENGTH]
    else:
        job.status = JobStatus.completed
        job.result_text = text
        job.page_count = page_count
        job.error = None

    db.commit()
    db.refresh(job)
    return job

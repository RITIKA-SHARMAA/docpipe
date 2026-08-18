import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import JobStatus


class JobCreated(BaseModel):
    """202 body for POST /documents."""

    job_id: uuid.UUID
    status: JobStatus


class JobStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: JobStatus
    filename: str
    page_count: int | None
    error: str | None
    created_at: datetime
    updated_at: datetime


class JobResult(BaseModel):
    job_id: uuid.UUID
    page_count: int | None
    text: str

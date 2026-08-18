"""POST /documents"""

import uuid
from pathlib import Path

from app.models import Job, JobStatus
from tests.conftest import upload
from tests.pdf_factory import make_pdf


def test_upload_returns_202_with_job_id(client, sample_pdf, fake_ocr):
    fake_ocr()

    response = upload(client, sample_pdf)

    assert response.status_code == 202
    body = response.json()
    assert uuid.UUID(body["job_id"])
    assert body["status"] == "completed"


def test_upload_writes_job_row(client, db_session, sample_pdf, fake_ocr):
    text, page_count = fake_ocr()

    job_id = uuid.UUID(upload(client, sample_pdf).json()["job_id"])

    job = db_session.get(Job, job_id)
    assert job is not None
    assert job.status is JobStatus.completed
    assert job.filename == "sample.pdf"
    assert job.page_count == page_count
    assert job.result_text == text
    assert job.error is None
    assert job.created_at is not None
    assert job.updated_at >= job.created_at


def test_upload_saves_pdf_to_disk(client, db_session, sample_pdf, fake_ocr):
    fake_ocr()

    job_id = uuid.UUID(upload(client, sample_pdf).json()["job_id"])

    job = db_session.get(Job, job_id)
    stored = Path(job.storage_path)
    assert stored.name == f"{job_id}.pdf"
    assert stored.read_bytes() == sample_pdf


def test_upload_rejects_non_pdf(client, db_session, fake_ocr):
    fake_ocr()

    response = client.post(
        "/documents",
        files={"file": ("notes.txt", b"just some text", "text/plain")},
    )

    assert response.status_code == 400
    assert db_session.query(Job).count() == 0


def test_upload_rejects_empty_file(client):
    response = client.post(
        "/documents", files={"file": ("empty.pdf", b"", "application/pdf")}
    )

    assert response.status_code == 400


def test_upload_requires_a_file(client):
    assert client.post("/documents").status_code == 422


def test_upload_rejects_oversized_file(client, db_session, monkeypatch):
    # Shrink the limit on the cached Settings instance the app already holds,
    # rather than rebuilding it from the environment.
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_bytes", 100)

    response = upload(client, make_pdf(["X" * 500]))

    assert response.status_code == 413
    assert db_session.query(Job).count() == 0


def test_failed_ocr_records_error_and_still_returns_202(
    client, db_session, sample_pdf, failing_ocr
):
    message = failing_ocr()

    response = upload(client, sample_pdf)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "failed"

    job = db_session.get(Job, uuid.UUID(body["job_id"]))
    assert job.status is JobStatus.failed
    assert message in job.error
    assert job.result_text is None

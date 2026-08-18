"""GET /jobs/{id} and GET /jobs/{id}/result"""

import uuid

from app.models import Job, JobStatus
from tests.conftest import upload


def test_get_job_returns_status(client, sample_pdf, fake_ocr):
    _text, page_count = fake_ocr()
    job_id = upload(client, sample_pdf).json()["job_id"]

    response = client.get(f"/jobs/{job_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == job_id
    assert body["status"] == "completed"
    assert body["filename"] == "sample.pdf"
    assert body["page_count"] == page_count
    assert body["error"] is None
    assert body["created_at"] and body["updated_at"]
    assert "result_text" not in body, "status endpoint should not carry the text"


def test_get_job_reports_failure(client, sample_pdf, failing_ocr):
    message = failing_ocr()
    job_id = upload(client, sample_pdf).json()["job_id"]

    body = client.get(f"/jobs/{job_id}").json()

    assert body["status"] == "failed"
    assert message in body["error"]


def test_get_job_unknown_id_is_404(client):
    response = client.get(f"/jobs/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["detail"] == "job not found"


def test_get_job_malformed_id_is_422(client):
    assert client.get("/jobs/not-a-uuid").status_code == 422


def test_get_result_returns_text(client, sample_pdf, fake_ocr):
    text, page_count = fake_ocr()
    job_id = upload(client, sample_pdf).json()["job_id"]

    response = client.get(f"/jobs/{job_id}/result")

    assert response.status_code == 200
    body = response.json()
    assert body["job_id"] == job_id
    assert body["text"] == text
    assert body["page_count"] == page_count


def test_get_result_unknown_id_is_404(client):
    assert client.get(f"/jobs/{uuid.uuid4()}/result").status_code == 404


def test_get_result_is_409_when_failed(client, sample_pdf, failing_ocr):
    failing_ocr()
    job_id = upload(client, sample_pdf).json()["job_id"]

    response = client.get(f"/jobs/{job_id}/result")

    assert response.status_code == 409
    assert "failed" in response.json()["detail"]


def test_get_result_is_409_when_not_finished(client, db_session):
    """A job parked mid-flight — the shape the async version will produce."""
    job = Job(filename="pending.pdf", status=JobStatus.pending)
    db_session.add(job)
    db_session.commit()

    response = client.get(f"/jobs/{job.id}/result")

    assert response.status_code == 409
    assert "pending" in response.json()["detail"]

    job.status = JobStatus.processing
    db_session.commit()
    assert client.get(f"/jobs/{job.id}/result").status_code == 409

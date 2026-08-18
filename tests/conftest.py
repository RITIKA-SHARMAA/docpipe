import os
import shutil
import tempfile

# These must be set before anything under `app` is imported: the engine is
# built at import time and Settings is lru_cached.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://docpipe:docpipe@localhost:5432/docpipe_test",
)
if not TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError(
        "refusing to run: TEST_DATABASE_URL must name a database ending in "
        f"'_test' (got {TEST_DATABASE_URL!r}). The suite drops every table."
    )
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

_TEST_STORAGE = tempfile.mkdtemp(prefix="docpipe-test-storage-")
os.environ["STORAGE_DIR"] = _TEST_STORAGE

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import models  # noqa: E402,F401  (register the mapper)
from app.db import Base, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from tests.pdf_factory import make_pdf  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    """Build the schema once for the session, tear it down at the end."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    shutil.rmtree(_TEST_STORAGE, ignore_errors=True)


@pytest.fixture
def db_session():
    """A session inside a transaction that is rolled back after each test.

    `join_transaction_mode="create_savepoint"` means the application's own
    `commit()` calls resolve to savepoint releases, so committed rows are
    visible within the test but vanish when the outer transaction rolls back.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        # Deliberately does not close: the db_session fixture owns the lifecycle.
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def fake_ocr(monkeypatch):
    """Replace the OCR step with a deterministic stub.

    Most endpoint tests care about status transitions and HTTP contracts, not
    about Tesseract's accuracy. `test_ocr_pipeline.py` covers the real thing.
    """

    def _install(text: str = "PAGE ONE\n\nPAGE TWO", page_count: int = 2):
        def stub(path, dpi, language):
            assert path.exists(), "pipeline should be handed a stored file"
            return text, page_count

        monkeypatch.setattr("app.pipeline.ocr_pdf", stub)
        return text, page_count

    return _install


@pytest.fixture
def failing_ocr(monkeypatch):
    def _install(message: str = "tesseract exploded"):
        from app.ocr import OcrError

        def stub(path, dpi, language):
            raise OcrError(message)

        monkeypatch.setattr("app.pipeline.ocr_pdf", stub)
        return message

    return _install


@pytest.fixture
def sample_pdf() -> bytes:
    return make_pdf(["HELLO PAGE ONE", "HELLO PAGE TWO"])


def upload(client, pdf_bytes: bytes, filename: str = "sample.pdf"):
    return client.post(
        "/documents",
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )

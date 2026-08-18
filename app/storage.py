"""Local-disk storage for uploaded PDFs.

Files land at `<storage_dir>/<job_id>.pdf`. Swapping this module for object
storage later should not touch the request handlers.
"""

import shutil
import tempfile
import uuid
from pathlib import Path
from typing import BinaryIO

PDF_MAGIC = b"%PDF-"
CHUNK_SIZE = 1024 * 1024


class UploadTooLarge(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"upload exceeds {limit} bytes")
        self.limit = limit


class NotAPdf(Exception):
    pass


def stage_upload(source: BinaryIO, max_bytes: int) -> tuple[Path, int]:
    """Stream an upload to a temp file, validating as we go.

    Returns the temp path and byte count. The caller owns the temp file and
    must either `commit_upload` it or delete it.
    """
    handle = tempfile.NamedTemporaryFile(
        prefix="docpipe-upload-", suffix=".pdf", delete=False
    )
    temp_path = Path(handle.name)
    total = 0
    first_chunk = True
    try:
        with handle:
            while chunk := source.read(CHUNK_SIZE):
                if first_chunk:
                    if not chunk.startswith(PDF_MAGIC):
                        raise NotAPdf("file does not start with a PDF header")
                    first_chunk = False
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLarge(max_bytes)
                handle.write(chunk)
        if first_chunk:
            raise NotAPdf("file is empty")
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return temp_path, total


def commit_upload(temp_path: Path, storage_dir: Path, job_id: uuid.UUID) -> Path:
    """Move a staged upload into its permanent location."""
    storage_dir.mkdir(parents=True, exist_ok=True)
    destination = storage_dir / f"{job_id}.pdf"
    # shutil.move rather than Path.rename: the temp dir is often another volume.
    shutil.move(str(temp_path), str(destination))
    return destination

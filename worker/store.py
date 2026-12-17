"""Where runs live: `public/<case>/run.json` for benchmark cases, `private/<uuid>/run.json` for visitor runs."""

from __future__ import annotations

from pathlib import Path


class LocalStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def read(self, key: str) -> str | None:
        p = self.root / key
        return p.read_text(encoding="utf-8") if p.exists() else None

    def write(self, key: str, text: str) -> None:
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class GCSStore:
    """Google Cloud Storage; the bucket's lifecycle rule deletes `private/` objects after 7 days."""

    def __init__(self, bucket: str):
        from google.cloud import storage  # optional dependency group "worker"

        self.bucket = storage.Client().bucket(bucket)

    def read(self, key: str) -> str | None:
        blob = self.bucket.blob(key)
        return blob.download_as_text() if blob.exists() else None

    def write(self, key: str, text: str) -> None:
        self.bucket.blob(key).upload_from_string(text, content_type="application/json")

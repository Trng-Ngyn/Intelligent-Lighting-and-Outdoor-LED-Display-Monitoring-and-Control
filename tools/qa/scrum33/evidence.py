"""Write new local QA evidence without replacing existing records."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def sha256_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path: Path, record: dict) -> None:
    payload = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    output = NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False)
    try:
        with output:
            output.write(payload + "\n")
            output.flush()
            os.fsync(output.fileno())
        # Publish the complete file atomically without replacing a concurrent writer.
        os.link(output.name, path)
    finally:
        Path(output.name).unlink(missing_ok=True)

"""Verify a local public-records batch. Never fetches sources or writes a database."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

MAX_INPUT_BYTES = 16 * 1024 * 1024


def _safe_path(path: Path) -> None:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("SYMLINK_REFUSED")


def read_batch(path: Path) -> tuple[dict, str]:
    path = path.absolute()
    _safe_path(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("REGULAR_FILE_REQUIRED")
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("INPUT_TOO_LARGE")

    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise ValueError("NONFINITE_JSON")

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                       parse_constant=invalid_constant)
    if not isinstance(value, dict):
        raise ValueError("INVALID_BATCH")
    return value, hashlib.sha256(raw).hexdigest()


def write_report(path: Path, value: dict) -> None:
    """Publish one complete local report exclusively; never replace an old receipt."""
    path = path.absolute()
    _safe_path(path)
    if path.exists():
        raise FileExistsError("REPORT_EXISTS")
    body = json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    with tempfile.TemporaryDirectory(prefix=".public-records-verifier-", dir=path.parent) as directory:
        temporary = Path(directory) / "report.json"
        with temporary.open("x") as output:
            output.write(body)
            output.flush()
            os.fsync(output.fileno())
        os.link(temporary, path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        from app.services.ingestion.batch_verification import verify_batch

        batch, pin = read_batch(args.input)
        report = {**verify_batch(batch), "input_file_sha256": pin}
        if args.report:
            write_report(args.report, report)
        print(json.dumps(report, sort_keys=True, allow_nan=False))
        return 0 if report["status"] == "PASS" else 2
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        # Exceptions can contain input payloads or filesystem details.
        print(json.dumps({"status": "HOLD", "passed": False,
                          "reasons": ["INPUT_OR_REPORT_REFUSED"], "accepted_records": []}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

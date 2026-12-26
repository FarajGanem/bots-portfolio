"""Folder in, checked invoices out."""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Callable
from pathlib import Path

from .checks import Record, run_checks
from .config import Settings
from .extract import SUPPORTED, ExtractionError, Extractor
from .ledger import Ledger
from .report import Result


def read_folder(
    folder: Path, extractor: Extractor, ledger: Ledger, progress: Callable[[str], None] = print
) -> dict[str, str]:
    """Read new and changed files into the ledger. Returns the files that failed, with reasons."""
    failed: dict[str, str] = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.name[0] != "."):
        name = path.relative_to(folder).as_posix()
        if path.suffix.lower() not in SUPPORTED:
            failed[name] = f"{path.suffix or 'this'} files are not supported"
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if ledger.digest_of(name) == digest:
            continue
        moved = [old for old in ledger.files_with(digest) if not (folder / old).exists()]
        if moved:
            ledger.rename(moved[0], name)
            continue
        progress(f"Reading {name}")
        try:
            extraction = extractor.read(path)
        except ExtractionError as error:
            failed[name] = str(error)
            continue
        ledger.save(Record(name, digest, extraction.invoice), extraction.engine)
    ledger.set_unread(failed)
    return failed


def check_all(ledger: Ledger, settings: Settings, today: dt.date) -> list[Result]:
    records, accepted = ledger.records(), ledger.accepted()
    return [
        Result(record, run_checks(record, records[:index], settings, today), accepted[record.file])
        for index, record in enumerate(records)
    ]

#!/usr/bin/env python3
"""Build the course submission zip: submission/BaseballDB_Morales.zip.

Standard library only. Contents: every file from `git ls-files` plus
database/baseball.db and database/payroll.csv (if present), all under one top
folder, BaseballDB_Morales/. Nothing else is added (no venv, caches,
database/raw, *.tmp, submission/, the report). Run it from a git checkout:

    python scripts/build_submission.py

The database is opened read-only and checked first; the build fails if it is
missing, fails integrity_check, has foreign_key_check rows, or has an empty
loaded table.
"""
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = "BaseballDB_Morales"
OUT = ROOT / "submission" / f"{TOP}.zip"
DB = ROOT / "database" / "baseball.db"
EXTRA = [Path("database/baseball.db"), Path("database/payroll.csv")]
LOADED = ("players", "seasons", "divisions", "teams",
          "batting_stats", "pitching_stats", "team_stats")


def check_db():
    if not DB.is_file():
        sys.exit(f"ERROR: {DB} is missing; nothing to submit.")
    conn = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchall()
        if result != [("ok",)]:
            sys.exit(f"ERROR: integrity_check failed: {result[:3]}")
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            sys.exit(f"ERROR: foreign_key_check returned {len(fk)} row(s), e.g. {fk[0]}")
        for table in LOADED:
            n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if n == 0:
                sys.exit(f"ERROR: loaded table {table} is empty.")
    finally:
        conn.close()


def excluded(path):
    """Never zip anything under submission/ or the report, tracked or not."""
    parts = Path(path).parts
    return parts[0] == "submission" or parts[-1].lower().startswith("csc4402_report")


def file_list():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True,
                         capture_output=True).stdout.decode("utf-8")
    files = [Path(p) for p in out.split("\0") if p]
    for extra in EXTRA:
        if (ROOT / extra).is_file() and extra not in files:
            files.append(extra)
    return sorted(f for f in files if (ROOT / f).is_file() and not excluded(f))


def main():
    check_db()
    files = file_list()
    OUT.parent.mkdir(exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files:
            z.write(ROOT / f, f"{TOP}/{f.as_posix()}")
    print(f"zip:   {OUT}")
    print(f"size:  {OUT.stat().st_size / 1_000_000:.2f} MB")
    print(f"files: {len(files)}")


if __name__ == "__main__":
    main()

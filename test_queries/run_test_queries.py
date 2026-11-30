"""Run the five grader-facing test queries in test_queries.sql.

Standard library only (Python 3.10+). Opens the database read-only.

    python test_queries/run_test_queries.py [--db PATH] [--out PATH]

Exit status: 0 if all queries run and return rows, 1 otherwise.
"""
import argparse
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE.parent / "database" / "baseball.db"
SQL_FILE = HERE / "test_queries.sql"
HEADER = re.compile(r"^-- (T\d+): (.*)$", re.MULTILINE)


def split_queries(text):
    """Return [(id, title, header_comment_lines, sql)] in file order."""
    matches = list(HEADER.finditer(text))
    out = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        lines = text[m.start():end].splitlines()
        comments = [ln for ln in lines if ln.startswith("--")]
        sql = "\n".join(ln for ln in lines if not ln.startswith("--")).strip()
        out.append((m.group(1), m.group(2), comments, sql))
    return out


def _isnum(s):
    try:
        float(s)
        return True
    except ValueError:
        return False


def table(columns, rows):
    cells = [["" if v is None else str(v) for v in r] for r in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells])
              for i, c in enumerate(columns)]
    numeric = [bool(cells) and all(_isnum(r[i]) for r in cells)
               for i in range(len(columns))]

    def fmt(vals):
        return "  ".join(v.rjust(w) if n else v.ljust(w)
                         for v, w, n in zip(vals, widths, numeric)).rstrip()

    lines = [fmt(columns), "  ".join("-" * w for w in widths)]
    lines += [fmt(r) for r in cells]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Run the grader-facing test queries.")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite file")
    ap.add_argument("--out", type=Path, help="also write the output to this text file")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not args.db.is_file():
        sys.exit(f"ERROR: database not found: {args.db}\n"
                 "Build it first: python scripts/load_data.py (see SETUP.md).")
    queries = split_queries(SQL_FILE.read_text(encoding="utf-8"))
    if not queries:
        sys.exit(f"ERROR: no '-- T<n>:' query headers found in {SQL_FILE}")

    buf, failures = [], []

    def emit(s=""):
        buf.append(s)
        print(s)

    uri = args.db.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error as e:
        sys.exit(f"ERROR: cannot open {args.db} read-only: {e}")

    emit(f"Database: {args.db.name}   SQLite {sqlite3.sqlite_version}")
    for qid, _title, comments, sql in queries:
        emit()
        emit("=" * 78)
        for c in comments:
            emit(c)
        emit("=" * 78)
        try:
            t0 = time.perf_counter()
            cur = conn.execute(sql)
            rows = cur.fetchall()
            ms = (time.perf_counter() - t0) * 1000
            cols = [d[0] for d in cur.description]
        except sqlite3.Error as e:
            emit(f"FAILED: {e}")
            failures.append(f"{qid} errored: {e}")
            continue
        emit(table(cols, rows))
        emit(f"({len(rows)} rows, {ms:.1f} ms)")
        if not rows:
            failures.append(f"{qid} returned 0 rows")
    conn.close()

    emit()
    if failures:
        emit(f"RESULT: {len(failures)} problem(s): " + "; ".join(failures))
    else:
        emit(f"RESULT: all {len(queries)} test queries ran and returned rows.")
    if args.out:
        args.out.write_text("\n".join(buf) + "\n", encoding="utf-8")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

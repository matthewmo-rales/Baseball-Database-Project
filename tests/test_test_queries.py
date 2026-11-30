"""The grader-facing test_queries/ set must run against the fixture DB."""
import importlib.util
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "run_test_queries", ROOT / "test_queries" / "run_test_queries.py")
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)


def test_five_queries_execute(test_db_path):
    queries = runner.split_queries(
        (ROOT / "test_queries" / "test_queries.sql").read_text(encoding="utf-8"))
    assert [q[0] for q in queries] == ["T1", "T2", "T3", "T4", "T5"]
    conn = sqlite3.connect(f"file:{test_db_path.as_posix()}?mode=ro", uri=True)
    try:
        for _qid, _title, _comments, sql in queries:
            conn.execute(sql).fetchall()  # raises on any SQL error
    finally:
        conn.close()

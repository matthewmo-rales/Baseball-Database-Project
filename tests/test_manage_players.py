"""scripts/manage_players.py against a temp copy of the fictional fixture DB.

The real database is never touched: every test gets its own copy from
conftest.test_db_path, and --db always points at it.
"""
import importlib.util
import re
import sqlite3
from pathlib import Path

import pytest

from app.db import search_key as app_search_key
from conftest import SCHEMA, query_db

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "manage_players.py"
spec = importlib.util.spec_from_file_location("manage_players", SCRIPT)
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

WITH_STATS = 900001      # batting and pitching rows
NO_STATS = 900004        # no stat rows, no notes


@pytest.fixture
def run(test_db_path, capsys):
    """run('add', '--first', ...) -> (exit code, stdout, stderr), against the temp DB."""
    def _run(*argv):
        try:
            code = mp.main(["--db", str(test_db_path), *map(str, argv)])
        except SystemExit as exc:           # argparse: bad usage
            code = exc.code
        out, err = capsys.readouterr()
        return code, out, err
    return _run


def players_count(path):
    return query_db(path, "SELECT COUNT(*) FROM players")[0][0]


def player_row(path, pid):
    return query_db(path, "SELECT full_name, first_name, last_name, birth_date, bats, throws,"
                          " primary_position, mlbam_id, bbref_id FROM players WHERE player_id = ?", (pid,))


def add_test_player(run, *extra):
    code, out, _ = run("add", "--first", "Ada", "--last", "Admin", *extra)
    assert code == 0, out
    return int(re.search(r"id (-\d+):", out).group(1))


# ------------------------------------------------------------ list / show
def test_list_is_accent_and_case_insensitive(run):
    code, out, _ = run("list", "--name", "ZOE FICTICIA")
    assert code == 0
    assert "900003" in out and "Zoë Fictíciá" in out


def test_list_treats_percent_and_underscore_literally(run):
    _, out, _ = run("list", "--name", "90%")
    assert "900004" in out and "900005" not in out
    _, out, _ = run("list", "--name", "q_f")
    assert "900006" in out and "900007" not in out


def test_list_no_match_and_limit(run, test_db_path):
    code, out, _ = run("list", "--name", "nobody-called-this")
    assert code == 0 and "No players match" in out
    conn = sqlite3.connect(test_db_path)
    conn.executemany("INSERT INTO players (player_id, full_name) VALUES (?, ?)",
                     [(-i, f"Bulk Person {i}") for i in range(1, 61)])
    conn.commit()
    conn.close()
    code, out, _ = run("list", "--name", "bulk person")
    assert code == 0 and "50 of 60" in out
    assert len([l for l in out.splitlines() if "Bulk Person" in l]) == 50


def test_show_counts_rows(run):
    code, out, _ = run("show", WITH_STATS)
    assert code == 0
    assert re.search(r"batting rows:\s+2", out) and re.search(r"pitching rows:\s+1", out)
    assert re.search(r"note rows:\s+0", out)


def test_unknown_id_is_a_clean_error_everywhere(run, test_db_path):
    before = players_count(test_db_path)
    for argv in (("show", 123456789), ("update", 123456789, "--bats", "R"), ("delete", 123456789, "--yes")):
        code, out, err = run(*argv)
        assert code == 1 and "no player with id 123456789" in err
        assert "Traceback" not in err
    assert players_count(test_db_path) == before


# ----------------------------------------------------- add/show/update/delete
def test_round_trip(run, test_db_path):
    before = players_count(test_db_path)
    pid = add_test_player(run, "--birth-date", "1999-12-31", "--bats", "l", "--throws", "R", "--position", "ss")
    assert pid < 0
    assert player_row(test_db_path, pid) == [("Ada Admin", "Ada", "Admin", "1999-12-31", "L", "R", "SS", None, None)]
    assert players_count(test_db_path) == before + 1

    code, out, _ = run("show", pid)
    assert code == 0 and "Ada Admin" in out and "manually added" in out

    code, out, _ = run("update", pid, "--bats", "B", "--last", "Administrator")
    assert code == 0 and "bats: L -> B" in out and "full_name: Ada Admin -> Ada Administrator" in out
    row = player_row(test_db_path, pid)[0]
    assert row[:2] == ("Ada Administrator", "Ada") and row[2] == "Administrator"
    assert row[3:7] == ("1999-12-31", "B", "R", "SS")          # untouched fields kept

    code, out, _ = run("update", pid, "--bats", "B")
    assert code == 0 and "No change" in out

    code, out, _ = run("delete", pid, "--yes")
    assert code == 0 and "Deleted" in out
    assert player_row(test_db_path, pid) == []
    assert players_count(test_db_path) == before


def test_delete_asks_for_confirmation(run, test_db_path, monkeypatch):
    pid = add_test_player(run)
    monkeypatch.setattr("builtins.input", lambda _prompt: "no")
    code, out, _ = run("delete", pid)
    assert code == 0 and "Cancelled" in out and player_row(test_db_path, pid)
    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    code, out, _ = run("delete", pid)
    assert code == 0 and not player_row(test_db_path, pid)


def test_delete_without_a_terminal_and_without_yes_does_nothing(run, test_db_path, monkeypatch):
    pid = add_test_player(run)

    def eof(_prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    code, _, err = run("delete", pid)
    assert code == 1 and "--yes" in err and player_row(test_db_path, pid)


def test_update_without_fields_is_bad_usage(run):
    code, _, err = run("update", NO_STATS)
    assert code == 2 and "nothing to update" in err


def test_update_name_part_needs_both_when_names_missing(run, test_db_path):
    code, _, err = run("update", NO_STATS, "--last", "Renamed")      # fixture has no first/last
    assert code == 1 and "--first and --last" in err
    assert player_row(test_db_path, NO_STATS)[0][0] == "Zed 90% Fictional"
    code, out, _ = run("update", NO_STATS, "--first", "Zed", "--last", "Renamed")
    assert code == 0 and player_row(test_db_path, NO_STATS)[0][:3] == ("Zed Renamed", "Zed", "Renamed")


# ------------------------------------------------------------ delete refusals
def test_delete_refused_for_player_with_stats(run, test_db_path):
    counts = lambda: query_db(test_db_path, "SELECT (SELECT COUNT(*) FROM players),"
                                            " (SELECT COUNT(*) FROM batting_stats),"
                                            " (SELECT COUNT(*) FROM pitching_stats)")
    before = counts()
    code, out, err = run("delete", WITH_STATS, "--yes")
    assert code == 1 and "Traceback" not in err
    assert "batting_stats" in err and "2 row(s)" in err and "pitching_stats" in err and "1 row(s)" in err
    assert "CASCADE" in err and "never cascades" in err
    assert counts() == before                       # nothing cascaded


def test_schema_really_cascades_stats_and_restricts_notes(test_db_path):
    """The facts the refusal message and the docs rely on, read from the DB itself."""
    conn = mp.connect(test_db_path, write=False)
    actions = dict(conn.execute(mp.REFERENCE_ACTIONS).fetchall())
    conn.close()
    assert actions == {"batting_stats": "CASCADE", "pitching_stats": "CASCADE", "player_notes": "RESTRICT"}


def test_delete_refused_for_player_with_notes(run, test_db_path):
    pid = add_test_player(run)
    conn = sqlite3.connect(test_db_path)
    conn.execute("INSERT INTO player_notes (player_id, category, body) VALUES (?, 'general', 'keep me')", (pid,))
    conn.commit()
    conn.close()
    code, _, err = run("delete", pid, "--yes")
    assert code == 1 and "player_notes" in err and "1 row(s)" in err and "RESTRICT" in err
    assert player_row(test_db_path, pid)
    assert query_db(test_db_path, "SELECT COUNT(*) FROM player_notes")[0][0] == 1


def test_database_restrict_is_the_backstop_for_notes(test_db_path):
    """Even without the CLI's own check, SQLite refuses to delete a noted player."""
    conn = mp.connect(test_db_path, write=True)
    conn.execute("INSERT INTO player_notes (player_id, category, body) VALUES (?, 'general', 'x')", (NO_STATS,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(mp.DELETE_PLAYER, (NO_STATS,))
    conn.close()


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("argv", [
    ("--bats", "X"), ("--throws", "Q"), ("--position", "LF/DH"), ("--position", "pitcher"),
    ("--birth-date", "1990-13-01"), ("--birth-date", "1990-02-30"), ("--birth-date", "19900101"),
    ("--birth-date", "01/02/1990"), ("--birth-date", "2999-01-01"), ("--birth-date", "1700-01-01"),
])
def test_bad_values_are_rejected_and_nothing_written(run, test_db_path, argv):
    before = players_count(test_db_path)
    code, _, err = run("add", "--first", "Bad", "--last", "Value", *argv)
    assert code == 2 and "Traceback" not in err
    assert players_count(test_db_path) == before
    code, _, _ = run("update", NO_STATS, *argv)
    assert code == 2
    assert player_row(test_db_path, NO_STATS)[0][0] == "Zed 90% Fictional"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, "bad\x00name", "tab\tname"])
def test_bad_names_are_rejected(run, test_db_path, name):
    before = players_count(test_db_path)
    code, _, _ = run("add", "--first", name, "--last", "Fine")
    assert code == 2 and players_count(test_db_path) == before


def test_add_requires_first_and_last(run):
    assert run("add", "--first", "Only")[0] == 2


def test_allowed_values_match_the_schema_checks():
    sql = SCHEMA.read_text(encoding="utf-8")

    def check_values(column):
        body = re.search(column + r"\s+TEXT\s+CHECK \(" + column + r"\s+IN\s*\(([^)]*)\)", sql).group(1)
        return tuple(re.findall(r"'([^']+)'", body))
    assert mp.HANDS == check_values("bats") == check_values("throws")
    assert mp.POSITIONS == check_values("primary_position")


def test_database_check_is_the_backstop(run, test_db_path, monkeypatch):
    """Let a bad value past the CLI's own validation; the DB CHECK must still stop it, cleanly."""
    monkeypatch.setattr(mp, "POSITIONS", mp.POSITIONS + ("ZZ",))
    before = players_count(test_db_path)
    code, out, err = run("add", "--first", "Check", "--last", "Backstop", "--position", "ZZ")
    assert code == 1 and "CHECK constraint failed" in err and "nothing was written" in err
    assert "Traceback" not in err
    assert players_count(test_db_path) == before


def test_a_failed_write_rolls_back_the_whole_transaction(test_db_path):
    conn = mp.connect(test_db_path, write=True)
    before = players_count(test_db_path)
    with pytest.raises(sqlite3.IntegrityError):
        with mp.transaction(conn):
            conn.execute(mp.INSERT_PLAYER, (-1, "Ok Row", "Ok", "Row", None, None, None, None))
            conn.execute(mp.INSERT_PLAYER, (-2, "Bad Row", "Bad", "Row", None, "Z", None, None))
    conn.close()
    assert players_count(test_db_path) == before


# ------------------------------------------------------------------------ ids
def test_generated_ids_are_negative_and_unique(run, test_db_path):
    first = add_test_player(run)
    second = add_test_player(run)
    assert first < 0 and second < 0 and first != second
    assert (first, second) == (-1, -2)
    ids = [r[0] for r in query_db(test_db_path, "SELECT player_id FROM players")]
    assert len(ids) == len(set(ids))
    assert all(i > 0 for i in ids if i not in (first, second))


def test_same_name_is_allowed_but_flagged(run):
    add_test_player(run)
    code, out, _ = run("add", "--first", "Ada", "--last", "Admin")
    assert code == 0 and "1 other player(s) already have the name" in out


# ------------------------------------------------------------- database / env
def test_missing_database_is_a_clear_error_and_creates_nothing(tmp_path, capsys):
    ghost = tmp_path / "nope.db"
    for argv in (["list", "--name", "x"], ["add", "--first", "A", "--last", "B"]):
        assert mp.main(["--db", str(ghost), *argv]) == 1
        assert "database not found" in capsys.readouterr().err
    assert not ghost.exists()


def test_not_a_baseball_database(tmp_path, capsys):
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t (x)").connection.close()
    assert mp.main(["--db", str(other), "list", "--name", "x"]) == 1
    assert "not a usable baseball database" in capsys.readouterr().err


def test_db_option_after_the_subcommand(test_db_path, capsys):
    assert mp.main(["show", str(WITH_STATS), "--db", str(test_db_path)]) == 0


def test_no_subcommand_is_bad_usage(capsys):
    with pytest.raises(SystemExit) as exc:
        mp.main([])
    assert exc.value.code == 2


def test_foreign_keys_are_on(test_db_path):
    conn = mp.connect(test_db_path, write=True)
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_read_commands_cannot_write(test_db_path):
    conn = mp.connect(test_db_path, write=False)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute(mp.DELETE_PLAYER, (NO_STATS,))
    conn.close()


def test_search_key_matches_the_apps():
    for text in ("José Ramírez", "Zoë Fictíciá", "ＡＢＣ％", "Straße", None, ""):
        assert mp.search_key(text) == app_search_key(text)

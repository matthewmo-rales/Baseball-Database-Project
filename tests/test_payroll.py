"""/team/<team_id>/payroll: set, update, clear, validation, and the authorizer
on the payroll write connection."""
import sqlite3

import pytest

from app import payroll as payroll_module
from tests.conftest import csrf_token, query_db

URL = "/team/TSA/payroll"
ALL_TEAM_STATS = "SELECT * FROM team_stats ORDER BY team_id, season_year"
UPDATE_SQL = "UPDATE team_stats SET payroll_usd = ? WHERE team_id = ? AND season_year = ?"


def payroll_of(db_path, season=2015, team="TSA"):
    return query_db(db_path, "SELECT payroll_usd FROM team_stats WHERE team_id = ? AND season_year = ?",
                    (team, season))[0][0]


def post(client, data, url=URL):
    token = csrf_token(client, URL)
    return client.post(url, data={"csrf_token": token, **data})


def set_payroll(client, season, amount):
    return post(client, {"season_year": str(season), "payroll_usd": amount})


def clear_payroll(client, season):
    return post(client, {"season_year": str(season), "action": "clear"})


# ---------------------------------------------------------------- page

def test_page_lists_seasons_with_dollars(client):
    body = client.get(URL).get_data(as_text=True)
    assert "Fixture Alphas" in body
    assert "$150,000,000" in body                      # 2015
    assert "35&ndash;25" in body                       # 2020 W-L
    assert 'href="/team/TSA"' in body                  # back link
    assert "overwritten by a rebuild" in body


def test_team_page_links_to_editor(client):
    body = client.get("/team/TSA").get_data(as_text=True)
    assert 'href="/team/TSA/payroll"' in body
    assert "Edit payroll" in body


@pytest.mark.parametrize("team_id", ["ZZZ", "tsa", "TSA'--", "TOOLONG"])
def test_unknown_or_bad_team_is_404(client, team_id):
    assert client.get(f"/team/{team_id}/payroll").status_code == 404


# ---------------------------------------------------------------- set / update / clear

def test_set_update_and_clear(client, test_db_path):
    resp = set_payroll(client, 2015, "123456789")
    assert resp.status_code == 302 and resp.headers["Location"].endswith(URL)
    assert payroll_of(test_db_path) == 123_456_789
    body = client.get(URL).get_data(as_text=True)
    assert "2015 payroll set to $123,456,789." in body        # flash
    assert "$123,456,789" in body

    set_payroll(client, 2015, " 200000000 ")                   # update; whitespace trimmed
    assert payroll_of(test_db_path) == 200_000_000

    resp = clear_payroll(client, 2015)
    assert resp.status_code == 302
    assert payroll_of(test_db_path) is None
    assert "2015 payroll cleared." in client.get(URL).get_data(as_text=True)


def test_only_the_target_cell_changes(client, test_db_path):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    set_payroll(client, 2016, "1")
    after = query_db(test_db_path, ALL_TEAM_STATS)
    assert len(before) == len(after)
    assert sum(a != b for a, b in zip(before, after)) == 1
    assert payroll_of(test_db_path, 2016) == 1
    assert payroll_of(test_db_path, 2016, "TSB") == 95_000_000


def test_bounds_are_inclusive(client, test_db_path):
    assert set_payroll(client, 2015, "1000000000").status_code == 302
    assert payroll_of(test_db_path) == 1_000_000_000
    assert set_payroll(client, 2015, "1").status_code == 302
    assert payroll_of(test_db_path) == 1


def test_clear_when_already_null_is_fine(client, test_db_path):
    clear_payroll(client, 2015)
    assert clear_payroll(client, 2015).status_code == 302
    assert payroll_of(test_db_path) is None


# ---------------------------------------------------------------- validation: nothing saved

@pytest.mark.parametrize("amount", [
    "abc", "12.5", "1e9", "-5", "+5", "0", "00", "1000000001",
    "99999999999999999999", "", "   ", "1_000", "１２３", "١٢٣", "0x10", "5 5",
    # malformed '$' / comma forms stay rejected
    "$", "$$100", "$ 100", "100$", "$-5", "$+5", "$0", "$1,000,000,001", "$1e9",
    "1,00", "1,0000", ",100", "100,", "1,,000", "1,00,000", "1000,000", "$,100", "1,000.50", "１,０００",
])
def test_bad_amount_is_400_and_saves_nothing(client, test_db_path, amount):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    resp = set_payroll(client, 2015, amount)
    assert resp.status_code == 400
    body = resp.get_data(as_text=True)
    assert 'class="field-error"' in body and "Traceback" not in body
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


@pytest.mark.parametrize("amount, expected", [
    ("$150,000,000", 150_000_000), ("150,000,000", 150_000_000), ("$150000000", 150_000_000),
    ("1,000", 1_000), ("$1,000", 1_000), ("$1", 1),
    ("  $2,500,000  ", 2_500_000), ("1,000,000,000", 1_000_000_000), ("$007", 7), ("007,000", 7_000),
])
def test_dollar_sign_and_thousands_commas_are_accepted(client, test_db_path, amount, expected):
    resp = set_payroll(client, 2015, amount)
    assert resp.status_code == 302
    assert payroll_of(test_db_path) == expected


def test_accepted_form_is_stored_as_a_plain_integer(client, test_db_path):
    set_payroll(client, 2015, "$150,000,001")
    assert query_db(test_db_path, "SELECT typeof(payroll_usd), payroll_usd FROM team_stats "
                                  "WHERE team_id = 'TSA' AND season_year = 2015")[0] == ("integer", 150_000_001)
    assert "$150,000,001" in client.get(URL).get_data(as_text=True)


def test_missing_amount_field_is_400(client, test_db_path):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    assert post(client, {"season_year": "2015"}).status_code == 400
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


@pytest.mark.parametrize("data", [
    {}, {"payroll_usd": "5"}, {"season_year": "", "payroll_usd": "5"},
    {"season_year": "abc", "payroll_usd": "5"}, {"season_year": "-1", "payroll_usd": "5"},
    {"season_year": "20150000", "payroll_usd": "5"},
    {"action": "clear"}, {"action": "clear", "season_year": "x"},
])
def test_missing_or_bad_season_is_400(client, test_db_path, data):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    assert post(client, data).status_code == 400
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


def test_error_shown_with_input_kept(client):
    body = set_payroll(client, 2016, "oops").get_data(as_text=True)
    assert 'value="oops"' in body
    assert "whole number of dollars" in body.lower()


@pytest.mark.parametrize("data", [
    {"season_year": "1999", "payroll_usd": "5"},
    {"season_year": "1999", "action": "clear"},
])
def test_unknown_season_row_is_404(client, test_db_path, data):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    assert post(client, data).status_code == 404
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


def test_post_to_unknown_team_is_404(client, test_db_path):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    resp = post(client, {"season_year": "2015", "payroll_usd": "5"}, url="/team/ZZZ/payroll")
    assert resp.status_code == 404
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


def test_post_without_csrf_is_400(client, test_db_path):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    resp = client.post(URL, data={"season_year": "2015", "payroll_usd": "5"})
    assert resp.status_code == 400 and "nothing was saved" in resp.get_data(as_text=True)
    assert query_db(test_db_path, ALL_TEAM_STATS) == before


def test_other_fields_in_the_post_are_ignored(client, test_db_path):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    post(client, {"season_year": "2015", "payroll_usd": "7", "wins": "999", "team_id": "TSB"})
    after = query_db(test_db_path, ALL_TEAM_STATS)
    assert sum(a != b for a, b in zip(before, after)) == 1
    assert payroll_of(test_db_path) == 7
    assert payroll_of(test_db_path, 2015, "TSB") == 90_000_000


# ---------------------------------------------------------------- connection discipline

def test_get_never_opens_a_write_connection(client, monkeypatch):
    def forbidden():
        raise AssertionError("GET opened a write connection")
    monkeypatch.setattr(payroll_module, "get_payroll_db", forbidden)
    assert client.get(URL).status_code == 200
    assert client.get("/team/ZZZ/payroll").status_code == 404
    assert client.get("/team/TSA").status_code == 200


def test_rejected_posts_never_open_a_write_connection(client, monkeypatch):
    def forbidden():
        raise AssertionError("rejected POST opened a write connection")
    monkeypatch.setattr(payroll_module, "get_payroll_db", forbidden)
    assert set_payroll(client, 2015, "nope").status_code == 400
    assert post(client, {"season_year": "1999", "payroll_usd": "5"}).status_code == 404


# ---------------------------------------------------------------- authorizer

def run_payroll(app, sql, params=()):
    with app.app_context():
        from app.db import get_payroll_db
        db = get_payroll_db()
        with db:
            return db.execute(sql, params)


def test_sqlite_reports_only_the_payroll_column_for_the_update(app, test_db_path):
    """What SQLite actually reports for the UPDATE: UPDATE(team_stats, payroll_usd)
    plus READs of the WHERE columns; nothing for the generated columns and no
    INSERT or DELETE. So the rule needs no extra allowance."""
    seen = []
    conn = sqlite3.connect(test_db_path)
    conn.set_authorizer(lambda a, x, y, d, s: seen.append((a, x, y)) or sqlite3.SQLITE_OK)
    conn.execute(UPDATE_SQL, (1, "TSA", 2015))
    conn.rollback()
    conn.close()
    assert [(x, y) for a, x, y in seen if a == sqlite3.SQLITE_UPDATE] == [("team_stats", "payroll_usd")]
    assert not [1 for a, *_ in seen if a in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_DELETE)]


def test_authorizer_allows_the_payroll_update(app, test_db_path):
    cur = run_payroll(app, UPDATE_SQL, (42, "TSA", 2015))
    assert cur.rowcount == 1 and payroll_of(test_db_path) == 42
    cur = run_payroll(app, "UPDATE team_stats SET payroll_usd = NULL WHERE team_id = ? AND season_year = ?",
                      ("TSA", 2015))
    assert cur.rowcount == 1 and payroll_of(test_db_path) is None


@pytest.mark.parametrize("sql", [
    "UPDATE team_stats SET wins = 0 WHERE team_id = 'TSA'",
    "UPDATE team_stats SET losses = 0",
    "UPDATE team_stats SET runs_scored = 1",
    "UPDATE team_stats SET team_id = 'TSB' WHERE team_id = 'TSA' AND season_year = 2015",
    "UPDATE team_stats SET season_year = 1999",
    "UPDATE team_stats SET payroll_usd = 1, wins = 0 WHERE team_id = 'TSA'",   # allowed column + denied one
    "UPDATE team_stats SET payroll_usd = 1, games_played = 0",
    "INSERT INTO team_stats (team_id, season_year, wins, losses) VALUES ('TSA', 1999, 1, 1)",
    "INSERT OR REPLACE INTO team_stats (team_id, season_year, payroll_usd) VALUES ('TSA', 2015, 5)",
    "DELETE FROM team_stats WHERE team_id = 'TSA'",
    "DELETE FROM team_stats",
    "UPDATE players SET full_name = 'Hacked' WHERE player_id = 900001",
    "UPDATE teams SET team_name = 'Hacked'",
    "UPDATE seasons SET scheduled_games = 1",
    "UPDATE batting_stats SET war = 99",
    "UPDATE pitching_stats SET war = 99",
    "INSERT INTO player_notes (player_id, body) VALUES (900001, 'sneaky')",
    "DELETE FROM player_notes",
    "DELETE FROM teams",
    "DROP TABLE team_stats",
    "CREATE TABLE sneaky (x)",
    "CREATE TEMP TABLE sneaky (x)",
    "ALTER TABLE team_stats ADD COLUMN x",
    "ATTACH DATABASE ':memory:' AS other",
    "PRAGMA foreign_keys = OFF",
])
def test_payroll_authorizer_denies_everything_else(app, test_db_path, caplog, sql):
    before = query_db(test_db_path, ALL_TEAM_STATS)
    with pytest.raises(sqlite3.DatabaseError):
        run_payroll(app, sql)
    assert "authorizer denied" in caplog.text
    assert query_db(test_db_path, ALL_TEAM_STATS) == before
    assert query_db(test_db_path, "SELECT COUNT(*) FROM player_notes")[0][0] == 0
    assert query_db(test_db_path, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'sneaky'")[0][0] == 0
    assert query_db(test_db_path, "SELECT full_name FROM players WHERE player_id = 900001")[0][0] \
        == "Testy McFakerson"


def test_payroll_connection_can_still_read(app):
    with app.app_context():
        from app.db import get_payroll_db
        assert get_payroll_db().execute("SELECT COUNT(*) FROM team_stats").fetchone()[0] > 0


def test_notes_authorizer_was_not_widened(app, test_db_path):
    with app.app_context():
        from app.db import get_rw_db
        with pytest.raises(sqlite3.DatabaseError):
            get_rw_db().execute("UPDATE team_stats SET payroll_usd = 1")
    assert payroll_of(test_db_path) == 150_000_000


def test_payroll_connection_enforces_the_check_constraint(app):
    with pytest.raises(sqlite3.IntegrityError):
        run_payroll(app, "UPDATE team_stats SET payroll_usd = 0 WHERE team_id = 'TSA'")


def test_payroll_connection_never_creates_a_db(tmp_path):
    from app import create_app
    app = create_app({"TESTING": True, "DATABASE": tmp_path / "absent.db", "SECRET_KEY": "x"})
    with app.app_context():
        from app.db import DatabaseMissing, get_payroll_db
        with pytest.raises(DatabaseMissing):
            get_payroll_db()
    assert not (tmp_path / "absent.db").exists()

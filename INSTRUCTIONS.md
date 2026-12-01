# Instructions for grading

Baseball Analytics Database (CSC 4402). SQLite database, Python/Flask web application, command-line tool and tests, all in this zip.

**Use the database that is included (`database/baseball.db`). Do not run `scripts/load_data.py --refresh`: it downloads data from FanGraphs and is not needed. No rebuild is needed for grading.** The full rebuild path is in `SETUP.md` for reference only.

All commands below are run from the unzipped folder `BaseballDB_Morales/` (the folder that contains this file).

## 1. Contents of the zip

| Path | What it is |
| --- | --- |
| `database/baseball.db` | The SQLite database (8 relations: 7 loaded, plus `player_notes` written by the app) |
| `database/payroll.csv` | Hand-compiled team payroll that the loader reads (not needed to run anything) |
| `database/README.md`, `database/seed_reference.sql` | Data sources and credits; reference rows used by the loader |
| `design/` | `schema.sql` (DDL), `schema-notes.md` (normalization to BCNF), `er-diagram.svg` |
| `app/` | Web application interface code (Flask): routes, templates, CSS, JS |
| `scripts/manage_players.py` | Data administrator command-line interface |
| `scripts/load_data.py` | Loader that builds the database from source data (not needed for grading) |
| `scripts/build_submission.py` | Script that built this zip |
| `test_queries/` | The 5 test queries (`test_queries.sql`), the runner, and `sample_output.txt` (expected output) |
| `queries/` | 20 saved analytical queries (21 query blocks, since one query has two parts) in `analysis.sql`, and notes on them |
| `tests/`, `pytest.ini` | Automated test code (pytest) |
| `docs/screenshots/` | Screenshots used by the README |
| `requirements.txt` | Python packages for the app and tests (pinned versions). The only file to install for grading |
| `requirements-loader.txt` | pandas and requests, for rebuilding the database only (not needed for grading) |
| `INSTRUCTIONS.md` | This file |
| `README.md`, `SCHEMA.md`, `QUERIES.md`, `SETUP.md` | Project overview, schema summary, query summary, full setup guide |

## 2. Requirements

- **Python 3.10 or newer.** `requirements.txt` installs, and the full test suite passes, on Python 3.10, 3.11 and 3.14 (the versions tried; older than 3.10 was not tried).
- A terminal, and internet access for `pip install` only. Nothing else is downloaded.
- Install only `requirements.txt` (Flask, Flask-WTF, plotly, pytest). `requirements-loader.txt` (pandas, requests) is for rebuilding the database from source data, which grading does not need; without those two packages the one loader test module is skipped.
- Test queries (section 4) and the data administrator CLI (section 7) need only the Python standard library. The web app and pytest need the packages in `requirements.txt`.

## 3. Install

Create a virtual environment and install the packages.

**Windows (PowerShell)**

```powershell
py -3 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If `py` is not found, use `python -m venv venv`. If activation is blocked, see Troubleshooting.

**macOS / Linux**

```sh
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

Check: `python --version` should print 3.10 or newer.

## 4. Run the 5 test queries

```
python test_queries/run_test_queries.py
```

It opens the database read-only, runs the five queries in `test_queries/test_queries.sql` and prints each result. It ends with `RESULT: all 5 test queries ran and returned rows.` and exits with status 0.

Expected output is in `test_queries/sample_output.txt`. Only the `Database:` line (SQLite version) and the elapsed times in `(N rows, X ms)` lines may differ. The five queries:

- T1: row count of every relation (all 8 non-empty; `player_notes` = 6)
- T2: 2025 division standings (3-table JOIN, generated columns)
- T3: top 10 home run hitters, 2025
- T4: average wRC+ and WAR per 600 PA by position
- T5: batting WAR leader of each season

Alternative, if the `sqlite3` command-line shell is installed:

```
sqlite3 database/baseball.db < test_queries/test_queries.sql
```

(Same queries, raw `sqlite3` formatting.) The Python runner above does not need the `sqlite3` program.

## 5. Run the web application

With the virtual environment active:

```
flask --app app run
```

Open http://127.0.0.1:5000/ in a browser. Stop the server with Ctrl+C. There are four interfaces, one per user role (this section covers 1 to 3 in the browser; 4 is the command-line tool in section 7). The roles are separate interfaces, not login accounts, because authentication was out of scope for a local application. Each interface is limited by the database connection it uses.

### Interface 1: Analyst (read-only)

Searches the data, reads player and team pages, runs saved queries and looks at charts. Uses a read-only database connection.

| What | URL | Example |
| --- | --- | --- |
| Player search | http://127.0.0.1:5000/ | Type `trout` and press Search |
| Player page (career table + WAR chart) | `/player/<player_id>` | http://127.0.0.1:5000/player/10155 (Mike Trout) |
| One player-season | `/player/<id>/season/<year>` | http://127.0.0.1:5000/player/10155/season/2019 |
| Compare two players | `/compare?p1=<id>&p2=<id>` | http://127.0.0.1:5000/compare?p1=10155&p2=13611 |
| Team list and team page | `/teams`, `/team/<team_id>` | http://127.0.0.1:5000/team/LAD |
| Saved analytical queries (20 queries; 21 query blocks, since one query has two parts) | `/query/<slug>` | http://127.0.0.1:5000/query/top-woba-by-season |
| Charts | `/charts` | http://127.0.0.1:5000/charts |

Each saved-query page shows the SQL that ran and its result table. The slugs are listed on the page http://127.0.0.1:5000/query.

### Interface 2: Scout (player notes: create, update, delete)

Writes scouting notes on players. Each note has a category (hitting, pitching, defense, baserunning, general) and a body of 1 to 2,000 characters.

Example: open http://127.0.0.1:5000/player/15640/notes (Aaron Judge, who has one seeded note).

- **Add:** pick a category, type text in the Note box, press Save note. The page reloads with "Note added." and the note at the top of the list.
- **Edit:** press Edit under a note, change the text or category, press Save. "Note updated."
- **Delete:** press Delete under a note. "Note deleted."
- Saving an empty note is rejected with an error message and nothing is stored.

Players that have seeded notes: Aaron Judge (15640), Tarik Skubal (22267), Bobby Witt Jr. (25764), Francisco Lindor (12916), Cal Raleigh (21534), and one on a José Ramírez (13510). Notes can be added to any player through `/player/<player_id>/notes`, or from the Notes link on a player page. Notes are the only data this interface can write.

### Interface 3: Front-office administrator (team payroll: set, update, clear)

Corrects a team's payroll for a season. Open a team's payroll page: http://127.0.0.1:5000/team/LAD/payroll (the "Edit payroll" link on a team page leads to the same place).

- **Set / update:** type whole US dollars in a season's box (`150000000` or `$150,000,000` both work), press Save. Message: "2025 payroll set to $150,000,000."
- **Clear:** press Clear next to a season. The payroll becomes empty (shown as a dash).
- Values must be whole dollars from $1 to $1,000,000,000; anything else is rejected with an error.
- Payroll is the only column this interface can change. Edits stay in `database/baseball.db`. A rebuild would reload payroll from `database/payroll.csv`.

If you change a value while testing, set it back (or work on a copy of the database).

## 6. Run the automated tests

With the virtual environment active:

```
python -m pytest
```

Expected: `622 passed, 3 skipped` with some warnings, in about 1.5 minutes. The 3 skips are expected: 2 tests check the git repository and skip because this folder is not a git checkout, and 1 is the loader test module, which skips because pandas and requests (`requirements-loader.txt`) are not installed. The warnings are a wtforms deprecation notice, not failures. The tests build their own small fictional test database, so they do not modify `database/baseball.db`. A few tests compare against the included database and need it present.

## 7. Interface 4: Data administrator CLI (player records)

The fourth interface: maintains player records from the command line. Standard library only; no packages needed. Run from the folder that contains this file.

```
python scripts/manage_players.py list --name trout
python scripts/manage_players.py show 10155
python scripts/manage_players.py add --first Test --last Player --bats R --position SS
python scripts/manage_players.py update -1 --throws L
python scripts/manage_players.py show -1
python scripts/manage_players.py delete 10155
python scripts/manage_players.py delete -1 --yes
```

- `list --name trout` finds players by name (accents and case ignored).
- `show <id>` prints a player's record and how many batting, pitching and note rows reference it.
- `add` creates a player with a negative id (the first is `-1`) so it can never collide with a loaded player. `--bats` is `L`, `R` or `B`; `--position` is one of the allowed values (invalid values are rejected before the database is touched).
- `update <id> --throws L` changes the fields given.
- `delete <id> --yes` deletes a player without stat rows.
- **A refused delete:** `python scripts/manage_players.py delete 10155` prints `error: cannot delete player 10155 (Mike Trout): other rows reference it.` and `batting_stats   11 row(s)`, and exits with status 1. The foreign key from `batting_stats` is `ON DELETE CASCADE`, so the tool refuses rather than let the database silently delete the stat rows. Nothing is changed.
- Without `--yes`, `delete` asks you to type `yes`.

Clean up after trying `add`: run `python scripts/manage_players.py delete -1 --yes`. The `players` table has 4,019 rows originally.

Exit status: 0 success, 1 error or refusal, 2 bad command-line usage. `--db PATH` selects another database file.

## 8. Troubleshooting

- **Port in use** (`Address already in use`): run the app on another port, `flask --app app run --port 5001`, and use that port in the URLs.
- **Wrong Python / `No module named flask`:** the virtual environment is not active or packages are not installed. Activate it (section 3) and run `python -m pip install -r requirements.txt`. Check `python --version` is 3.10 or newer; on Windows try `py -0` to list installed versions and `py -3.12 -m venv venv` to pick one.
- **Missing database:** if `database/baseball.db` is missing, the app shows a setup page and the test-query runner prints `ERROR: database not found`. Re-extract the zip; the file is included. Do not run the loader with `--refresh`.
- **Windows: "running scripts is disabled on this system"** when activating the venv: run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that PowerShell window, then `.\venv\Scripts\Activate.ps1` again. Or skip activation and call the venv's Python directly: `.\venv\Scripts\python.exe -m pip install -r requirements.txt`, `.\venv\Scripts\python.exe -m flask --app app run`.
- **`database is locked`** when writing: close any program that has `baseball.db` open (for example DB Browser for SQLite), then retry.
- **Output looks garbled on Windows** (accented names): run `chcp 65001` first, or ignore it; the data is stored correctly.

Full rebuild path (not needed for grading): `SETUP.md`.

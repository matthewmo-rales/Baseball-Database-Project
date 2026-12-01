# Setup

How to build the database, run the app and run the tests on a fresh clone. Every command is shown for Windows PowerShell and for macOS/Linux. Run everything from the repository root unless a step says otherwise.

## 1. Prerequisites

- **Python 3.11 or newer for the database rebuild** (pandas 3.0, in `requirements-loader.txt`, does not install on 3.10). The app and tests (`requirements.txt` alone) install and pass on 3.10, 3.11 and 3.14; SQLite 3.50.4 on 3.14. The pinned versions are what was tested.
- **git.**
- An internet connection for the first database build.

Check your Python version (on Windows, if `py` isn't found, use `python` here and in step 2):

```powershell
# Windows PowerShell
py --version
```

```sh
# macOS/Linux
python3 --version
```

## 2. Clone and install

The install step downloads about 30 packages; clone plus install took about three minutes in the check. `requirements.txt` is enough to run the app, the tests, the test queries and the CLI. `requirements-loader.txt` (pandas, requests) is needed only to rebuild the database in step 3, so this guide installs both.

```powershell
# Windows PowerShell
git clone https://github.com/matthewmo-rales/Baseball-Database-Project Baseball-analytics-db
cd Baseball-analytics-db
py -3.14 -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-loader.txt
```

The `Set-ExecutionPolicy` line lets `Activate.ps1` run in this PowerShell window only. `RemoteSigned` still blocks unsigned scripts downloaded from the internet, and the setting resets when the window closes.

```sh
# macOS/Linux
git clone https://github.com/matthewmo-rales/Baseball-Database-Project Baseball-analytics-db
cd Baseball-analytics-db
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt -r requirements-loader.txt
```

Every later step assumes the virtual environment is active (your prompt starts with `(venv)`). In a new terminal, run the `Set-ExecutionPolicy` line (Windows) and the activation line again.

## 3. Build the database

```powershell
# Windows PowerShell
python scripts/load_data.py --refresh
```

```sh
# macOS/Linux
python scripts/load_data.py --refresh
```

`--refresh` downloads the source data into `database/raw/` and builds `database/baseball.db`:

- FanGraphs season statistics, 2015–2025: player batting, player pitching, team batting and team pitching, one request per season each (44 requests, one second apart), from FanGraphs' API. Running the loader with `--refresh` is your use of FanGraphs' API, and you are responsible for complying with FanGraphs' terms of service.
- The Chadwick Baseball Bureau player register (a ~30 MB zip from GitHub), for names, birth dates and IDs.

In the fresh-clone check for this guide, the build took about 2 minutes 40 seconds, almost all of it downloading, and `database/raw/` came to 45 files (about 6 MB). Your time depends on your connection.

The loader prints each step and ends with `OK: ...database/baseball.db`. Without a payroll file it also prints a payroll warning, which is expected (see step 4). It validates the build (rate stats recomputed and compared against FanGraphs, league-wide wins = losses and runs scored = runs allowed, foreign-key check) and exits with an error on any mismatch.

**Later rebuilds** don't need `--refresh`. `python scripts/load_data.py` rebuilds from the local `database/raw/` cache in a few seconds, without touching the network. Use `--refresh` again only when you want newer data from FanGraphs.

**Rebuilds are atomic and keep notes.** The new database is built in `database/baseball.db.tmp` and swapped in only after validation passes, so a failed rebuild leaves your existing database untouched. Player notes written in the app are carried over to the new database. A note whose player is no longer in the data is saved to `database/player_notes_orphans.json` instead of being dropped.

Data sources and credits: [database/README.md](database/README.md).

## 4. Optional: team payroll

Payroll is not in the repository (it is compiled by hand from third-party sites). Everything works without it except the payroll features:

- **Q03** (team payroll efficiency) and **Q11** (team cost per WAR) show a "Payroll data not loaded" panel instead of results.
- The payroll-vs-win% chart on the Charts page shows the same panel.
- Team pages show the same note and "—" in the payroll columns.

To load payroll, create `database/payroll.csv` with exactly these columns, one header row, and one row per team per season:

| Column | Contents |
| --- | --- |
| `team_id` | a team code from `database/seed_reference.sql` |
| `season_year` | 2015–2025 |
| `payroll_usd` | Opening Day payroll in whole US dollars |

Then rebuild (step 3, without `--refresh`). To read the file from somewhere else, pass `--payroll PATH`; a `--payroll` path that doesn't exist is an error. More detail: [database/README.md](database/README.md#payroll-optional).

Payroll can also be edited in the app (Edit payroll on any team page). A rebuild reloads payroll from `payroll.csv`, so those edits are overwritten by it; edit the CSV too to keep a correction.

## 5. Run the app

```powershell
# Windows PowerShell
flask --app app run
```

```sh
# macOS/Linux
flask --app app run
```

Open <http://127.0.0.1:5000>. Flask prints `WARNING: This is a development server`; that is expected for a local demo. Stop the server with Ctrl+C.

The app listens on 127.0.0.1 (this computer only). Don't add `--host 0.0.0.0`: this is a local demo, not a hardened deployment.

For local development, `flask --app app run --debug` adds auto-reload and the interactive debugger. Use `--debug` only on your own machine; the debugger can run code.

## 6. Run the tests

```powershell
# Windows PowerShell
pytest
```

```sh
# macOS/Linux
pytest
```

The suite (638 tests) takes about three minutes. If pandas and requests are not installed (only `requirements.txt`), the loader test module skips itself. The tests use a small fictional database built from `design/schema.sql`, so they don't need `database/baseball.db`. The 2 tests that check the real database are skipped when it hasn't been built (`636 passed, 2 skipped`).

## Test queries

`test_queries/test_queries.sql` holds five short read-only queries that check the built database (row counts, standings, a home run leaderboard, position averages, a per-season WAR leader). Run them from the repo root:

```sh
python test_queries/run_test_queries.py
python test_queries/run_test_queries.py --out test_queries/sample_output.txt   # also save the output
```

The runner needs only the Python standard library, opens `database/baseball.db` read-only, and exits nonzero if the database is missing or a query errors or returns no rows. Pass `--db PATH` to use another file. Alternatively, with the `sqlite3` command-line tool installed:

```sh
sqlite3 database/baseball.db < test_queries/test_queries.sql
```

## Data administrator CLI

`scripts/manage_players.py` is interface 4, for the data administrator role: maintaining player records from the command line. The app's other three interfaces are 1 Analyst (read-only), 2 Scout (player notes) and 3 Front-office administrator (team payroll). The roles are separate interfaces, not login accounts, because authentication was out of scope for a local application. The tool needs only the Python standard library (3.10+). Run it from the repo root with the virtual environment active, or pass `--db PATH` to use another database file. A missing database is an error; the tool never creates one.

```sh
python scripts/manage_players.py list --name trout            # accent-insensitive, up to 50 rows
python scripts/manage_players.py show 10155                   # one player plus batting, pitching and note row counts
python scripts/manage_players.py add --first Ada --last Admin --birth-date 1999-12-31 --bats L --throws R --position SS
python scripts/manage_players.py update -1 --throws L         # changes only the fields you give
python scripts/manage_players.py delete -1                    # asks first; --yes skips the prompt
```

How it behaves:

- **Who may write what.** Web users can write only notes and payroll. Player records are written only by this tool, which is a separate program on its own connection and deliberately does not go through the app's `sqlite3` authorizers. Treat it as a tool for whoever owns the database file, not something to expose to other users.
- **IDs for added players are negative** (`-1`, `-2`, ...: one below the lowest negative id in use). FanGraphs ids are positive integers, so a manual id can never collide with a loaded player. The cross-site ids (`mlbam_id`, `bbref_id`) are left empty. The web app's player pages take positive ids only, so an added player appears nowhere in the app except through the database.
- **Validation.** `--bats` and `--throws` accept `L`, `R`, `B`; `--position` accepts the values allowed by the `primary_position` CHECK in `design/schema.sql`; `--birth-date` must be a real `YYYY-MM-DD` date that is not in the future. Bad values are rejected before anything is written (exit 2). If one gets past, the database's CHECK constraint rejects it and the tool prints a one-line message instead of a traceback.
- **Names.** `add` builds `full_name` as `first last`. `update` with `--first` or `--last` rebuilds `full_name` the same way. For a loaded player whose first or last name is empty, give both.
- **Deleting.** `batting_stats` and `pitching_stats` reference `players` with `ON DELETE CASCADE`, so the database alone would delete a player's stat rows along with the player. `player_notes` is `ON DELETE RESTRICT`, so the database refuses to delete a player with notes. The tool never cascades: it refuses to delete any player who has stat or note rows, even with `--yes`, and says which tables reference the player and how many rows each holds.
- **Writes.** Each write is one transaction with `PRAGMA foreign_keys = ON`, and the tool prints what changed. Exit codes: 0 success, 1 error (unknown id, refused delete, database rejection, missing database), 2 bad usage.
- **A full rebuild loses manual changes.** `scripts/load_data.py` recreates `players` from the source data, so players added with this tool, and edits to loaded players, are gone after a rebuild. Unlike notes, there is no carry-over. Close the Flask app and DB Browser before writing, or SQLite may report the database as locked.

## 7. Troubleshooting

**`LOAD FAILED at the final swap: ... is open in another program`**
Another program has `database/baseball.db` open, usually DB Browser for SQLite. This mostly happens on Windows. Close that program and run the loader again. Your existing database was not changed.

**The app shows "The database hasn't been built yet"**
`database/baseball.db` doesn't exist. Run step 3, then reload the page.

**Port 5000 is already in use** (`Address already in use`)
Another program is using port 5000. On macOS this is often AirPlay Receiver. Run on another port and open that port instead:

```powershell
# Windows PowerShell
flask --app app run --port 5001
```

```sh
# macOS/Linux
flask --app app run --port 5001
```

**PowerShell: `Activate.ps1 cannot be loaded because running scripts is disabled`**
The `Set-ExecutionPolicy` line from [step 2](#2-clone-and-install) wasn't run in this window. Run it, then activate again.

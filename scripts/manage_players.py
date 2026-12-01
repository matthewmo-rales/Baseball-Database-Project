#!/usr/bin/env python3
"""Data administrator CLI: maintain player records in database/baseball.db.

Interface 4, for the data administrator role. Web users can write notes and
payroll; player records are admin-only and are changed only here. This tool is
deliberately separate from the Flask app: it does not go through the app's
sqlite3 authorizers, so keep it out of anything served to other people.

Standard library only (Python 3.10+).

    python scripts/manage_players.py list --name trout
    python scripts/manage_players.py show 10155
    python scripts/manage_players.py add --first Test --last Player --bats R --position SS
    python scripts/manage_players.py update -1 --throws L
    python scripts/manage_players.py delete -1

  --db PATH   database to use (default database/baseball.db); never created.

Exit codes: 0 success, 1 error (not found, refused, rejected by the database,
missing database), 2 bad usage (argparse, including invalid field values).

Constraints this tool leans on (design/schema.sql):
  * players.bats / throws / primary_position are CHECK enums. They are
    validated here first; the database CHECK is the backstop.
  * batting_stats and pitching_stats reference players ON DELETE CASCADE, so
    the database would silently delete a player's stat rows along with the
    player. player_notes is ON DELETE RESTRICT. This tool never cascades: it
    refuses to delete a player who has any stat or note rows.
  * Manually added players get NEGATIVE ids. FanGraphs ids are positive
    integers, so a negative id can never collide with a loaded player, now or
    after a rebuild. Next id = min(lowest negative id, 0) - 1.
  * A full rebuild (scripts/load_data.py) recreates players from the source
    data, so manually added players and edits are lost. There is no carry-over.
"""

import argparse
import re
import sqlite3
import sys
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "database" / "baseball.db"
LIST_LIMIT = 50
SQLITE_INT_MAX = 2**63 - 1
NAME_MAX = 100

# Must match the CHECK constraints in design/schema.sql (a test compares them).
HANDS = ("L", "R", "B")
POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH", "SP", "RP", "P", "OF", "IF")

PLAYER_COLUMNS = "player_id, full_name, first_name, last_name, birth_date, bats, throws, primary_position"

SELECT_PLAYER = "SELECT " + PLAYER_COLUMNS + " FROM players WHERE player_id = ?"

SEARCH_PLAYERS = (
    "SELECT " + PLAYER_COLUMNS + " FROM players"
    " WHERE search_key(full_name) LIKE ? ESCAPE '\\'"
    " ORDER BY full_name, player_id LIMIT ?"
)
COUNT_PLAYERS = "SELECT COUNT(*) FROM players WHERE search_key(full_name) LIKE ? ESCAPE '\\'"

# Rows that point at a player. One literal so the static-SQL test can read it.
REFERENCE_COUNTS = (
    "SELECT 'batting_stats', COUNT(*) FROM batting_stats WHERE player_id = ?"
    " UNION ALL SELECT 'pitching_stats', COUNT(*) FROM pitching_stats WHERE player_id = ?"
    " UNION ALL SELECT 'player_notes', COUNT(*) FROM player_notes WHERE player_id = ?"
)

# The ON DELETE action the database really has, read from its own catalog.
REFERENCE_ACTIONS = (
    "SELECT 'batting_stats', on_delete FROM pragma_foreign_key_list('batting_stats') WHERE \"table\" = 'players'"
    " UNION ALL SELECT 'pitching_stats', on_delete FROM pragma_foreign_key_list('pitching_stats') WHERE \"table\" = 'players'"
    " UNION ALL SELECT 'player_notes', on_delete FROM pragma_foreign_key_list('player_notes') WHERE \"table\" = 'players'"
)

LOWEST_MANUAL_ID = "SELECT MIN(player_id) FROM players WHERE player_id < 0"
SAME_NAME_COUNT = "SELECT COUNT(*) FROM players WHERE full_name = ?"

INSERT_PLAYER = (
    "INSERT INTO players (player_id, full_name, first_name, last_name, birth_date, bats, throws, primary_position)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)
# NULL parameter = leave the column alone (COALESCE keeps the stored value).
UPDATE_PLAYER = (
    "UPDATE players SET full_name = ?,"
    " first_name = COALESCE(?, first_name), last_name = COALESCE(?, last_name),"
    " birth_date = COALESCE(?, birth_date), bats = COALESCE(?, bats),"
    " throws = COALESCE(?, throws), primary_position = COALESCE(?, primary_position)"
    " WHERE player_id = ?"
)
DELETE_PLAYER = "DELETE FROM players WHERE player_id = ?"


class CliError(Exception):
    """A user-facing failure: printed as 'error: ...', exit code 1."""


class UsageError(Exception):
    """Arguments that parse but make no sense together: exit code 2."""


# --------------------------------------------------------------------- helpers
def search_key(text):
    """Accent- and case-insensitive key: NFKD, drop combining marks, casefold.

    Copy of app.db.search_key. It is replicated, not imported, because
    app/db.py imports Flask at module level (and importing `app` runs
    app/__init__.py), and this tool must run on the standard library alone.
    tests/test_manage_players.py checks the two stay identical.
    """
    if text is None:
        return None
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def like_pattern(text):
    """Normalize first, THEN escape \\ % _ (NFKD turns fullwidth % and _ into real wildcards)."""
    key = search_key(text)
    return "%" + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def connect(db_path, write):
    path = Path(db_path)
    if not path.is_file():
        raise CliError(f"database not found: {path}\n"
                       "Build it with `python scripts/load_data.py`, or pass --db PATH.")
    # mode=ro / mode=rw never create a file; isolation_level=None = we issue BEGIN/COMMIT ourselves.
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    try:
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise CliError("could not enable foreign key enforcement; refusing to continue")
        conn.execute("SELECT 1 FROM players LIMIT 1")
    except sqlite3.DatabaseError as exc:
        raise CliError(f"{path} is not a usable baseball database ({exc})")
    conn.create_function("search_key", 1, search_key, deterministic=True)
    return conn


@contextmanager
def transaction(conn):
    """BEGIN IMMEDIATE ... COMMIT, rolled back on any exception."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def fetch_player(conn, player_id):
    row = conn.execute(SELECT_PLAYER, (player_id,)).fetchone()
    if row is None:
        raise CliError(f"no player with id {player_id}")
    return row


def reference_counts(conn, player_id):
    """{table: (row_count, on_delete_action)} for every table that references the player."""
    counts = dict(conn.execute(REFERENCE_COUNTS, (player_id,) * 3).fetchall())
    actions = dict(conn.execute(REFERENCE_ACTIONS).fetchall())
    return {t: (counts[t], actions.get(t, "?")) for t in counts}


def show_value(value):
    return "-" if value is None else str(value)


def describe(row):
    return (f"id {row['player_id']}: {row['full_name']} | born {show_value(row['birth_date'])} | "
            f"bats {show_value(row['bats'])} throws {show_value(row['throws'])} | "
            f"position {show_value(row['primary_position'])}")


# ------------------------------------------------------------ argument types
def _bad(message):
    raise argparse.ArgumentTypeError(message)


def player_id_arg(text):
    try:
        value = int(text)
    except ValueError:
        _bad(f"{text!r} is not a whole number")
    if abs(value) > SQLITE_INT_MAX:
        _bad("player id is outside SQLite's 64-bit integer range")
    return value


def name_arg(text):
    value = text.strip()
    if not value:
        _bad("must not be empty")
    if len(value) > NAME_MAX:
        _bad(f"must be at most {NAME_MAX} characters")
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        _bad("must not contain control characters")
    return value


def choice_arg(allowed):
    def parse(text):
        value = text.strip().upper()
        if value not in allowed:
            _bad(f"{text!r} is not allowed; choose one of {', '.join(allowed)}")
        return value
    return parse


def birth_date_arg(text):
    value = text.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        _bad(f"{text!r} is not YYYY-MM-DD")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        _bad(f"{text!r} is not a real calendar date")
    if parsed > date.today():
        _bad(f"{text!r} is in the future")
    if parsed.year < 1850:
        _bad(f"{text!r} is before 1850")
    return value


# ------------------------------------------------------------------- commands
def cmd_list(args):
    conn = connect(args.db, write=False)
    try:
        pattern = like_pattern(args.name)
        rows = conn.execute(SEARCH_PLAYERS, (pattern, LIST_LIMIT)).fetchall()
        total = conn.execute(COUNT_PLAYERS, (pattern,)).fetchone()[0]
    finally:
        conn.close()
    if not rows:
        print(f"No players match {args.name!r}.")
        return 0
    table = [("id", "name", "born", "bats/throws", "pos")] + [
        (str(r["player_id"]), r["full_name"], show_value(r["birth_date"]),
         f"{show_value(r['bats'])}/{show_value(r['throws'])}", show_value(r["primary_position"]))
        for r in rows
    ]
    widths = [max(len(line[i]) for line in table) for i in range(5)]
    for n, line in enumerate(table):
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(line)).rstrip())
        if n == 0:
            print("  ".join("-" * w for w in widths))
    shown = f"{len(rows)} of {total}" if total > len(rows) else str(total)
    print(f"\n{shown} player(s) match {args.name!r}" + (f" (limit {LIST_LIMIT})." if total > len(rows) else "."))
    return 0


def cmd_show(args):
    conn = connect(args.db, write=False)
    try:
        row = fetch_player(conn, args.player_id)
        refs = reference_counts(conn, args.player_id)
    finally:
        conn.close()
    print(f"player_id:         {row['player_id']}" + ("  (manually added)" if row["player_id"] < 0 else ""))
    print(f"full_name:         {row['full_name']}")
    print(f"first_name:        {show_value(row['first_name'])}")
    print(f"last_name:         {show_value(row['last_name'])}")
    print(f"birth_date:        {show_value(row['birth_date'])}")
    print(f"bats:              {show_value(row['bats'])}")
    print(f"throws:            {show_value(row['throws'])}")
    print(f"primary_position:  {show_value(row['primary_position'])}")
    print(f"batting rows:      {refs['batting_stats'][0]}")
    print(f"pitching rows:     {refs['pitching_stats'][0]}")
    print(f"note rows:         {refs['player_notes'][0]}")
    return 0


def cmd_add(args):
    conn = connect(args.db, write=True)
    try:
        full_name = f"{args.first} {args.last}"
        with transaction(conn):
            lowest = conn.execute(LOWEST_MANUAL_ID).fetchone()[0]
            new_id = (lowest if lowest is not None else 0) - 1
            twins = conn.execute(SAME_NAME_COUNT, (full_name,)).fetchone()[0]
            conn.execute(INSERT_PLAYER, (new_id, full_name, args.first, args.last,
                                         args.birth_date, args.bats, args.throws, args.position))
        row = fetch_player(conn, new_id)
    finally:
        conn.close()
    print("Added:")
    print("  " + describe(row))
    if twins:
        print(f"  note: {twins} other player(s) already have the name {full_name!r}; use the id to tell them apart.")
    print("  mlbam_id, bbref_id: left empty. A full rebuild removes manually added players.")
    return 0


def cmd_update(args):
    fields = {"first_name": args.first, "last_name": args.last, "birth_date": args.birth_date,
              "bats": args.bats, "throws": args.throws, "primary_position": args.position}
    if all(v is None for v in fields.values()):
        raise UsageError("nothing to update: give at least one of "
                         "--first --last --birth-date --bats --throws --position")
    conn = connect(args.db, write=True)
    try:
        with transaction(conn):
            before = fetch_player(conn, args.player_id)
            full_name = before["full_name"]
            if args.first is not None or args.last is not None:
                first = args.first if args.first is not None else before["first_name"]
                last = args.last if args.last is not None else before["last_name"]
                if first is None or last is None:
                    raise CliError("this player has no stored first/last name; "
                                   "give both --first and --last so full_name can be rebuilt")
                full_name = f"{first} {last}"
            conn.execute(UPDATE_PLAYER, (full_name, args.first, args.last, args.birth_date,
                                         args.bats, args.throws, args.position, args.player_id))
        after = fetch_player(conn, args.player_id)
    finally:
        conn.close()
    changes = [(col, before[col], after[col]) for col in
               ("full_name", "first_name", "last_name", "birth_date", "bats", "throws", "primary_position")
               if before[col] != after[col]]
    if not changes:
        print(f"No change: player {args.player_id} already has those values.")
        return 0
    print(f"Updated player {args.player_id}:")
    for col, old, new in changes:
        print(f"  {col}: {show_value(old)} -> {show_value(new)}")
    return 0


def refusal_message(row, refs):
    lines = [f"cannot delete player {row['player_id']} ({row['full_name']}): other rows reference it."]
    width = max(len(t) for t in refs)
    for table, (count, action) in refs.items():
        if not count:
            continue
        if action == "CASCADE":
            why = "ON DELETE CASCADE: the database would silently delete these rows too, so this tool refuses"
        elif action == "RESTRICT":
            why = "ON DELETE RESTRICT: the database itself refuses"
        else:
            why = f"ON DELETE {action}"
        lines.append(f"  {table.ljust(width)}  {count} row(s)  ({why})")
    lines.append("This tool never cascades a delete. Notes can be removed in the web app; "
                 "loaded stat rows are not editable here.")
    return "\n".join(lines)


def cmd_delete(args):
    conn = connect(args.db, write=True)
    try:
        row = fetch_player(conn, args.player_id)
        refs = reference_counts(conn, args.player_id)
        if any(count for count, _action in refs.values()):
            raise CliError(refusal_message(row, refs))
        if not args.yes:
            print("About to delete: " + describe(row))
            try:
                answer = input("Type 'yes' to delete this player: ")
            except EOFError:
                raise CliError("no confirmation available (not interactive); nothing deleted. Use --yes to confirm.")
            if answer.strip().lower() not in ("y", "yes"):
                print("Cancelled. Nothing deleted.")
                return 0
        with transaction(conn):
            # Re-check inside the write lock: someone may have added a note since.
            refs = reference_counts(conn, args.player_id)
            if any(count for count, _action in refs.values()):
                raise CliError(refusal_message(row, refs))
            conn.execute(DELETE_PLAYER, (args.player_id,))
    finally:
        conn.close()
    print("Deleted: " + describe(row))
    return 0


# --------------------------------------------------------------------- parser
def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", metavar="PATH", default=argparse.SUPPRESS,
                        help=f"database file (default: {DEFAULT_DB})")

    parser = argparse.ArgumentParser(
        prog="manage_players.py", description="Maintain player records (data administrator tool).")
    parser.add_argument("--db", metavar="PATH", default=DEFAULT_DB,
                        help=f"database file (default: {DEFAULT_DB})")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def fields(p, required):
        p.add_argument("--first", type=name_arg, required=required, help="first name")
        p.add_argument("--last", type=name_arg, required=required, help="last name")
        p.add_argument("--birth-date", type=birth_date_arg, metavar="YYYY-MM-DD")
        p.add_argument("--bats", type=choice_arg(HANDS), metavar="{" + ",".join(HANDS) + "}")
        p.add_argument("--throws", type=choice_arg(HANDS), metavar="{" + ",".join(HANDS) + "}")
        p.add_argument("--position", type=choice_arg(POSITIONS), metavar="POS",
                       help="one of " + ", ".join(POSITIONS))

    p = sub.add_parser("list", parents=[common], help="search players by name (accent-insensitive)")
    p.add_argument("--name", required=True, type=name_arg, help="text to look for in the name")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", parents=[common], help="show one player and their row counts")
    p.add_argument("player_id", type=player_id_arg)
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("add", parents=[common], help="add a player (gets a negative id)")
    fields(p, required=True)
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("update", parents=[common], help="change fields of a player")
    p.add_argument("player_id", type=player_id_arg)
    fields(p, required=False)
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("delete", parents=[common], help="delete a player with no stat or note rows")
    p.add_argument("player_id", type=player_id_arg)
    p.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    p.set_defaults(func=cmd_delete)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")    # accented names on a cp1252 console
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)          # bad usage exits 2 here
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
    except sqlite3.IntegrityError as exc:
        print(f"error: the database rejected the change ({exc}); nothing was written.", file=sys.stderr)
    except sqlite3.OperationalError as exc:
        hint = " Close DB Browser or the Flask app and try again." if "locked" in str(exc) else ""
        print(f"error: database error ({exc}); nothing was written.{hint}", file=sys.stderr)
    except sqlite3.Error as exc:
        print(f"error: database error ({exc}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

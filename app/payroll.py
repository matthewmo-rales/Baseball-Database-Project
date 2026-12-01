"""Blueprint "payroll": /team/<team_id>/payroll, the front-office admin view.

team_stats.payroll_usd is the one loaded column that comes from a
hand-compiled external source, so it is the one loaded column the app lets a
user correct. GET reads through get_ro_db(). Only POST uses get_payroll_db(),
whose authorizer allows UPDATE of team_stats.payroll_usd and nothing else.

A database rebuild (scripts/load_data.py) reloads payroll from
database/payroll.csv, so edits made here are overwritten by a rebuild. That is
a documented limitation; there is deliberately no carry-over.
"""
import re

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import DataRequired, Regexp, ValidationError

from . import stats
from .db import get_payroll_db, get_ro_db
from .formatting import usd
from .teams import TEAM_ID_RE

bp = Blueprint("payroll", __name__)

PAYROLL_MAX = 1_000_000_000
_DIGITS = r"[0-9]{1,19}\Z"          # ASCII digits only; int() would accept '1_0' and '١٢'

TEAM_SEASONS_SQL = """SELECT ts.season_year, ts.wins, ts.losses, ts.payroll_usd
                        FROM team_stats AS ts
                       WHERE ts.team_id = ?
                       ORDER BY ts.season_year"""
SET_PAYROLL_SQL = "UPDATE team_stats SET payroll_usd = ? WHERE team_id = ? AND season_year = ?"
CLEAR_PAYROLL_SQL = "UPDATE team_stats SET payroll_usd = NULL WHERE team_id = ? AND season_year = ?"


_GROUPED = re.compile(r"[0-9]{1,3}(,[0-9]{3})+\Z")


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _amount(value):
    """Trim, drop one leading '$', and drop commas only when they are proper
    thousands separators ('150,000,000'). Anything else is left as typed so
    the digit check rejects it."""
    value = _strip(value)
    if not isinstance(value, str):
        return value
    if value.startswith("$"):
        value = value[1:]
    return value.replace(",", "") if _GROUPED.match(value) else value


class SeasonForm(FlaskForm):
    season_year = StringField(
        filters=[_strip],
        validators=[DataRequired(message="Missing season."),
                    Regexp(r"[0-9]{1,4}\Z", message="Season must be a year.")],
    )


class PayrollForm(SeasonForm):
    payroll_usd = StringField(
        "Payroll (US dollars)",
        filters=[_amount],
        validators=[DataRequired(message="Enter a payroll in whole dollars."),
                    Regexp(_DIGITS, message="Use a whole number of dollars, such as 150000000 or $150,000,000.")],
    )

    def validate_payroll_usd(self, field):
        # Inline validators still run after the Regexp one fails: skip then.
        if not re.match(_DIGITS, field.data or ""):
            return
        value = int(field.data)
        if value < 1:
            raise ValidationError("Payroll must be at least $1. Use Clear to remove it.")
        if value > PAYROLL_MAX:
            raise ValidationError(f"Payroll cannot exceed {usd(PAYROLL_MAX)}.")


def _team_or_404(team_id):
    if not TEAM_ID_RE.fullmatch(team_id):
        abort(404)
    team = stats.get_team(get_ro_db(), team_id)
    if team is None:
        abort(404, f"There is no team with ID {team_id}.")
    return team


def _render(team, errors=None, submitted=None, status=200):
    rows = get_ro_db().execute(TEAM_SEASONS_SQL, (team["team_id"],)).fetchall()
    return render_template(
        "teams/payroll.html", team=team, rows=rows, errors=errors or {},
        submitted=submitted or {}, payroll_max=PAYROLL_MAX,
    ), status


@bp.route("/team/<team_id>/payroll", methods=["GET", "POST"])
def edit(team_id):
    team = _team_or_404(team_id)
    if request.method == "GET":
        return _render(team)

    clearing = request.form.get("action") == "clear"
    form = SeasonForm() if clearing else PayrollForm()
    if not form.validate():
        season = form.season_year.data or ""
        errors = {season: [m for msgs in form.errors.values() for m in msgs]}
        if form.season_year.errors:        # no usable season to attach the errors to
            errors = {"": form.season_year.errors}
        return _render(team, errors, {season: form.data.get("payroll_usd") or ""}, 400)

    season = int(form.season_year.data)
    exists = get_ro_db().execute(
        "SELECT 1 FROM team_stats WHERE team_id = ? AND season_year = ?", (team_id, season),
    ).fetchone()
    if exists is None:
        abort(404, f"{team['team_name']} has no {season} season row.")

    db = get_payroll_db()
    with db:
        if clearing:
            cur = db.execute(CLEAR_PAYROLL_SQL, (team_id, season))
        else:
            cur = db.execute(SET_PAYROLL_SQL, (int(form.payroll_usd.data), team_id, season))
    if cur.rowcount == 0:
        abort(404)
    flash(f"{season} payroll cleared." if clearing
          else f"{season} payroll set to {usd(int(form.payroll_usd.data))}.")
    return redirect(url_for("payroll.edit", team_id=team_id))

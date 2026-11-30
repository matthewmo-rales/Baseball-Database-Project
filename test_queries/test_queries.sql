-- Test queries for the Baseball Analytics Database (SQLite).
-- Five read-only SELECTs that show the database loaded and works.
-- Run:  python test_queries/run_test_queries.py
--  or:  sqlite3 database/baseball.db < test_queries/test_queries.sql
-- Each header starts with "-- T<n>:"; the runner splits on that line.

-- T1: Population check
-- Checks:   every relation is loaded and non-empty (7 loaded + player_notes,
--           which is app-written and may legitimately hold 0 rows).
-- Features: UNION ALL, COUNT(*), literal labels.
SELECT 'players' AS relation, COUNT(*) AS row_count FROM players
UNION ALL SELECT 'seasons',        COUNT(*) FROM seasons
UNION ALL SELECT 'divisions',      COUNT(*) FROM divisions
UNION ALL SELECT 'teams',          COUNT(*) FROM teams
UNION ALL SELECT 'batting_stats',  COUNT(*) FROM batting_stats
UNION ALL SELECT 'pitching_stats', COUNT(*) FROM pitching_stats
UNION ALL SELECT 'team_stats',     COUNT(*) FROM team_stats
UNION ALL SELECT 'player_notes',   COUNT(*) FROM player_notes;

-- T2: 2025 division standings
-- Checks:   foreign keys teams -> divisions and team_stats -> teams resolve;
--           generated columns win_pct and run_differential evaluate.
-- Features: 3-table JOIN, generated columns, multi-key ORDER BY.
SELECT d.league, d.division_name AS division, t.team_name AS team,
       s.wins AS W, s.losses AS L, s.win_pct, s.run_differential
FROM team_stats s
JOIN teams     t ON t.team_id     = s.team_id
JOIN divisions d ON d.division_id = t.division_id
WHERE s.season_year = 2025
ORDER BY d.league, d.division_name, s.wins DESC;

-- T3: Top 10 home run hitters, 2025
-- Checks:   players -> batting_stats join through the v_batting_season view;
--           ties share a rank (RANK keeps them, so more than 10 rows is possible).
-- Features: view, window function RANK() OVER, CTE, filter on the rank.
WITH ranked AS (
    SELECT player_id, full_name, home_runs,
           RANK() OVER (ORDER BY home_runs DESC) AS hr_rank
    FROM v_batting_season
    WHERE season_year = 2025
)
SELECT hr_rank AS rank, player_id, full_name AS player, home_runs
FROM ranked
WHERE hr_rank <= 10
ORDER BY hr_rank, full_name;

-- T4: Average wRC+ and WAR per 600 PA by position, qualified hitters
-- Checks:   hitter stats join to seasons; position values are valid.
-- Qualified: PA >= 3.1 x scheduled team games (same rule as analysis.sql;
--           scales automatically for the 60-game 2020 season).
-- Positions: C, 1B, 2B, 3B, SS, OF only (DH, IF and NULL are ambiguous).
-- Features: JOIN, GROUP BY, HAVING, aggregates, ORDER BY.
SELECT b.primary_position AS position,
       COUNT(*)                               AS seasons,
       ROUND(AVG(b.wrc_plus), 1)              AS avg_wrc_plus,
       ROUND(600.0 * SUM(b.war) / SUM(b.plate_appearances), 2) AS war_per_600_pa
FROM v_batting_season b
JOIN seasons s ON s.season_year = b.season_year
WHERE b.plate_appearances >= 3.1 * s.scheduled_games
  AND b.primary_position IN ('C','1B','2B','3B','SS','OF')
GROUP BY b.primary_position
HAVING COUNT(*) >= 30
ORDER BY avg_wrc_plus DESC;

-- T5: Batting WAR leader of each season
-- Checks:   per-season ranking works; multi-team players (team_id NULL)
--           are labelled rather than dropped.
-- Features: CTE, RANK() OVER (PARTITION BY ...), CASE, outer filter
--           (SQLite has no QUALIFY). Batting WAR only; ranked on unrounded
--           WAR, so a tie for first shows every tied player.
WITH ranked AS (
    SELECT season_year, player_id, full_name, team_id, war,
           RANK() OVER (PARTITION BY season_year ORDER BY war DESC) AS rnk
    FROM v_batting_season
)
SELECT season_year AS season, player_id, full_name AS player,
       CASE WHEN team_id IS NULL THEN 'Multi-team' ELSE team_id END AS team,
       ROUND(war, 1) AS war
FROM ranked
WHERE rnk = 1
ORDER BY season_year, player_id;

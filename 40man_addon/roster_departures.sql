-- Roster departure queries (Red Sox = team_id 111)
-- Adjust the window dates to the regular-season end (from dim_seasons) and today.


-- 0. See which transaction types actually appear before filtering on them.
SELECT type_code, type_desc, count(*)
FROM transactions
WHERE (from_team_id = 111 OR to_team_id = 111)
  AND transaction_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-05'
GROUP BY type_code, type_desc
ORDER BY count(*) DESC;


-- 1. Transactions-only view: every Red Sox move in the window.
--    Works right away after the transactions backfill, no snapshots needed.
--    Narrow it with a type_desc filter once you've seen query 0's output.
SELECT transaction_date, person_name, type_desc, description
FROM transactions
WHERE (from_team_id = 111 OR to_team_id = 111)
  AND transaction_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-05'
ORDER BY transaction_date, person_name;


-- 2. Snapshot view: anyone on the 40-man on ANY day in the window
--    who is not on the most recent snapshot, with their latest move.
--    Catches players who came and went between two endpoint snapshots.
WITH in_window AS (
    SELECT DISTINCT player_id, player_name
    FROM roster_snapshots
    WHERE team_id = 111
      AND roster_type = '40Man'
      AND snapshot_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-05'
),
latest AS (
    SELECT player_id
    FROM roster_snapshots
    WHERE team_id = 111
      AND roster_type = '40Man'
      AND snapshot_date = (
          SELECT max(snapshot_date)
          FROM roster_snapshots
          WHERE team_id = 111 AND roster_type = '40Man'
      )
),
last_move AS (
    SELECT DISTINCT ON (person_id)
           person_id, transaction_date, type_desc, description
    FROM transactions
    WHERE from_team_id = 111 OR to_team_id = 111
    ORDER BY person_id, transaction_date DESC, transaction_id DESC
)
SELECT w.player_name,
       m.transaction_date AS last_move_date,
       m.type_desc,
       m.description
FROM in_window w
LEFT JOIN latest l    ON l.player_id = w.player_id
LEFT JOIN last_move m ON m.person_id = w.player_id
WHERE l.player_id IS NULL
ORDER BY m.transaction_date NULLS LAST, w.player_name;

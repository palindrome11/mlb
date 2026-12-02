## Rosters

### Current 40 Man Roster 

```sql
SELECT
*
FROM roster_snapshots
WHERE team_id=111 AND snapshot_date = CURRENT_DATE AND roster_type ='40Man'
```

### Current Active Roster 

```sql
SELECT
*
FROM roster_snapshots
WHERE team_id=111 AND snapshot_date = CURRENT_DATE AND roster_type ='Active'
```

### 40 Man Roster difference between current roster and given a prior range
```sql
WITH in_window AS (
    SELECT DISTINCT player_id, player_name
    FROM roster_snapshots
    WHERE team_id = 111
      AND roster_type = '40Man'
      AND snapshot_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-30'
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
)
SELECT w.player_name
FROM in_window w
LEFT JOIN latest l ON l.player_id = w.player_id
WHERE l.player_id IS NULL 

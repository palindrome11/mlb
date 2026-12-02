### Simple SQL Query -> 40 Man Roster (in this case for the Red Sox (team_id=111))
```sql
SELECT 
*
FROM roster_snapshots 
WHERE roster_type='40Man' 
  AND EXTRACT(MONTH FROM snapshot_date)='12' 
  AND EXTRACT(YEAR FROM snapshot_date)='2026' 
  AND EXTRACT(DAY FROM snapshot_date)='2' 
  AND team_id = 111
```
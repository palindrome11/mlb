## All Transactions

```sql
SELECT
*
FROM transactions
ORDER BY transaction_date DESC, person_name DESC;
```

### All Transactions in a date range

``` sql
SELECT transaction_date, person_name, type_desc, description
FROM transactions
WHERE transaction_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-29'
ORDER BY transaction_date DESC , person_name;
```

### All Transactions for a given team in a date range

``` sql
SELECT transaction_date, person_name, type_desc, description
FROM transactions
WHERE (from_team_id = 111 OR to_team_id = 111)
  AND transaction_date BETWEEN DATE '2026-09-28' AND DATE '2026-11-29'
ORDER BY transaction_date, person_name;
```
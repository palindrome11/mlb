-- Schema change: 40-man roster snapshots + transactions
-- Run against mlb_dev first (feature branch), then prod after the PR merges.

BEGIN;

-- 1. Let roster_snapshots hold more than one roster type per day.
--    Existing rows are all active-roster snapshots, so they default to 'active'.
ALTER TABLE roster_snapshots
    ADD COLUMN roster_type text NOT NULL DEFAULT 'active';

ALTER TABLE roster_snapshots
    ADD CONSTRAINT roster_snapshots_roster_type_chk
    CHECK (roster_type IN ('active', '40Man'));

-- Default PK name is roster_snapshots_pkey; confirm with \d roster_snapshots.
ALTER TABLE roster_snapshots
    DROP CONSTRAINT roster_snapshots_pkey;

ALTER TABLE roster_snapshots
    ADD PRIMARY KEY (snapshot_date, team_id, roster_type, player_id);


-- 2. One row per MLB transaction (id comes from the API).
--    No FK to dim_players: many transactions involve minor leaguers
--    who will never be in dim_players.
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id    bigint      PRIMARY KEY,
    person_id         integer,
    person_name       text,
    from_team_id      integer,
    to_team_id        integer,
    type_code         text,
    type_desc         text,
    description       text,
    transaction_date  date,
    effective_date    date,
    resolution_date   date,
    payload           jsonb       NOT NULL,
    first_seen_at     timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS transactions_person_idx
    ON transactions (person_id);
CREATE INDEX IF NOT EXISTS transactions_from_team_date_idx
    ON transactions (from_team_id, transaction_date);
CREATE INDEX IF NOT EXISTS transactions_to_team_date_idx
    ON transactions (to_team_id, transaction_date);

COMMIT;

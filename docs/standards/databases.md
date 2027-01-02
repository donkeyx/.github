# Databases

Postgres (18 for the moment), one schema per app (`deaddrop`, `ih`), and an app role that isn't a superuser. Nothing lives in `public`. SQLite is fine for local and single-user mode.

Based on the [Postgres docs](https://www.postgresql.org/docs/current/ddl.html) and the wiki's [Don't Do This](https://wiki.postgresql.org/wiki/Don't_Do_This) page.

## Normalisation

Normalise to get rid of real update anomalies and duplicated facts that can drift. Roughly 3NF/BCNF where it pays off. It's a guide, not a score to max out.

The rule: **if two copies can disagree and it would matter, fix it. otherwise, keep it simple.**

### What we don't do

* split tables for purity. addresses, names and small sets of values stay as columns
* lookup tables for tiny fixed enums. use a `CHECK` constraint or a Postgres enum
* chase 4NF, 5NF or 6NF
* add joins nobody needs

### Fine by default, no ADR needed

* **derived or cached columns**, when they're cheap and stay correct. prefer a generated column (`GENERATED ALWAYS AS (...) STORED`), so it can't drift
* **snapshots and copies that are point-in-time on purpose.** scenario inputs, quotes, what a price was when you bought. they're facts about that moment, not copies of the live data
* **read-side denormalisation for a real query need.** cached totals, materialised views, search projections, with the source of truth somewhere else
* **external or on-behalf-of data, kept as received.** anything we store for someone else or take in from outside: third-party API payloads, imported files, webhooks, other systems' records. keep it raw or as a snapshot, e.g. `payload jsonb` (or `bytea` for opaque blobs) plus `source`, `source_version`, `received_at` and the external id. that row is the record of "what they sent", so don't normalise it and don't update it in place. pull out only the fields we own or query on, into our own tables, with a reference back to the raw row
* **`jsonb` for data that really has no fixed shape.** once you filter, join or index on a key regularly, promote it to a real column

### When to write it down

Only when a choice risks the data disagreeing with itself: a hand-maintained copy that the app has to keep in sync, the same fact stored in two live tables, or a cross-row rule the schema can't enforce. Put one line in the migration comment saying why and what keeps it right, or write an ADR if it's a big call. Everyday pragmatic choices don't need paperwork.

## Types

* `timestamptz` for instants. never `timestamp` without a time zone, and never `text`
* `date` for calendar dates
* money is `bigint` cents (or `numeric`). never `float`
* rates and percentages are integer basis points, with the unit in the name (`management_fee_bps`)
* `boolean` for flags, not `0`/`1` integers
* `text` with a `CHECK` if it needs a limit, not `varchar(n)`
* small fixed value sets are `text` plus a `CHECK (x IN (...))`, or a Postgres enum if the values almost never change. no lookup table. pick one case for the values and stick to it
* `NULL` means unknown or not set. don't use `''` as a fake null

## Ids

* `uuid` type for entity ids, UUIDv7 so they sort by time (`uuidv7()` is built into Postgres 18, or generate it in the app)
* `bigint generated always as identity` is fine for internal lookup tables. no `serial`
* never expose sequential ids publicly
* capability tokens (share links, sessions) are at least 128 random bits. store a hash if the token is the secret


### Why UUIDv7

* **time-ordered.** keyset pagination and batch jobs walk by id in creation order, and a time window can be scanned by id range. build the bounds from timestamps:

  ```sql
  -- lowest possible v7 id for a timestamp (ms precision)
  -- (lpad(to_hex((extract(epoch FROM $1::timestamptz) * 1000)::bigint), 12, '0') || '70008000000000000000')::uuid
  SELECT loan_id, created_at FROM ih.loan
   WHERE loan_id >= $1 AND loan_id < $2   -- floor('2027-01-01'), floor('2027-01-02')
   ORDER BY loan_id LIMIT 1000;
  ```

* **index friendly.** new ids land at the end of the b-tree, so there are far fewer page splits than with random v4
* **globally unique.** merging, moving or copying data between databases or environments basically never conflicts
* Postgres 18 has `uuidv7()` built in. in Go, `uuid.NewV7()` from `github.com/google/uuid`, when the app needs the id before the insert

Caveats:

* the timestamp is only millisecond precision, and the id gives away when the row was created
* `created_at` stays the business timestamp. don't parse it back out of the id

### Ids in URLs

* UUIDv7 in URLs is fine (`/loans/{loan_id}`). all it gives away is the creation time, access is always checked, and it doesn't leak counts the way serial ids do
* capability URLs, where having the link is what grants access (share links, secret links), never use the primary key. they get a separate random token, at least 128 bits from `crypto/rand` and base64url encoded. that way access doesn't depend on how random the id is, and the link can be revoked or rotated without touching the row
* dead-drop already does this: its ids are 128 random bits (`mintID` in `server/server.go`), and the decryption key sits in the URL fragment, so it never reaches the server. it's a deliberate exception to "new ids are UUIDv7", and its ids stay random

## Constraints

* every table has a primary key
* `NOT NULL` by default. nullable needs a reason
* foreign keys always, with `ON DELETE` spelled out (`CASCADE`, `RESTRICT` or `SET NULL`)
* `CHECK` for value ranges and enums. `UNIQUE` for natural keys
* always name constraints in the migration (`CONSTRAINT loan_pkey PRIMARY KEY (loan_id)`), using the Postgres default suffixes from [naming](naming.md#database)
* cross-row rules (same account on both sides) should use composite FKs where you can, and triggers only where you can't

## Naming

See [naming](naming.md#database): singular snake_case tables (the table is the type), `<table>_id` primary keys with the same name on the FK, schema-qualified everything, `_at`/`_on`/`is_`/`_cents`/units in the name, and `<table>_<cols>_idx` indexes.

## Indexes

* every FK column gets an index, unless a PK or unique index already starts with it
* indexes on existing tables use `CREATE INDEX CONCURRENTLY`, in a migration file of their own marked `-- migrate:no-transaction` (see [migrations](#migrations)). a brand new empty table can create its indexes normally in the same file
* in a multi-column index, equality columns go first, then range and sort columns: `(account_id, created_at DESC)` for "this account's newest first"
* partial indexes are named for what they're for: `session_active_idx ... WHERE revoked_at IS NULL`
* no speculative indexes. each one is backed by a real query, and the migration says which one
* names follow [naming](naming.md#database): `<table>_<cols>_idx`

## Queries

Assume every table grows. The small table that gets read whole is the one that causes trouble six months later.

* **no unbounded reads.** every list query uses keyset pagination (`WHERE (created_at, loan_id) < ($1, $2) ORDER BY created_at DESC, loan_id DESC LIMIT $3`), which matches the API's cursor style. the server enforces a max page size
* batch jobs walk the table in keyset batches too, never load-all
* explicit column lists. no `SELECT *`
* no N+1. load related rows in one go with `WHERE loan_id = ANY($1)`
* no exact `COUNT(*)` on large or growing tables unless something really needs it. return "has more" (fetch `limit + 1`), or use an estimate (`pg_class.reltuples`)
* every `WHERE` and `ORDER BY` on a hot path is backed by an index. `EXPLAIN` new queries in review
* each service sets a `statement_timeout` on its role or connection string as a safety net (e.g. 5s, set per service)
* pragmatism: small fixed reference data (a handful of enum-like rows) can be read whole. put a comment on the query saying why

## Timestamps

* `created_at timestamptz NOT NULL DEFAULT now()` on every entity table
* `updated_at` on rows that change, set by the app or a trigger
* store UTC and convert at the edge

## Migrations

Forward-only, and written so the old and new app can run against the same schema at the same time. A bad release rolls back the image, not the schema.

### Files

* `NNNNNN_short_name.up.sql`, embedded with `go:embed`, applied in order and recorded in `schema_migrations`. no down migrations. fix a bad one with a new one
* never edit a migration that has run anywhere that matters
* each file starts with a comment saying why, plus `expand` or `contract` if it's part of a parallel change
* each file runs in its own transaction, unless its first line is `-- migrate:no-transaction` (needed for `CREATE INDEX CONCURRENTLY`)
* the runner sets `lock_timeout = '5s'` so a migration waiting on a busy table fails fast instead of queueing every query behind it. a file can override it with its own `SET lock_timeout`

### Expand and contract

Zero-downtime releases are a hard rule. During a rollout, the previous release's pods and the new ones run against the same schema. So every migration has to work with both, and nothing is ever dropped, renamed or retyped while the previous release still reads or writes it.

* **additive changes are one release:** a new table, a nullable column or a column with a default, a new index
* **a rename is two releases:**
  * **R1:** add the new column, keep the two in sync, and switch the app to the new name
  * **R2:** drop the old column
* **a type change that keeps the column name is three releases:**
  * **R1:** add `x_new`. dual-write, read `x_new`
  * **R2:** drop the old `x`, add the final `x`, backfill it, dual-write `x_new` and `x`, and read `x`
  * **R3:** drop `x_new`
* adding `NOT NULL` to an existing column: R1 writes it everywhere and backfills, R2 adds the constraint

Dual-writing is done by a small sync trigger, not by the app. That way each release only touches its own column, and the previous release's pods still get theirs filled in. If the app does the dual-write itself, you need an extra "stop writing the old one" release before every drop, or the previous pods' writes fail.

Backfill by touching rows. Once the sync trigger is in place, `UPDATE t SET old_col = old_col` fires it on every row and fills the new column. There's no separate backfill logic, and the trigger is the one place the mapping lives.

Verify each step straight away, don't wait days and hope. Once a release is out, force the path and check it:

* run a query over every row that counts where the new column `IS DISTINCT FROM` what the old one maps to. it has to be 0
* fire the trigger on purpose, a real write or a no-op touch on one row, and check the new column followed it
* before a drop, check nothing still reads or writes the old column (grep the code, `pg_stat_statements` if it's on)

If those pass, ship the next release. Only wait when the behaviour depends on inputs you can't force, like a monthly job, a rare code path or a traffic pattern. Most of the time you can force it.

* **batched is the default for every table:** 1,000 rows by primary key range, one transaction each, with a 1s sleep between batches. WAL stays gentle, autovacuum gets room, and no row stays locked for long. both numbers can be tuned per migration
* judge by write traffic and lock duration, not by size. a single `UPDATE` holds a row lock on every row it touches until it commits, so even a small hot table blocks writers (lock waits, timeouts, possible deadlocks)
* a single statement is a judgement call, only for a cold table (little write traffic) where it finishes in well under a second. say why in the migration
* keep `lock_timeout` on. a batch that can't get its locks gives up instead of queueing behind live traffic. the migration fails, the rollout stops, and since the backfill only touches unfilled rows, a rerun picks up where it left off
* a batched backfill can't run inside one migration transaction, so it's its own `-- migrate:no-transaction` step: a loop that commits each batch (a `DO` block or procedure with `COMMIT`), or driven by the runner
* the contract step only goes ahead once a check confirms no unfilled rows are left. the migration raises an error otherwise, which fails the hook Job and stops the rollout
* an `updated_at` trigger mustn't bump timestamps during the touch. have it skip when only the synced columns changed, or only set `updated_at` when the real columns are `IS DISTINCT FROM` their old values
* the sync trigger has to fill the new column when it's `NULL`, not only when the old one changed, or the touch does nothing

rc/promote keeps the extra releases cheap: each step is just an rc and a promote.

Worked example: `repay_scenario.start_on` is `TEXT` and should be a `date`, under the same name.

```sql
-- 000023_repay_scenario_start_on_date.up.sql
-- expand 1/3: add start_on_new as a date. the trigger keeps both in sync, so R0 pods
-- (writing TEXT start_on) and R1 pods (writing start_on_new) both work
ALTER TABLE ih.repay_scenario ADD COLUMN start_on_new date;

CREATE FUNCTION ih.repay_scenario_sync_start_on() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.start_on_new IS NULL THEN NEW.start_on_new := NEW.start_on::date;
    ELSE NEW.start_on := NEW.start_on_new::text; END IF;
  ELSIF NEW.start_on IS DISTINCT FROM OLD.start_on OR NEW.start_on_new IS NULL THEN
    NEW.start_on_new := NEW.start_on::date;
  ELSIF NEW.start_on_new IS DISTINCT FROM OLD.start_on_new THEN
    NEW.start_on := NEW.start_on_new::text;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER repay_scenario_sync_start_on_trg BEFORE INSERT OR UPDATE ON ih.repay_scenario
  FOR EACH ROW EXECUTE FUNCTION ih.repay_scenario_sync_start_on();
```

Then the backfill, in its own file: touch the rows in batches so the trigger fills `start_on_new`.

```sql
-- migrate:no-transaction
-- 000024_repay_scenario_start_on_backfill.up.sql
-- backfill start_on_new: 1,000 rows per transaction, 1s apart (tune per migration)
SET lock_timeout = '5s';
DO $$
DECLARE
  batch_size constant int     := 1000;
  pause      constant numeric := 1;
  last_id    text := '';
  batch      text[];
BEGIN
  LOOP
    SELECT array_agg(scenario_id ORDER BY scenario_id) INTO batch
      FROM (SELECT scenario_id FROM ih.repay_scenario
             WHERE scenario_id > last_id ORDER BY scenario_id LIMIT batch_size) s;
    EXIT WHEN batch IS NULL;
    UPDATE ih.repay_scenario SET start_on = start_on
     WHERE scenario_id = ANY (batch) AND start_on_new IS NULL;
    last_id := batch[array_length(batch, 1)];
    COMMIT;
    PERFORM pg_sleep(pause);
  END LOOP;
END $$;
```

The R1 app reads and writes `start_on_new` only.

```sql
-- 000027_repay_scenario_start_on_date_swap.up.sql
-- expand 2/3: swap TEXT start_on for a date start_on. R1 pods still use start_on_new,
-- so the trigger keeps syncing (same function, now date to date, no casts)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM ih.repay_scenario WHERE start_on_new IS NULL) THEN
    RAISE EXCEPTION 'repay_scenario.start_on_new not fully backfilled, not dropping start_on';
  END IF;
END $$;
DROP TRIGGER repay_scenario_sync_start_on_trg ON ih.repay_scenario;
ALTER TABLE ih.repay_scenario DROP COLUMN start_on;
ALTER TABLE ih.repay_scenario ADD COLUMN start_on date;
CREATE OR REPLACE FUNCTION ih.repay_scenario_sync_start_on() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.start_on := COALESCE(NEW.start_on, NEW.start_on_new);
    NEW.start_on_new := NEW.start_on;
  ELSIF NEW.start_on IS DISTINCT FROM OLD.start_on THEN
    NEW.start_on_new := NEW.start_on;
  ELSIF NEW.start_on_new IS DISTINCT FROM OLD.start_on_new OR NEW.start_on IS NULL THEN
    NEW.start_on := NEW.start_on_new;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER repay_scenario_sync_start_on_trg BEFORE INSERT OR UPDATE ON ih.repay_scenario
  FOR EACH ROW EXECUTE FUNCTION ih.repay_scenario_sync_start_on();
```

`000028` is the same batched loop as `000024`, touching `SET start_on_new = start_on_new` where `start_on IS NULL`. Then:

```sql
-- 000029_repay_scenario_start_on_not_null.up.sql
-- expand 2/3: every row has a date start_on now, so lock it in
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM ih.repay_scenario WHERE start_on IS NULL) THEN
    RAISE EXCEPTION 'repay_scenario.start_on not fully backfilled';
  END IF;
END $$;
ALTER TABLE ih.repay_scenario ALTER COLUMN start_on SET NOT NULL;
```

On a big table, `SET NOT NULL` scans the table under an exclusive lock. Add `CHECK (start_on IS NOT NULL) NOT VALID`, `VALIDATE` it in its own step, and then `SET NOT NULL` skips the scan.

All of these run in the pre-upgrade hook, so they're done before any R2 pod starts. The R2 app reads and writes `start_on` (a `date`) only.

```sql
-- 000031_repay_scenario_start_on_date_contract.up.sql
-- contract 3/3: R2 pods never touch start_on_new
DROP TRIGGER repay_scenario_sync_start_on_trg ON ih.repay_scenario;
DROP FUNCTION ih.repay_scenario_sync_start_on();
ALTER TABLE ih.repay_scenario DROP COLUMN start_on_new;
```

Each step only drops what the release before it had already stopped using, so there's never a blip.

### Running them

* the binary has a `migrate` subcommand (`dead-drop migrate`) that applies anything pending and exits
* the Helm chart runs it as a `pre-install,pre-upgrade` hook Job with the same image and env, `backoffLimit: 0`, and `hook-delete-policy: before-hook-creation,hook-succeeded`. if the chart creates the db secret itself, that secret needs to be a hook with a lower weight, or it won't exist yet
* the runner takes `pg_advisory_xact_lock` in each transaction (and the session-level `pg_advisory_lock` around no-transaction files), so two runners can't collide
* a failed migration fails the Job, which fails the upgrade. the new pods never start and the old ones keep serving
* on startup the app only checks that the schema is at least the newest migration it embeds. if it isn't, readiness fails with a clear message. it never migrates on boot in prod
* `make dev` runs `migrate` before starting the app, so local stays zero-config
* CI runs every migration against a real Postgres on the same major as prod

### Backups

* handled at the platform level (scheduled snapshots and point-in-time recovery). no manual dump before each deploy
* expand and contract is what makes a deploy safe to roll back. the backup is for disasters

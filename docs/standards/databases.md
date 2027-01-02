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

## Constraints

* every table has a primary key
* `NOT NULL` by default. nullable needs a reason
* foreign keys always, with `ON DELETE` spelled out (`CASCADE`, `RESTRICT` or `SET NULL`)
* `CHECK` for value ranges and enums. `UNIQUE` for natural keys
* cross-row rules (same account on both sides) should use composite FKs where you can, and triggers only where you can't

## Naming

* `snake_case` everything. new tables are singular (`holding`, `loan`). don't rename existing ones just for this
* the primary key is `<table>_id`, and foreign keys use the same name as the column they point at
* let Postgres name constraints (`_pkey`, `_fkey`, `_key`, `_check`). indexes are `<table>_<cols>_idx`
* times end in `_at` (`timestamptz`) and dates end in `_on` (`date`)

## Indexes

* every FK column gets an index, unless a PK or unique index already starts with it
* partial indexes for sparse columns (`WHERE x IS NOT NULL`)
* don't index on a guess. add one when a query needs it, and say which query in the migration
* on big live tables use `CREATE INDEX CONCURRENTLY` in its own migration, outside a transaction

## Timestamps

* `created_at timestamptz NOT NULL DEFAULT now()` on every entity table
* `updated_at` on rows that change, set by the app or a trigger
* store UTC and convert at the edge

## Migrations

* forward-only. no down migrations. fix a bad one with a new one
* files are `NNNNNN_short_name.up.sql`, embedded with `go:embed`, applied in order in a transaction, and recorded in `schema_migrations`
* never edit a migration that has run anywhere that matters
* each file starts with a comment saying why, and any normal-form exception goes there too
* breaking changes are expand then contract: add the new thing, backfill, switch the app, drop the old thing in a later release. old and new pods run side by side during a rollout
* apply them at startup or in a job before the rollout, not by hand
* CI runs them against a real Postgres on the same major as prod

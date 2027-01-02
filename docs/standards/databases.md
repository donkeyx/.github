# Databases

Postgres (18 for the moment), one schema per app (`deaddrop`, `ih`), and an app role that isn't a superuser. Nothing lives in `public`. SQLite is fine for local and single-user mode.

Based on the [Postgres docs](https://www.postgresql.org/docs/current/ddl.html) and the wiki's [Don't Do This](https://wiki.postgresql.org/wiki/Don't_Do_This) page.

## Normal form

Default target is **BCNF**: every determinant is a candidate key. In plain words, each fact lives in one place, and every column depends on the key, the whole key, and nothing but the key.

Exceptions are fine, but they have to be one of these named ones, and each one needs a short written reason in a comment in the migration or an ADR:

* **read-side denormalisation.** cached totals, materialised views, search projections. the source of truth lives somewhere else. say how it's kept in sync (trigger, refresh job, rebuilt on write)
* **external or on-behalf-of data, kept as received.** anything we store for someone else or take in from outside: third-party API payloads, imported files, webhooks, other systems' records. keep it raw or as a snapshot, e.g. `payload jsonb` (or `bytea` for opaque blobs) plus `source`, `source_version`, `received_at` and the external id. that row is the system of record for "what they sent", so don't normalise it and don't update it in place. pull out only the fields we own or query on, into our own tables, with a reference back to the raw row
* **truly schemaless.** `jsonb` for data that really has no fixed shape (user-defined attributes, provider metadata we just show). once you filter, join or index on a key regularly, promote it to a real column
* **snapshots and what-if inputs.** values captured on purpose at a point in time, like scenario inputs or a quote. they're facts about that snapshot, not copies of the live data

## Types

* `timestamptz` for instants. never `timestamp` without a time zone, and never `text`
* `date` for calendar dates
* money is `bigint` cents (or `numeric`). never `float`
* rates and percentages are integer basis points, with the unit in the name (`management_fee_bps`)
* `boolean` for flags, not `0`/`1` integers
* `text` with a `CHECK` if it needs a limit, not `varchar(n)`
* enums are `text` plus a `CHECK (x IN (...))`, which is easier to change than `CREATE TYPE ... AS ENUM`. pick one case for the values and stick to it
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

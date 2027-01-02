# Naming

> "Any fool can write code that a computer can understand. Good programmers write code that humans can understand." — Martin Fowler

The idea comes from Rails. I never cared much for the MVC, but I loved that the table told you the model and you never had to look it up. Same here: if you know one name, you should be able to guess the rest.

Pragmatism over purity. Existing names that differ but work can stay until someone's in there anyway. New stuff follows this.

## The chain

Know the table, get everything else:

| you have | you get |
| --- | --- |
| table `loan` | Go type `Loan` in `internal/loan` |
| | primary key `loan.loan_id` |
| | FK in other tables: `loan_id`, same name, so a join reads `loan_rate.loan_id = loan.loan_id` |
| | store `loan.Store` in `internal/loan/postgres.go` |
| | API `/loans`, `/loans/{loan_id}` |
| | JSON key `loan_id`, everywhere it shows up |
| child table `loan_rate` | type `loan.Rate` (`LoanRate` if it lived outside the package), path `/loans/{loan_id}/rates` |
| | index `loan_rate_loan_id_idx` |

Tables are singular because the table is the type and its rows are instances of it. `account` is `Account` and `loan_rate` is `LoanRate`, just snake to Pascal, with no pluralising rules and no irregular plurals (`person`/`people`). HTTP paths stay plural, because a path is a collection of resources. That's normal REST and it's fine.

Worked example, from table to store to type to API:

```sql
-- loan_rate: rate history per loan
CREATE TABLE ih.loan_rate (
  loan_rate_id    uuid NOT NULL DEFAULT uuidv7(),
  loan_id         uuid NOT NULL,
  effective_on    date NOT NULL,
  annual_rate_bps bigint NOT NULL,
  is_fixed        boolean NOT NULL DEFAULT false,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT loan_rate_pkey PRIMARY KEY (loan_rate_id),
  CONSTRAINT loan_rate_loan_id_fkey FOREIGN KEY (loan_id) REFERENCES ih.loan (loan_id) ON DELETE CASCADE,
  CONSTRAINT loan_rate_annual_rate_bps_check CHECK (annual_rate_bps >= 0)
);
CREATE INDEX loan_rate_loan_id_idx ON ih.loan_rate (loan_id, effective_on DESC);
```

```go
// internal/loan/loan.go
type Rate struct {
	LoanRateID    uuid.UUID `json:"loan_rate_id"`
	LoanID        uuid.UUID `json:"loan_id"`
	EffectiveOn   time.Time `json:"effective_on"` // date only
	AnnualRateBPS int64     `json:"annual_rate_bps"`
	IsFixed       bool      `json:"is_fixed"`
	CreatedAt     time.Time `json:"created_at"`
}

// internal/loan/postgres.go
func (s *Store) Rates(ctx context.Context, loanID uuid.UUID) ([]Rate, error)
```

```
GET /loans/{loan_id}/rates      # huma operation id: list-loan-rates
```

## Database

| thing | convention | example |
| --- | --- | --- |
| table | singular snake_case | `account`, `loan_rate` |
| primary key | `<table>_id` | `account.account_id` |
| foreign key | same name as the key it points at | `account_id` |
| join table (pure) | `<a>_<b>`, singular, alphabetical | `holding_person` |
| join with its own data | give it a real name | `ownership` (has `share_bps`) |
| instant | `_at`, `timestamptz` | `created_at`, `updated_at`, `expires_at` |
| calendar date | `_on`, `date` | `opened_on` |
| boolean | `is_` / `has_` | `is_admin`, `has_offset` |
| money | `_cents`, `bigint` | `price_cents` |
| other units | unit in the name | `_bps`, `_pct`, `_bytes`, `_seconds`, `_m2` |
| enum values | lowercase snake_case | `interest_only` |
| primary key constraint | `<table>_pkey` | `loan_pkey` |
| foreign key constraint | `<table>_<column>_fkey` | `loan_account_id_fkey` |
| unique constraint | `<table>_<cols>_key` | `account_email_key` |
| check constraint | `<table>_<column>_check` | `loan_term_years_check` |
| exclusion constraint | `<table>_<cols>_excl` | `booking_room_id_period_excl` |
| index | `<table>_<cols>_idx` | `loan_account_id_idx` |
| partial index | `<table>_<purpose>_idx` | `session_active_idx` |
| trigger | `<table>_<action>_trg` | `loan_set_updated_at_trg` |
| sequence | none, use identity columns | |
| schema | app name, always qualified | `deaddrop.secret`, `ih.account` |
| outside data kept as received | `<source>_<thing>` with `payload jsonb` | `corelogic_valuation` |

Constraint and index names use Postgres's own default suffixes, so the names we write and the ones it generates look the same. Always name constraints explicitly in migrations anyway, so every environment ends up with the same names.

Everything is schema-qualified (`ih.user`), so reserved words like `user` or `order` don't bite. If something ever isn't qualified, quote the name or pick another one.

When a schema moves to these names, rename it in one go. `ALTER TABLE ... RENAME` is cheap. Don't leave it half and half, because that's worse than either.

## Go

| thing | convention | example |
| --- | --- | --- |
| package | singular feature noun, lowercase | `loan`, `secret`, `portfolio` |
| files | lowercase, by role | `loan.go` (types), `service.go`, `handler.go`, `postgres.go` |
| main type | may match the package | `loan.Loan`, like `time.Time` |
| everything else | no stutter | `loan.Store`, not `loan.LoanStore` |
| constructor | `New` for the main thing, `NewX` otherwise | `loan.NewStore(db)`, `loan.NewService(store)` |
| getter | no `Get` | `Rate()`, not `GetRate()` |
| initialisms | all caps | `LoanID`, `URL`, `HTTPClient` |
| binary | `cmd/<name>/`, where the name is the binary | `cmd/dead-drop` |

## HTTP

| thing | convention | example |
| --- | --- | --- |
| resources | plural, kebab-case | `/loans`, `/rental-quotes` |
| nested | parent then child | `/loans/{loan_id}/rates` |
| path params | `{<singular>_id}` | `{loan_id}` |
| prefix | `/api/v1` when the same server also serves a UI | `/api/v1/secrets` |
| JSON fields | snake_case, same as the column | `principal_cents`, `created_at` |
| health | `/livez` (live), `/readyz` (ready) | `/healthz` is an alias of `/livez` |
| metrics | `/metrics` | |
| spec | `/openapi.json` | |
| port | `:8080` | |

## Config

| thing | convention | example |
| --- | --- | --- |
| env var | `<APP>_<THING>`, upper snake | `IH_DATABASE_URL`, `DEADDROP_STORE` |
| `<APP>` | repo name without the hyphens, or a short alias picked once and put in the README | `DEADDROP`, `IH` |
| standard vars | keep their own names | `OTEL_*`, `PORT` |
| Helm values | the chart's `env:` uses the exact env var names. structured values map straight across | `database.url` is `IH_DATABASE_URL` |

## Repos, images and Kubernetes

| thing | convention | example |
| --- | --- | --- |
| repo | lowercase kebab-case | `dead-drop` |
| image | repo name | `donkeyx/dead-drop`, `ghcr.io/donkeyx/dead-drop` |
| main binary | repo name | `dead-drop` |
| Helm chart, release, namespace | repo name | `helm upgrade --install dead-drop -n dead-drop` |
| k8s labels | `app.kubernetes.io/*` | `name` = chart, `instance` = release, `component` = `web`/`worker`/`migrate`, `version`, `managed-by` |
| k8s objects | `<release>-<component>` | `dead-drop-web` |
| Terraform resource labels | snake_case, `main` when there's only one | `google_compute_network.main` |
| Terraform cloud names | kebab-case `<env>-<app>-<thing>` | `prod-dead-drop-db` |
| Terraform files | `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf` | |
| workflows | see [CI/CD](cicd.md#workflow-files) | `ci.yml` / CI, job ids `go`, `docker` |

## Git

| thing | convention | example |
| --- | --- | --- |
| branch | `<prefix>/<short-desc>`, with the same prefixes as commits | `feat/loan-rates`, `fix/promote-retag`, `chore/…`, `ci/…`, `docs/…` |
| commit and PR title | conventional prefix, lowercase | `feat: add loan rates` |
| release tag | `vX.Y.Z` | `v3.1.0` |
| release candidate | `vX.Y.Z-rc.N` | `v3.1.0-rc.3` |
| chart version | same as the app | |

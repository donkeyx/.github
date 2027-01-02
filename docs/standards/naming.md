# Naming

> "Any fool can write code that a computer can understand. Good programmers write code that humans can understand." — Martin Fowler

The idea comes from Rails. I never cared much for the MVC, but I loved that a `loans` table just meant a `Loan` model and you never had to look it up. Same here: if you know one name, you should be able to guess the rest.

Pragmatism over purity. Existing names that differ but work can stay until someone's in there anyway. New stuff follows this.

## The chain

Know the table, get everything else:

| you have | you get |
| --- | --- |
| table `loans` | Go type `Loan` in `internal/loan` |
| | FK in other tables: `loan_id` |
| | store `loan.Store` in `internal/loan/postgres.go` |
| | API `/loans`, `/loans/{loan_id}` |
| | JSON key `loan_id` when something points at one |
| child table `loan_rates` | type `loan.Rate`, path `/loans/{loan_id}/rates` |
| | index `loan_rates_loan_id_idx` |

Worked example, from table to store to type to API:

```sql
-- loan_rates: rate history per loan
CREATE TABLE loan_rates (
  id             uuid PRIMARY KEY DEFAULT uuidv7(),
  loan_id        uuid NOT NULL REFERENCES loans (id) ON DELETE CASCADE,
  effective_on   date NOT NULL,
  annual_rate_bps bigint NOT NULL CHECK (annual_rate_bps >= 0),
  is_fixed       boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX loan_rates_loan_id_idx ON loan_rates (loan_id, effective_on DESC);
```

```go
// internal/loan/loan.go
type Rate struct {
	ID            uuid.UUID `json:"id"`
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
| table | plural snake_case | `accounts`, `loan_rates` |
| primary key | `id` | `accounts.id` |
| foreign key | `<singular>_id` | `account_id` |
| join table (pure) | `<a>_<b>`, both plural, alphabetical | `holdings_people` |
| join with its own data | give it a real name | `ownerships` (has `share_bps`) |
| instant | `_at`, `timestamptz` | `created_at`, `updated_at`, `expires_at` |
| calendar date | `_on`, `date` | `opened_on` |
| boolean | `is_` / `has_` | `is_admin`, `has_offset` |
| money | `_cents`, `bigint` | `price_cents` |
| other units | unit in the name | `_bps`, `_pct`, `_bytes`, `_seconds`, `_m2` |
| enum values | lowercase snake_case | `interest_only` |
| index | `<table>_<cols>_idx` | `loans_account_id_idx` |
| constraints | leave Postgres defaults | `_pkey`, `_fkey`, `_key`, `_check` |
| schema | app name | `deaddrop`, `ih` |
| outside data kept as received | `<source>_<things>` with `payload jsonb` | `corelogic_valuations` |

When a schema moves to these names, rename it in one go. `ALTER TABLE ... RENAME` is cheap. Don't leave it half singular and half plural, because that's worse than either.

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
| health | `/healthz` (live), `/readyz` (ready) | |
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

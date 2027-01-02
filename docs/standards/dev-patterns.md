# Dev patterns

The stuff that isn't language specific. Everything in these docs comes back to three ideas, so they go first.

## Principles

### Loose coupling

You should be able to change one piece without the others noticing.

* interfaces are small and live with the code that uses them, not next to the implementation. accept interfaces, return structs
* pass dependencies in explicitly (`server.New(store, logger, cfg)`). no package-level mutable globals, and no `init()` that wires things up or changes another package's behaviour
* packages talk through a narrow exported API. if a caller needs to reach into your internals, the boundary is in the wrong spot
* the same goes across services: an HTTP API with an OpenAPI spec, not a shared database

### High cohesion

Each package has one clear job, and everything for that job lives together.

* organise by domain or feature (`loan`, `store`, `turnstile`), not by layer or kind. no `models/`, `handlers/`, `services/`, `utils/`
* if you can't say what a package does in one sentence without "and", split it
* a package that keeps growing (20+ files) usually has two jobs hiding in it

### Convention over configuration

Every repo looks and runs the same, so there's nothing to relearn.

* the zero-config path works. `make run` or `docker run` starts something useful with sane defaults, and config only covers what really varies (urls, secrets, sizes)
* the same repo layout everywhere: `cmd/`, `internal/`, `deploy/helm/<repo>/`, `docs/`, `CHANGELOG.md`
* the same Makefile targets everywhere: `build`, `test`, `lint`, `tidy`, `run`, `docker`. extra ones are fine, these ones always exist and do the same thing
* env vars are `<REPO>_<THING>` (`DEADDROP_STORE`, `IH_DATABASE_URL`), plus the standard `OTEL_*` and `PORT`
* HTTP services listen on `:8080` by default, with `/livez`, `/readyz`, `/metrics` (when exposed) and `/openapi.json` at the same paths
* the same workflow file names and job ids in every repo (see [CI/CD](cicd.md))

The rest of this doc, and the [Go](go.md), [databases](databases.md) and [CI/CD](cicd.md) docs, are these three applied to one area.

## PRs and commits

* small PRs that do one thing. if the description needs "and also", it's probably two PRs
* squash merge. the PR title becomes the commit
* conventional prefixes, lowercase titles: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`, `build:`, `perf:`. add `!` for breaking, e.g. `feat!: move module to /v3`
* the PR body says what changed and why, and how you checked it
* Renovate PRs are grouped by the shared preset. majors stay on their own

## ADRs

For the big calls that someone (probably me in a year) will ask "why did we do this" about.

* live in `docs/adr/NNNN-short-title.md` in the repo they affect. cross-repo ones go in this repo
* copy [the template](../adr/0000-template.md): context, decision, consequences, status
* write one for: a dependency that's hard to swap out (router, db, auth), a datastore or schema exception (see [databases](databases.md)), breaking API or module changes, auth and security design, and changes to the release flow
* don't edit an accepted ADR. write a new one that supersedes it

## HTTP APIs

The API is the narrow boundary between services (loose coupling), and the same paths everywhere keep it convention over configuration.


* [huma v2](https://huma.rocks/) on stdlib `net/http`. the OpenAPI 3.1 spec comes from the code, so it can't drift
* serve the spec at `/openapi.json`, plus a docs UI
* errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`, which is huma's default. existing APIs with an older error shape can keep it, just write down why
* JSON field names are camelCase. keep whatever an existing API already uses
* times are RFC 3339 in UTC. money is integer cents. ids are strings
* health: `/livez` for liveness and `/readyz` for readiness. readiness checks dependencies, liveness doesn't
* set `ReadHeaderTimeout` and the other `http.Server` timeouts, and shut down cleanly on SIGTERM
* breaking changes get a new path prefix (`/v2/...`) or a new major, not a surprise

## Observability

Setting it up follows convention over configuration: the standard env vars, with nothing to configure per repo.


* OpenTelemetry SDK, configured with the standard `OTEL_*` env vars, and exported over OTLP
* `otelhttp` wraps the server and every outbound client. W3C `traceparent` propagation
* every log line inside a request has `trace_id` and `span_id`. a small slog handler adds them from the ctx
* the sample ratio is configurable. parent-based, so we follow upstream decisions
* metrics go through otel as well, not a separate Prometheus client

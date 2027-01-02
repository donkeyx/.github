# Dev patterns

The stuff that isn't language specific.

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

* [huma v2](https://huma.rocks/) on stdlib `net/http`. the OpenAPI 3.1 spec comes from the code, so it can't drift
* serve the spec at `/openapi.json`, plus a docs UI
* errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`, which is huma's default. existing APIs with an older error shape can keep it, just write down why
* JSON field names are camelCase. keep whatever an existing API already uses
* times are RFC 3339 in UTC. money is integer cents. ids are strings
* health: `/livez` for liveness and `/readyz` for readiness. readiness checks dependencies, liveness doesn't
* set `ReadHeaderTimeout` and the other `http.Server` timeouts, and shut down cleanly on SIGTERM
* breaking changes get a new path prefix (`/v2/...`) or a new major, not a surprise

## Observability

* OpenTelemetry SDK, configured with the standard `OTEL_*` env vars, and exported over OTLP
* `otelhttp` wraps the server and every outbound client. W3C `traceparent` propagation
* every log line inside a request has `trace_id` and `span_id`. a small slog handler adds them from the ctx
* the sample ratio is configurable. parent-based, so we follow upstream decisions
* metrics go through otel as well, not a separate Prometheus client

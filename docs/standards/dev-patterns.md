# Dev patterns

The stuff that isn't language specific. Everything in these docs comes back to three ideas, so they go first.

## Principles

Pragmatism over purity. Everything in these docs is a default, applied with judgement. If following one makes the code worse, don't follow it, and say why in the PR.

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

Every repo looks and runs the same, so there's nothing to relearn. Names do most of the work: know one and you can guess the rest (see [naming](naming.md)).

* the zero-config path works. `make run` or `docker run` starts something useful with sane defaults, and config only covers what really varies (urls, secrets, sizes)
* the same repo layout everywhere: `cmd/`, `internal/`, `deploy/helm/<repo>/`, `docs/`, `CHANGELOG.md`
* the same Makefile targets everywhere: `dev`, `test`, `lint`, `build`, `run` (see [platform](platform.md#make-targets)). extra ones are fine
* env vars are `<REPO>_<THING>` (`DEADDROP_STORE`, `IH_DATABASE_URL`), plus the standard `OTEL_*` and `PORT`
* HTTP services listen on `:8080` by default, with `/livez`, `/readyz`, `/metrics` (when exposed) and `/openapi.json` at the same paths
* the same workflow file names and job ids in every repo (see [CI/CD](cicd.md))

### What we don't do

No ceremony for its own sake. Every abstraction has to earn its place.

* no Java-style getters and setters. use exported fields, and add a method only when it protects an invariant
* no `GetFoo()`. in Go the getter is `Foo()`, and the setter is `SetFoo()` if you really need one
* no interface with one implementation "just in case". add the interface when the second implementation, or a real test seam, turns up
* no `Factory`, `Manager`, `Builder`, `Helper` or `Impl` types without a real need. a `New` func and a struct cover most things
* no patterns picked up front. refactor toward one when the need actually shows up

The rest of this doc, and the [Go](go.md), [databases](databases.md) and [CI/CD](cicd.md) docs, are these three applied to one area.

## How we structure code

This is the pattern to use. It's the three principles above turned into a layout.

### Services: ports and adapters, lite

* feature packages under `internal/`, one per domain thing: `internal/secret`, `internal/portfolio`, `internal/loan`
* each feature has up to three parts, as files or sub-packages, whichever reads better:
  * **transport**: huma handlers. decode the request, call the service, map the result and errors to HTTP. no business rules
  * **service**: plain domain logic. no `net/http`, no `database/sql`, no huma types. takes a ctx and domain types, returns domain types and errors
  * **store**: the Postgres repo. SQL lives here and nowhere else
* interfaces are declared by the side that consumes them. the service declares the store interface it needs (usually 2 or 3 methods), and the transport declares the service interface it needs
* wire everything with constructor injection in `cmd/<app>/main.go`, or an `internal/app` package once main gets long. no DI framework, no service locator
* no full clean-architecture or DDD ceremony: no `entities`/`usecases`/`interfaces` folder trees, no mapper layer between identical structs, no repo interface for every table "just in case"
* shared plumbing (config, observability, middleware) gets its own small package, e.g. `internal/config`, `internal/observe`

```
cmd/dead-drop/main.go        # config, wiring, run
internal/config/             # typed env config
internal/observe/            # otel + slog setup
internal/secret/
  handler.go                 # huma transport
  service.go                 # domain logic, declares the Store interface it needs
  postgres.go                # store
```

### Functional core, imperative shell

* keep the domain logic pure: values in, values out, no clock, no db, no network. pass `now` and other inputs in
* that core gets exhaustive table tests with no mocks
* the I/O sits at the edges (handlers, stores, clients) and stays thin, so a few integration tests cover it
* money, tax, loan and cashflow maths are the obvious candidates

### Config: 12-factor

* config comes from env vars with sane defaults, parsed once at startup into a typed `Config` struct, and validated there
* nothing else reads `os.Getenv`. pass the bits each package needs into its constructor

### CLIs and small tools

* tcp-wait, cluster-utils and friends: `cmd/<name>/` plus a couple of `internal/` packages (or a library package at the root, as tcp-wait does)
* don't impose the service layering on them. a tool that doesn't have a store doesn't need a store interface

### Start simple, extract on the second consumer

* write the concrete thing first. pull out an interface, a shared package or a generic helper when a second real consumer shows up, and make it solid by the third (the rule of three)
* a bit of copying beats the wrong abstraction. tests aren't a second consumer on their own, a fake needs a real reason to exist
* the same goes for shared workflows and config in this repo: something moves here once two repos need it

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
* write one for: a dependency that's hard to swap out (router, db, auth), a datastore choice, or a schema choice that risks the data disagreeing with itself (see [databases](databases.md#when-to-write-it-down)), breaking API or module changes, auth and security design, and changes to the release flow
* don't edit an accepted ADR. write a new one that supersedes it

## HTTP APIs

The API is the narrow boundary between services (loose coupling), and the same paths everywhere keep it convention over configuration.


* [huma v2](https://huma.rocks/) on stdlib `net/http`. the OpenAPI 3.1 spec comes from the code, so it can't drift
* serve the spec at `/openapi.json`, plus a docs UI
* errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`, which is huma's default. existing APIs with an older error shape can keep it, just write down why
* JSON field names are snake_case and match the column names ([naming](naming.md#http)). an existing API that uses camelCase keeps it until its next major
* times are RFC 3339 in UTC. money is integer cents. ids are strings
* health: `/livez` for liveness (plus `/healthz` as an alias) and `/readyz` for readiness. readiness checks dependencies, liveness doesn't (see [platform](platform.md#health-endpoints))
* set `ReadHeaderTimeout` and the other `http.Server` timeouts, and shut down cleanly on SIGTERM
* pagination is cursor-based, and deprecations use `Deprecation`/`Sunset` headers (see [platform](platform.md#data-formats))
* breaking changes get a new path prefix (`/v2/...`) or a new major, not a surprise

## Observability

Setting it up follows convention over configuration: the standard env vars, with nothing to configure per repo.


* OpenTelemetry SDK, configured with the standard `OTEL_*` env vars, and exported over OTLP
* `otelhttp` wraps the server and every outbound client. W3C `traceparent` propagation
* every log line inside a request has `trace_id` and `span_id`. a small slog handler adds them from the ctx
* the sample ratio is configurable. parent-based, so we follow upstream decisions
* metrics go through otel as well, not a separate Prometheus client

# Platform

The shared bits every service gets, so a new repo is boring in the good way. Pragmatism over purity applies here too.

## New repos

* start from [donkeyx/go-service-template](https://github.com/donkeyx/go-service-template). it already follows these docs, so you delete what you don't need rather than adding what you forgot

## Make targets

Every repo has these, and they do the same thing everywhere:

| target | does |
| --- | --- |
| `make dev` | brings up Postgres, runs `migrate` and starts the app locally, using `.env.example` |
| `make test` | `go test -race -count=1 ./...` |
| `make lint` | golangci-lint with the shared config |
| `make build` | builds the binary (and the image, if the repo has one) |
| `make run` | runs the binary against whatever is already running |

Extra targets are fine. These five always exist.

Keep the Makefile thin:

* make is the menu, not the build system. targets only call `go`, `docker`, `helm` or a script in `scripts/`. no real logic in the Makefile
* plain `make` runs `help` (`.DEFAULT_GOAL := help`). tools like codeql's autobuild run a bare `make`, and if that lands on `dev` it sits there running the app forever
* if a repo starts needing clever make tricks, move that into a script, or it's time to revisit the tool (`just` is the one worth a look)

## Data formats

* store UTC. RFC 3339 on the wire. Adelaide time only when it's displayed
* money is integer `_cents`
* new table ids are UUIDv7 in a `uuid` column named `<table>_id` (see [naming](naming.md#database))
* UUIDv7 ids are fine in URLs. capability links (share or secret links) use a separate 128-bit random token instead, never the primary key (see [databases](databases.md#ids-in-urls))
* errors are RFC 9457 problem details
* pagination is cursor-based with `limit`: `?limit=50&cursor=…`, and the response gives back `next_cursor` (empty on the last page). no offset paging
* deprecation: a deprecated endpoint or field sends `Deprecation` and `Sunset` headers ([RFC 9745](https://www.rfc-editor.org/rfc/rfc9745), [RFC 8594](https://www.rfc-editor.org/rfc/rfc8594)), gets marked deprecated in the OpenAPI spec, and is removed in the next major

## Secrets

* never in a repo. not in `.env.example`, values files or tests. push protection stays on
* how they get into k8s will be one pattern for everything: **TBD with protector bot**. until then keep doing what each repo does now

## Containers

* multi-stage build. a Go builder, then distroless (`static` for CGO-free builds) as a non-root numeric user
* `FROM` pinned by digest (Renovate bumps it)
* OCI labels (`org.opencontainers.image.source`, `.version`, `.revision`, `.title`). the docker workflow's metadata step sets them

## Health endpoints

* `/livez`: the process is alive and can answer HTTP. never checks the db or anything downstream. if the db blips, i don't want k8s restarting every pod at once
* `/readyz`: the service can take traffic. the db answers, the schema is current and the service isn't shutting down. on SIGTERM it returns 503 while the service drains. failing this only takes the pod out of the Service
* `/healthz`: alias of `/livez`, kept so existing callers don't break
* no separate `/startupz` by default. main connects to its hard dependencies before opening the HTTP port, so an open port means the service started healthy. add `/startupz` only if the app must serve HTTP before init finishes, like loading a cache in the background, and point the startup probe at it

### Starting up:

* validate all env config up front, before connecting to anything. if anything's missing or invalid, exit with one error listing every bad var (e.g. `config invalid: DEADDROP_DATABASE_URL missing, DEADDROP_PORT not a number`). don't fail on the first one or leave it to panic later
* log each startup phase with structured slog before doing it: `loading config`, `connecting db` (with `attempt` and `max_attempts`), `migrations/schema check`, `listening on :8080`. the last line from a crashing pod should say where it stopped
* config errors and startup logs name the env var only. never print secret values, and don't echo invalid values back either
* hard deps: the service can't do its job without them (the db, a queue it consumes from, etc). connect before listening, retry with backoff up to `<PREFIX>_STARTUP_TIMEOUT` (default `60s`). if a hard dep is still down, log a clear error (e.g. `db unreachable after 60s`) and exit non-zero
* soft deps: the service can still do its job without them (e.g. a queue it only publishes to occasionally, or the tracing collector). if one is down, log it and retry without blocking startup or failing `/readyz`
* after startup the hard dep checks live in `/readyz`
* keep `STARTUP_TIMEOUT` below the startup probe's budget so the app gets to exit with its own error. if you raise one, check the other
* Deployments roll out with `maxUnavailable: 0` and `maxSurge: 1`. a bad deploy stalls and the old pods keep serving

### Probes:

* `startupProbe`: `/livez`, with a generous budget, e.g. `periodSeconds: 2` and `failureThreshold: 45` (90s, leaves room for a 60s startup timeout). liveness and readiness wait until this one passes, so a slow start doesn't mean loosening liveness
* `livenessProbe`: `/livez`, kept strict, e.g. `periodSeconds: 10` and `failureThreshold: 3`
* `readinessProbe`: `/readyz`

## Helm

* charts start from a `helm create <repo>` scaffold. keep `_helpers.tpl`, the standard `app.kubernetes.io/*` labels and the usual values shape (`image`, `service`, `resources`, `podSecurityContext`, `securityContext`, ...)
* keep the scaffold's ingress, hpa and serviceAccount templates, switched off by default in values (`ingress.enabled: false`, `autoscaling.enabled: false`, `serviceAccount.create: false`) and turned on through values when a service needs them
* add an optional Gateway API `HTTPRoute` template, off by default (`httpRoute.enabled: false`, with `parentRefs` and `hostnames` in values). it's ready for the Istio setup, since Istio supports Gateway API
* services with a db ship a `migrate` hook Job (`pre-install,pre-upgrade`, same image). see [databases](databases.md#running-them)
* required on every workload: startup, liveness and readiness probes (see [health endpoints](#health-endpoints)), resource requests and limits, and a securityContext (`runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`, drop all capabilities)
* chart, release and namespace are the repo name (see [naming](naming.md#repos-images-and-kubernetes))
* anything serving traffic runs at least 2 replicas with a PDB (`maxUnavailable: 1`). a PDB on a single replica blocks node drains and upgrades, so a service that has to stay on 1 replica goes without one until it can scale
* set `GOMEMLIMIT` to about 90% of the container memory limit, so Go runs GC before the kernel OOM kills the pod. easiest is to work it out in the chart from `resources.limits.memory`
* leave the HPA off until real load shows up. at idle, cpu sits well under the request and an HPA would just flap on noise

### Labels and selectors:

* every pod template gets `app.kubernetes.io/component`: `server` for the Deployment, and its own value for each Job or CronJob (`migrate`, `expire`, ...)
* new charts: the Deployment selector, Service and PDB all select on `app.kubernetes.io/name`, `app.kubernetes.io/instance` and `app.kubernetes.io/component: server`. keeps job pods out of live traffic and out of the PDB, which we got wrong twice
* existing charts: a Deployment's selector can't change, so leave it alone. add `app.kubernetes.io/component: server` to the Deployment's pod labels and release. once every server pod has it, add it to the Service and PDB selectors in a later release. doing both at once drops endpoints mid-rollout
* until then, keep Job and CronJob pods out of those selectors by dropping `app.kubernetes.io/instance` from their pod labels
* hook Jobs and CronJobs set `automountServiceAccountToken: false`, unless they actually call the k8s api
* quick check: run `helm template charts/<repo>` and make sure the Service and PDB selectors only match the server pods

## Observability names

* every log line has `time`, `level`, `msg`, `service`, `version`, plus `trace_id` and `span_id` inside a request
* levels are `debug`, `info`, `warn` and `error`, with the same meaning as in [Go](go.md#logging)
* metrics follow the Prometheus naming: snake_case, prefixed with the app, unit as a suffix, and `_total` on counters, e.g. `deaddrop_secrets_created_total`, `http_server_request_duration_seconds`

## Testing

* table tests for logic
* store tests hit a real Postgres (a CI service container, and the one `make dev` brings up locally). no mocked db
* tests live next to the code they test (`loan.go`, `loan_test.go`)

## Environments

| environment | what runs there | how it gets there |
| --- | --- | --- |
| `dev` | your machine | `make dev` |
| `staging` | the rc | `vX.Y.Z-rc.N` tag |
| `prod` | the promoted release | Promote workflow |

The same three names everywhere: GitHub Environments, Helm values files (`values-staging.yaml`, `values-prod.yaml`), namespaces if they're split, and dashboards. The existing `production` and `deployment` GitHub Environments keep working, so rename them when the deploy workflow gets reworked.

## Dependencies

* stdlib first
* a new dependency needs a one-line reason in the PR: what it does that we'd otherwise write and maintain ourselves

## Feature flags

Not needed yet. Expand and contract plus rc/promote already give us zero-downtime schema changes and deploys.

When we do need to separate deploy from release (gradual rollouts, kill switches, dark launches):

* start with typed booleans in the config struct (`IH_NEW_DASHBOARD=true`)
* if that outgrows itself, use [OpenFeature](https://openfeature.dev/) with a self-hosted [flagd](https://flagd.dev/). it's CNCF, k8s-native, and no SaaS

## Not now

* monorepo tooling
* a docs site

Revisit these when there's a real need, not before.

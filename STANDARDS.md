# Standards

This is the short list I actually follow across the donkeyx repos.

The longer versions live in `docs/standards`:

* [Naming](docs/standards/naming.md): one naming chain from table to type to API to image to namespace, so knowing one name gets you the rest
* [Platform](docs/standards/platform.md): repo template, make targets, data formats, secrets, containers, [health endpoints](docs/standards/platform.md#health-endpoints), Helm, observability names, testing, environments, dependencies
* [Go](docs/standards/go.md): modules, packages, layout, errors, context, slog, config, tests, lint
* [Dev patterns](docs/standards/dev-patterns.md): PRs, commits, ADRs, HTTP APIs, observability
* [Databases](docs/standards/databases.md): normalising with sense (what we don't do, what's fine), types, ids, constraints, migrations
* [CI/CD](docs/standards/cicd.md): workflow names, checks, the rc/promote flow, deploys

## Git and PRs

* default branch is `master`
* `CODEOWNERS` is `* @donkeyx`
* branch protection: required CI checks, and code owner review
* commit and PR titles stay lowercase and informal. a conventional prefix is fine (`fix:`, `chore:`)
* no secrets in git. tokens live in GitHub Environments or `~/.secure`

## GitHub Actions

* every `uses:` is a full commit SHA with a version comment, e.g. `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`
* reusable workflows from this repo get pinned the same way
* top-level `permissions: {}` or read-only. each job asks for what it needs
* default `GITHUB_TOKEN` is read-only at the repo settings too
* checkout uses `persist-credentials: false` unless a later step has to push
* secret scanning and push protection stay on

## Images

* runtime user is non-root. numeric UID is better so Kubernetes `runAsNonRoot` can see it
* `FROM` lines pin a digest, not just a tag
* publish `linux/amd64` and `linux/arm64` unless the cluster is amd64-only
* public images go to Docker Hub and GHCR. private images can stay on GHCR
* weekly Trivy scan of the published image. CRITICAL/HIGH, ignore unfixed, SARIF to code scanning when the repo has it
* PR builds stay local: amd64, load, smoke, no registry login. Trivy scans that local image, not a tag that was never pushed

## Go

* `gofmt`, `go vet`, `go test -race`
* `govulncheck` and golangci-lint on every Go repo. the shared lint config is [`configs/golangci.yml`](configs/golangci.yml)
* module path is `github.com/donkeyx/<repo>`, with `/vN` from v2 on
* apps keep their packages under `internal/`, binaries in `cmd/<name>/`
* `log/slog`, errors wrapped with `%w`, ctx first on anything doing I/O
* CodeQL on the Go repos, including a weekly schedule

## Dev patterns

* pragmatism over purity. these are defaults, applied with judgement
* loose coupling, high cohesion, convention over configuration. the rest hangs off these ([principles](docs/standards/dev-patterns.md#principles))
* no ceremony: no getters/setters or `GetFoo`, no single-implementation interfaces, no factory/manager/builder layers. abstractions earn their place
* services are ports and adapters lite: feature packages under `internal/` with transport, service and store, consumer-side interfaces and constructor wiring in main. CLIs just get `cmd/` plus a couple of internal packages
* functional core, imperative shell. 12-factor env config. extract on the second consumer, not before
* small PRs, squash merged, conventional prefix on the title
* ADRs in `docs/adr/` for the big calls ([template](docs/adr/0000-template.md))
* HTTP APIs on huma v2 and `net/http`: OpenAPI 3.1 from code, RFC 9457 errors
* OpenTelemetry everywhere, with `trace_id` in the logs

## Databases

* normalise to stop duplicated facts drifting, roughly 3NF/BCNF where it pays off, not to the extremes. if two copies can disagree and it would matter, fix it. otherwise keep it simple ([databases](docs/standards/databases.md))
* data we store for others or ingest from outside stays as received (jsonb plus source, version, received_at). we only normalise the bits we own or query on
* no unbounded reads: keyset pagination on every list, page args in store signatures, no `SELECT *`, no N+1, a `statement_timeout` per service
* forward-only migrations, `timestamptz`, real FKs, uuid ids

## Releases

* tag releases use the shared `release.yml` and the repo's own `.goreleaser.yaml`
* PR config checks use `goreleaser-check.yml` with `contents: read`
* attach `SHA256SUMS` on the GitHub Release
* attest the release binaries unless the repo is private on the free plan
* image publish stays on `docker.yml`. don't also push images from GoReleaser
* changelog notes come from a `## [version]` heading when that section exists. `## [vversion]` is fine too
* ship through an rc first. tag `vX.Y.Z-rc.N`, get a GitHub pre-release and rc/sha image tags, then run the Promote workflow
* promote is a manual `workflow_dispatch` with `rc-tag`. it runs in the `production` environment, does not rebuild, and retags the rc digest to `vX.Y.Z`, `X.Y.Z`, `X.Y`, `X`, and `latest`
* pushes to `master` only publish the `master` and `sha-<short>` image tags. `latest` only moves on promote, or on a plain `vX.Y.Z` escape-hatch tag
* promote copies the rc binaries, `SHA256SUMS`, and attestations onto the final GitHub Release and re-checks the checksums
* a `vX.Y.Z` tag whose matching rc already points at the same commit does not rebuild. `release.yml` and `docker.yml` skip that tag
* a plain `vX.Y.Z` tag with no matching rc still builds as before. that's the escape hatch
* staging deploys hang off the rc run. production deploys hang off a successful promote, not off the final tag push
* promote has to work from the Actions UI and from `POST /repos/{owner}/{repo}/actions/workflows/promote.yml/dispatches` with a PAT

## Staging

* staging is production's shape, smaller: namespace `<app>-staging`, same Helm release name as prod, 1 replica, no PDB, its own database and db user on the same Postgres, and its own copies of the app secrets. never reuse prod secrets
* staging is locked down harder than live. it's behind Cloudflare Access, and only I can log in (one-time PIN to my email). CI smoke tests get through with an Access service token (`CF_ACCESS_CLIENT_ID` / `CF_ACCESS_CLIENT_SECRET` on the `staging` environment)
* staging sends `X-Robots-Tag: noindex, nofollow`
* the deploy SA is `<app>-github-deploy` in the staging namespace, with the same RBAC as prod. it's cluster bootstrap, applied with kubectl, not Helm
* GitHub Environments are staging and production, each with its own `KUBECONFIG` and `HELM_VALUES`, and the env URL set on the deploy job so it shows in Deployments

the promotion path:

```mermaid
flowchart LR
  pr[PR] --> ci[CI]
  ci --> master[merge to master]
  master --> rc[tag vX.Y.Z-rc.N]
  rc --> build[build<br/>image built once]
  build --> ds[deploy staging<br/>same digest]
  ds --> ss[smoke staging<br/>through the Access service token]
  ss --> gate{check staging<br/>digest passed staging smoke?}
  gate -- no --> stop[promote refused]
  gate -- yes --> promote[promote<br/>manual, retags the same digest]
  promote --> dp[deploy production<br/>same digest]
  dp --> sp[smoke production]
```

## Renovate

* extend `github>donkeyx/.github`
* keep action SHAs and image digests pinned, and let Renovate bump them
* group minor/patch. majors stay in their own PRs

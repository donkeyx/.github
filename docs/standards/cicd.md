# CI/CD

How the pipelines fit together. The short rules are in [STANDARDS.md](../../STANDARDS.md#github-actions). This is the longer version.

## Workflow files

Convention over configuration: the same file names and `name:` in every repo, so the Actions tab reads the same everywhere:

| file | name | what |
| --- | --- | --- |
| `ci.yml` | CI | PR and master checks |
| `docker.yml` | Docker | image build, scan, publish |
| `codeql.yml` | CodeQL | code scanning, plus a weekly run |
| `image-scan.yml` | Image scan | weekly Trivy scan of the published image |
| `release.yml` | Release | tag builds (rc and escape hatch) |
| `promote.yml` | Promote | rc to final, no rebuild |
| `deploy.yml` | Deploy | helm upgrade and smoke test, called by release and promote |

* callers are thin. the logic lives in the reusable workflows here, pinned by SHA
* keep caller job ids stable (`go`, `docker`, `codeql`, `goreleaser-check`), because they end up in the check names

## Checks on every PR

* gofmt/goimports, `go vet`, `go mod tidy` diff
* `go test -race -count=1 ./...`, with coverage in the job summary
* golangci-lint with the [shared config](../../configs/golangci.yml)
* govulncheck
* goreleaser check, plus a snapshot dry-run when the release config changes
* docker build (amd64, load, smoke) and a Trivy scan of that local image
* CodeQL
* actionlint when workflows change

## Required checks

* one required check per repo, `ci-ok`. it's a tiny job that `needs` every other CI job and fails if any of them failed or got cancelled. adding or renaming a job then never touches branch protection
* jobs skipped by path filters count as passed in `ci-ok`

## Speed

* `concurrency` on CI and Docker: group per workflow and ref, `cancel-in-progress: true`
* release, promote and deploy never cancel. group them per environment
* setup-go module and build cache on. only turn it off when a module has no `go.sum`
* docker layer cache through the GitHub Actions cache. cross-compile with `--platform=$BUILDPLATFORM` instead of running arm64 under QEMU
* path filters skip docs-only changes, but keep `ci-ok` reporting so the PR can still merge

## Release flow

one path, same in every repo:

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

1. open a PR. CI runs
2. merge to master. CI runs and Docker publishes `master` and `sha-<short>` only
3. tag `vX.Y.Z-rc.N`. the Release run builds the binaries and image once, and creates a GitHub pre-release with `SHA256SUMS` and attestations, plus rc and sha image tags
4. the same run deploys that digest to staging (`deploy staging`) and runs the smoke test there (`smoke staging`), through the Access service token. a passed smoke records a GitHub Deployment in `staging` with the digest
5. run **Promote** with `rc-tag`. it's manual. `check staging` refuses it unless that digest has a passed staging smoke. then `promote` retags the same digest as `vX.Y.Z`, `X.Y.Z`, `X.Y`, `X` and `latest`, copies the rc assets onto the final release and re-checks the checksums. no rebuild
6. `deploy production` rolls the same digest, then `smoke production` checks the live site

* job names in the run graph: `build`, `deploy staging`, `smoke staging`, `check staging`, `promote`, `deploy production`, `smoke production`
* each deploy and smoke writes a job summary with the version, digest and env URL
* the version only comes from the tag
* release notes come from the `## [X.Y.Z]` section of `CHANGELOG.md` ([keep a changelog](https://keepachangelog.com/) style), otherwise GitHub generated notes
* a plain `vX.Y.Z` tag with no rc is the escape hatch, and still builds
* published images get an SBOM and provenance attestation. binaries get attested unless the repo is private on the free plan

## Deploys

* zero downtime is the rule. schema changes follow expand and contract (see [databases](databases.md#expand-and-contract)), and rc/promote makes the extra releases cheap
* migrations run first, as the chart's pre-upgrade hook Job (see [databases](databases.md#running-them)). a failed migration fails the deploy and the old pods keep serving
* deploy jobs call the shared `deploy.yml`: `helm upgrade --install --wait`, then it checks the pods run the digest we meant to deploy. the smoke test runs after, against the real URL
* GitHub Environments `staging` and `production`, each with its own secrets (see [platform](platform.md#environments)). set the env URL on the deploy job so each deploy shows in Deployments
* required reviewers on environments only where the plan allows it. private repos on the free plan can't have them, so the manual Promote run is the gate there
* redeploying an existing version is a `workflow_dispatch` with the version, and doesn't rebuild

## Verify every deploy

Don't wait around to see if a deploy worked. Force the path and check it straight away.

* every promote/deploy runs a smoke test against production. retry briefly while things settle, then fail the run loudly with an error if it's still broken
* if a deploy adds or changes a CronJob, trigger it once by hand instead of waiting for the schedule, then check the Job and its logs:
  `kubectl create job --from=cronjob/<name> <name>-verify-<sha>`
* flip new or changed feature flags and check the behaviour straight away
* migrations: run the checks in [databases](databases.md#expand-and-contract) (compare every row, fire the trigger on purpose, check nothing uses a column before dropping it)

Only wait when the behaviour depends on inputs you can't force, like the real data a monthly job gets, rare code paths or traffic patterns. Say why in the PR.

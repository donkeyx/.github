# Standards

This is the short list I actually follow across the donkeyx repos.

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
* `govulncheck` on the services that already run it
* CodeQL on the Go repos, including a weekly schedule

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

## Renovate

* extend `github>donkeyx/.github`
* keep action SHAs and image digests pinned, and let Renovate bump them
* group minor/patch. majors stay in their own PRs

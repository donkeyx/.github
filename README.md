# .github

Shared workflows, Renovate preset, and standards for my repos.

Later each repo can drop its copy-pasted YAML and call these instead. Pin the caller to a commit SHA.

## Call a workflow

In the other repo, something like:

```yaml
name: CI

on:
  push:
    branches: [master]
  pull_request:
    branches: [master]

permissions: {}

jobs:
  go:
    permissions:
      contents: read
    uses: donkeyx/.github/.github/workflows/go-ci.yml@ff000a606309d57013c5ac416d1defee443d0103
    with:
      cache: true
      govulncheck: true
```

That SHA is the commit that added these workflows. After this lands, pin whatever commit you actually want. Don't point at `master`.

Docker on a PR (build, load, scan the local image, no push). Leave `scan` at the default true. Don't skip it on PRs:

```yaml
  docker:
    permissions:
      contents: read
      packages: write
      security-events: write
    uses: donkeyx/.github/.github/workflows/docker.yml@ff000a606309d57013c5ac416d1defee443d0103
    with:
      publish: false
      dockerhub-short-description: "short docker hub blurb"
    secrets:
      DOCKERHUB_TOKEN: ${{ secrets.DOCKERHUB_TOKEN }}
```

Publish on `master` / tags: same caller with `publish: true`. Hub login uses the `ci` environment, `vars.DOCKERHUB_USERNAME`, and `secrets.DOCKERHUB_TOKEN`.

Weekly Trivy of a published tag:

```yaml
  scan:
    permissions:
      contents: read
      packages: read
      security-events: write
    uses: donkeyx/.github/.github/workflows/image-scan.yml@ff000a606309d57013c5ac416d1defee443d0103
    with:
      image-ref: docker.io/donkeyx/cluster-utils:latest
```

CodeQL:

```yaml
  codeql:
    permissions:
      actions: read
      contents: read
      security-events: write
    uses: donkeyx/.github/.github/workflows/codeql.yml@ff000a606309d57013c5ac416d1defee443d0103
```

Required checks use the caller job name plus the reusable job name, e.g. `go / go`, `docker / build`, `docker / scan`, `codeql / analyze`.

## Workflows

* `.github/workflows/go-ci.yml` — gofmt, vet, `go test -race`, optional govulncheck and golangci-lint. Jobs: `go`, `golangci-lint`
* `.github/workflows/docker.yml` — build, optional multi-arch publish to GHCR and Docker Hub, Trivy. Unpublished builds upload a docker tar so `scan` can load it on the next runner. Published images are pulled from the registry. Also `scan-only`. Jobs: `build`, `scan`
* `.github/workflows/image-scan.yml` — scheduled / manual Trivy of a published image. Job: `scan`
* `.github/workflows/codeql.yml` — CodeQL. Job: `analyze`
* `.github/workflows/release.yml` — GitHub Release from changelog or generated notes. Job: `release`

Go CI inputs: `go-version-file`, `working-directory`, `cache`, `gofmt`, `vet`, `test-args`, `build-command`, `govulncheck`, `govulncheck-version`, `golangci-lint`, `golangci-lint-version`.

Docker inputs: `context`, `dockerfile`, `ghcr-image`, `dockerhub-image`, `push-ghcr`, `push-dockerhub`, `publish`, `platforms`, `load`, `no-cache`, `provenance`, `sbom`, `build-args`, `tags`, `environment`, `smoke-run`, `require-nonroot`, `require-digest-pin`, `update-dockerhub-readme`, `dockerhub-short-description`, `scan`, `scan-only`, `image-ref`, `login-ghcr-for-scan`, `upload-sarif`, `fail-on-critical`. Secret: `DOCKERHUB_TOKEN`.

Image scan inputs: `image-ref`, `login-ghcr`, `upload-sarif`, `fail-on-critical`, `severity`, `ignore-unfixed`, `category`.

CodeQL inputs: `languages`, `go-version-file`, `setup-go`, `cache`, `build-command`, `working-directory`.

Release inputs: `changelog`, `files`, `build-command`, `go-version-file`, `setup-go`, `cache`, `working-directory`, `environment`, `draft`.

## Renovate

```json
{
  "extends": ["github>donkeyx/.github"]
}
```

Keep repo-specific bits after that (custom managers, ignore this project's own image, helm, npm).

## What stays in the caller

Repo-only jobs stay local: dead-drop WASM/browser/helm/deploy, tcp-wait GoReleaser, cluster-utils smoke script, investment-helper production deploy. Call the shared bits, keep the rest.

See [STANDARDS.md](STANDARDS.md).

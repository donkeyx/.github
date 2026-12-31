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
    uses: donkeyx/.github/.github/workflows/docker.yml@ba9e53ed9f6bc71fe364842c4f09aa6c33ba7a03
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

GoReleaser check on a PR. Keep this read-only:

```yaml
  goreleaser-check:
    permissions:
      contents: read
    uses: donkeyx/.github/.github/workflows/goreleaser-check.yml@fa9e73bb7829852851b272ba87e3e0445d010841
    with:
      cache: false
```

## rc then promote

Don't ship a final `vX.Y.Z` on the first tag. Cut `vX.Y.Z-rc.N`, test that, then promote.

1. Tag `v2.3.0-rc.1`. `release.yml` publishes a GitHub **pre-release** with binaries, `SHA256SUMS`, and attestations. `docker.yml` pushes the rc tag and sha tags only. `latest`, `2.3`, `2`, and `2.3.0` stay where they are.
2. Optional: hang a staging deploy and smoke test off that rc run. Use the rc image tag or the `digest` output from `docker.yml`.
3. Run the caller's Promote workflow with `rc-tag=v2.3.0-rc.1`. That job shows up under the `production` environment and can wait for approval. It does not rebuild.
4. Promote retags the rc digest to `v2.3.0`, `2.3.0`, `2.3`, `2`, and `latest` on GHCR and Docker Hub, creates the `v2.3.0` git tag at the rc commit, and publishes a normal GitHub Release with the same rc assets after re-checking `SHA256SUMS`.
5. Hang production deploy off a successful promote. Don't hang it off the final tag push. A tag created with `GITHUB_TOKEN` does not start workflows, and even if a PAT push does, `release.yml` and `docker.yml` skip the rebuild.

Plain `vX.Y.Z` tags pushed by hand still work as an escape hatch, as long as no `vX.Y.Z-rc.N` tag already points at that same commit. If an rc exists, promote it. Don't also push the final tag and expect a fresh build.

Skip rule, used by both `release.yml` and `docker.yml`: if the tag is plain `vX.Y.Z` and any `vX.Y.Z-rc.*` tag points at the same commit, skip. rc tags never skip.

Tag release caller. Keep `tags: ["v*"]` so rc tags fire too. The repo needs its own `.goreleaser.yaml`. Image publish stays on `docker.yml`. `GITHUB_TOKEN` is enough; there is no extra secret.

```yaml
name: Release

on:
  push:
    tags: ["v*"]

permissions: {}

jobs:
  release:
    permissions:
      contents: write
      id-token: write
      attestations: write
    uses: donkeyx/.github/.github/workflows/release.yml@ba9e53ed9f6bc71fe364842c4f09aa6c33ba7a03
    with:
      cache: false
      name-template: "{repo} {version}"
```

Promote caller. Put this in its own workflow so the dispatch is obvious:

```yaml
name: Promote

on:
  workflow_dispatch:
    inputs:
      rc-tag:
        description: RC tag to promote, e.g. v2.3.0-rc.1
        required: true
        type: string

permissions: {}

jobs:
  promote:
    permissions:
      contents: write
      packages: write
      attestations: read
    uses: donkeyx/.github/.github/workflows/promote.yml@ba9e53ed9f6bc71fe364842c4f09aa6c33ba7a03
    with:
      rc-tag: ${{ inputs.rc-tag }}
      changelog: CHANGELOG.md
      name-template: "{repo} {version}"
    secrets:
      DOCKERHUB_TOKEN: ${{ secrets.DOCKERHUB_TOKEN }}
```

`DOCKERHUB_USERNAME` has to be visible on the promote environment, or as a repo variable. The docker publish job still reads it from `ci`. Copy it onto `production` if that's where promote runs.

Private free-plan repos can't do artifact attestations. Set `attest: false` on both `release.yml` and `promote.yml`. Those callers still grant the attest permissions because GitHub validates skipped nested jobs up front.

Docker-only repos set `github-release: false` and `copy-assets: false` on promote if there is no rc GitHub Release. They still retag the image and create the git tag.

GitHub won't let `GITHUB_TOKEN` create the final tag if the rc commit's workflow files differ from master, which happens any time you bump a pin between the rc and the promote. You get a 403. Either pass an optional `RELEASE_TAG_TOKEN` secret (fine-grained, contents + workflows write on the repo) or just create `vX.Y.Z` at the rc commit yourself and rerun. Promote is fine with a tag that's already there as long as it's on the rc commit, and the image retag skips tags already on the rc digest, so reruns are safe.

If a caller passes its own `tags:` list to `docker.yml`, rc publishes ignore that list and use the rc-only set. That stops a custom `latest` rule from moving `latest` on an rc tag.

Pushes to `master` (and `release/*`, and the weekly rebuilds) only publish the branch name and `sha-<short>` image tags. They don't move `latest` anymore, even if a caller passes its own `tags:` list with a `latest` rule. `latest` only moves when you promote, or when a plain `vX.Y.Z` tag builds through the escape hatch and its tag list includes `latest`.

### Staging then production

Repo deploys stay in the caller. Chain them like this.

On the rc tag workflow, after the shared jobs:

```yaml
  staging:
    needs: [docker, release]
    if: startsWith(github.ref, 'refs/tags/') && contains(github.ref_name, '-rc.')
    runs-on: ubuntu-latest
    environment: staging
    permissions:
      contents: read
      packages: read
    steps:
      - name: Deploy rc and smoke
        env:
          IMAGE_DIGEST: ${{ needs.docker.outputs.digest }}
        run: |
          echo "deploy ${IMAGE_DIGEST} to staging and smoke it"
```

On the Promote workflow, after promote succeeds:

```yaml
  production:
    needs: promote
    runs-on: ubuntu-latest
    environment: production
    permissions:
      contents: read
      packages: read
    steps:
      - name: Deploy promoted digest
        env:
          TAG: ${{ needs.promote.outputs.tag }}
          DIGEST: ${{ needs.promote.outputs.digest }}
        run: |
          echo "deploy ${TAG} ${DIGEST} to production"
```

`promote` outputs: `tag`, `version`, `rc-tag`, `sha`, `digest`, `ghcr-ref`, `dockerhub-ref`.

### Trigger promote from the API

The UI dispatch and a PAT dispatch hit the same caller workflow. Inputs are strings.

```http
POST /repos/OWNER/REPO/actions/workflows/promote.yml/dispatches
Accept: application/vnd.github+json
Authorization: Bearer <PAT>
X-GitHub-Api-Version: 2022-11-28

{
  "ref": "master",
  "inputs": {
    "rc-tag": "v2.3.0-rc.1"
  }
}
```

```bash
gh api --method POST "repos/OWNER/REPO/actions/workflows/promote.yml/dispatches" \
  -f ref=master \
  -f "inputs[rc-tag]=v2.3.0-rc.1"
```

The workflow file name has to match the caller. Fine-grained PAT: Actions read and write on that repo. Classic PAT: `repo` (or `public_repo`) plus workflow. If `production` has required reviewers, the run waits after the dispatch. The API call still returns 204.

Required checks use the caller job name plus the reusable job name, e.g. `go / go`, `docker / build`, `docker / scan`, `codeql / analyze`, `goreleaser-check / check`, `release / release`, `promote / promote`.

## Workflows

* `.github/workflows/go-ci.yml` — gofmt, vet, `go test -race`, optional govulncheck and golangci-lint. Jobs: `go`, `golangci-lint`
* `.github/workflows/docker.yml` — build, optional multi-arch publish to GHCR and Docker Hub, Trivy. Unpublished builds upload a docker tar so `scan` can load it on the next runner. Published images are pulled from the registry. rc tags publish rc + sha only. Also `scan-only`. Jobs: `build`, `scan`
* `.github/workflows/image-scan.yml` — scheduled / manual Trivy of a published image. Job: `scan`
* `.github/workflows/codeql.yml` — CodeQL. Job: `analyze`
* `.github/workflows/goreleaser-check.yml` — `goreleaser check` for PRs. Job: `check`
* `.github/workflows/release.yml` — GoReleaser GitHub Release, `SHA256SUMS`, optional build provenance attestations. rc tags are pre-releases. Jobs: `release`, `attest`
* `.github/workflows/promote.yml` — promote an rc to the final tag, images, and GitHub Release. No rebuild. Job: `promote`

Go CI inputs: `go-version-file`, `working-directory`, `cache`, `gofmt`, `vet`, `test-args`, `build-command`, `govulncheck`, `govulncheck-version`, `golangci-lint`, `golangci-lint-version`.

Docker inputs: `context`, `dockerfile`, `ghcr-image`, `dockerhub-image`, `push-ghcr`, `push-dockerhub`, `publish`, `platforms`, `load`, `no-cache`, `provenance`, `sbom`, `build-args`, `tags`, `environment`, `smoke-run`, `require-nonroot`, `require-digest-pin`, `update-dockerhub-readme`, `dockerhub-short-description`, `scan`, `scan-only`, `image-ref`, `login-ghcr-for-scan`, `upload-sarif`, `fail-on-critical`. Secret: `DOCKERHUB_TOKEN`. Outputs: `tags`, `scan-ref`, `digest`, `prerelease`, `skipped`.

Image scan inputs: `image-ref`, `login-ghcr`, `upload-sarif`, `fail-on-critical`, `severity`, `ignore-unfixed`, `category`.

CodeQL inputs: `languages`, `go-version-file`, `setup-go`, `cache`, `build-command`, `working-directory`.

GoReleaser check inputs: `config`, `goreleaser-version`, `go-version-file`, `cache`, `working-directory`.

Release inputs: `config`, `dist`, `changelog`, `name-template`, `attest`, `goreleaser-version`, `go-version-file`, `cache`, `working-directory`, `environment`, `draft`. Outputs: `skipped`, `prerelease`, `tag`. No extra secrets.

Promote inputs: `rc-tag`, `environment`, `changelog`, `name-template`, `github-release`, `copy-assets`, `attest`, `images`, `ghcr-image`, `dockerhub-image`, `push-ghcr`, `push-dockerhub`. Secret: `DOCKERHUB_TOKEN`. Outputs: `tag`, `version`, `rc-tag`, `sha`, `digest`, `ghcr-ref`, `dockerhub-ref`.

## Renovate

```json
{
  "extends": ["github>donkeyx/.github"]
}
```

Keep repo-specific bits after that (custom managers, ignore this project's own image, helm, npm).

## What stays in the caller

Repo-only jobs stay local: dead-drop WASM/browser/helm/deploy, cluster-utils smoke script, investment-helper production deploy. CLI binaries and GitHub Releases go through `release.yml`. Image publish stays on `docker.yml`. Promote stays on `promote.yml`. Staging and production deploys stay in the caller and chain off the rc run or a successful promote.

See [STANDARDS.md](STANDARDS.md).

# Contributing

PRs welcome. I'm not precious about the code.

* fork, branch from `master`, open a PR
* keep CI green: gofmt, tests, and whatever else that repo already runs
* pin GitHub Actions to a full commit SHA with a version comment
* pin Docker base images to a digest
* don't commit secrets, kubeconfigs, or `.env` files with credentials
* say what changed and why in the PR. lowercase commit titles are fine

If you're changing a public API, update the README in the same PR.

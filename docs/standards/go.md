# Go

How I write Go in the donkeyx repos. It's the short version of [Effective Go](https://go.dev/doc/effective_go), [Go Code Review Comments](https://go.dev/wiki/CodeReviewComments) and the [Google Go style guide](https://google.github.io/styleguide/go/). If something isn't covered here, go with those.

## Modules and versions

* module path is `github.com/donkeyx/<repo>`
* from v2 on the path ends in `/vN`, e.g. `github.com/donkeyx/tcp-wait/v2`. if you tag v2+ without it, `go get` and `go install` refuse the tag. changing the path is a breaking change, so do it with the major bump
* libraries: the `go` line is the oldest Go you actually support, with a `toolchain` line for what CI builds with
* apps: the `go` line is what we build with, no separate `toolchain` line needed
* `go mod tidy` leaves no diff. CI checks it
* stdlib first (`net/http`, `log/slog`, `testing`). a new dependency has to earn its place

## Packages and layout

Name lookups are in [naming](naming.md#go).


This is high cohesion and loose coupling from [dev patterns](dev-patterns.md#principles) applied to Go.


* package names are short, lowercase, one word. no underscores or mixedCaps. a hyphenated repo gets a squashed name (`tcp-wait` is `package tcpwait`)
* name packages for what they provide. no `util`, `common`, `helpers`, `misc`, `types`, `models`
* no stutter. `store.Config`, not `store.StoreConfig`. `config.Load`, not `config.LoadConfig`
* apps: see [how we structure code](dev-patterns.md#how-we-structure-code) for the feature layout
  * one `cmd/<binary>/main.go` per binary. keep main thin: load config, wire things up, run, exit
  * everything else goes under `internal/` so nothing gets exported by accident
* libraries: the public package sits at the module root. helpers it doesn't want to export go in `internal/`
* no `pkg/` folder, it doesn't add anything
* start with one package and split when something has a clear boundary, not by layer (`handlers`, `models`, `services`)
* define interfaces in the package that consumes them, keep them to a method or two, and return concrete types
* no package-level mutable state and no `init()` side effects. wire everything up in `main` and pass it in

## Errors

* return errors. `panic` is only for real programmer bugs, and gets a comment saying why
* wrap errors with what you were doing: `fmt.Errorf("open store: %w", err)`. lowercase, no trailing punctuation, no "failed to"
* check with `errors.Is` and `errors.As`, never with `==` on a wrapped error or by comparing strings
* sentinel errors are `var ErrNotFound = errors.New("not found")`. use a custom type when callers need the fields
* handle an error once: log it or return it, not both
* only `main` calls `os.Exit` or `log.Fatal`

## Context

* `ctx context.Context` is the first param on anything that does I/O or can block
* don't keep a ctx in a struct
* `context.Background()` is only for `main`, tests (`t.Context()`) and top-level goroutines. constructors that ping or migrate a db take a ctx too
* use the ctx-aware calls: `QueryContext`, `http.NewRequestWithContext`
* set timeouts at the edges: `http.Server` timeouts, client timeouts, per-request deadlines

## Store code

The Go side of [queries](databases.md#queries).

* list methods take a page argument in their signature, so an unbounded version can't be written by accident
* clamp the limit in one place. `0` means the default, and anything over the max gets the max
* batch loads take a slice of ids and run one `= ANY($1)` query

```go
type Page struct {
	Cursor string // opaque, from the last response. empty means the first page
	Limit  int    // clamped to 1..MaxPageSize, 0 means DefaultPageSize
}

type Result[T any] struct {
	Items      []T
	NextCursor string // empty on the last page
}

// internal/loan/postgres.go, so it reads loan.Store.List, no stutter
func (s *Store) List(ctx context.Context, accountID uuid.UUID, p Page) (Result[Loan], error)
func (s *Store) ByIDs(ctx context.Context, ids []uuid.UUID) (map[uuid.UUID]Loan, error)
```

## Logging

* `log/slog`. JSON handler in kubes, text handler locally. set it up in main, then pass a `*slog.Logger` in or use `slog.Default()`
* messages are short, lowercase and constant. the details go in attrs: `slog.InfoContext(ctx, "secret created", "secret_id", id, "size", n)`
* attr keys are `snake_case`
* log with the `...Context` variants so `trace_id` and `span_id` get added (see [dev patterns](dev-patterns.md#observability))
* never log secrets, tokens, passwords, cookies or raw bodies
* levels: `debug` is noise you turn on, `info` is lifecycle, `warn` is recoverable, `error` needs someone to look at it

## Config

* env vars with a repo prefix (`DEADDROP_`, `IH_`), parsed once into a typed struct in `internal/config`
* validate every var at startup and fail fast with one error naming all the bad ones, without their values (see [platform](platform.md#starting-up))
* CLIs use flags. no config file unless it really needs one
* secrets come from env or mounted files. never ship a default secret

## Testing

* stdlib `testing`. table tests with `t.Run` and a `name` per case
* testify is fine where a repo already uses it. don't pull it into new repos, `go-cmp` covers diffs
* CI runs `go test -race -count=1 ./...`
* `t.Parallel()` when the test doesn't touch globals or env
* use `t.Context()`, `t.TempDir()` and `t.Setenv()` instead of rolling your own
* tests that need a real Postgres skip unless their env var is set (like `IH_TEST_DATABASE_URL`) and run in a CI job with a Postgres service
* libraries get `Example...` tests, they show up on pkg.go.dev
* report coverage, don't gate on it

## Linting

* `gofmt`, `goimports` and `go vet` always
* golangci-lint v2 with the shared config in [`configs/golangci.yml`](../../configs/golangci.yml). copy it into the repo as `.golangci.yml`, and add repo excludes under it with a reason
* `govulncheck` on every Go repo, not just the services

# Contributing

Thanks for looking. This is an early project, so small, focused changes are the easiest to review.

## Set up

```sh
git clone https://github.com/vantis-x/ghost-intel.git
cd ghost-intel
bash scripts/setup.sh
```

You need macOS 13 or newer on Apple silicon and the Xcode command line tools (`xcode-select --install`). The optional headless browser for pictures is `npx playwright install --only-shell chromium`.

## Before you open a pull request

Run every check:

```sh
bash scripts/check.sh
```

It prints one PASS or FAIL line per step and stops at the first failure. It makes no network call, no model call and opens no window: the Python tests use fakes and temporary folders, and the Swift tests check logic only.

By default the Python test run leaves about half of the machine's cores free, so you can keep working while it runs. Set `GHOST_TEST_WORKERS` and `GHOST_TEST_WINDOW_SLOTS` to change that.

## Rules

- **Zero runtime dependencies.** The Python package uses the standard library only, and the window uses only AppKit and WebKit. A change that adds a dependency needs a very good reason in the pull request.
- **One change per pull request.** Small and focused beats large and broad.
- **A behavior change comes with a test.** Put Python tests in `tests/`. If you fix a bug, add the test that fails without your fix.
- **Tests never call a real model.** Replace `llm.call`, as the existing tests do.
- **Do not change what is stored on disk without saying so.** Memory files in `~/.vantis/ghost_state` belong to users. A change to a file format needs a migration or a clear note in the pull request and in [CHANGELOG.md](CHANGELOG.md).
- **Keep [docs/privacy.md](docs/privacy.md) true.** If your change adds a model call, a stored file, or anything that leaves the machine, update it in the same pull request.
- Add a line to [CHANGELOG.md](CHANGELOG.md) under the unreleased version.

## Where things are

[docs/architecture.md](docs/architecture.md) lists every module and how one fork flows through them. [docs/agent-protocol.md](docs/agent-protocol.md) is the contract between Ghost Intel and the agent that calls it.

## Reporting bugs and ideas

Use the issue templates. For security problems, follow [SECURITY.md](SECURITY.md) and do not open a public issue.

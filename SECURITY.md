# Security

Ghost Intel runs on your own Mac, with no account and no telemetry. The one network service is the feedback inbox, which receives only what the feedback card shows and only when you press Send. Ghost Intel uses your own GitHub login on this Mac (`gh`) to add a star only when you click Star on GitHub and sends nothing else. A click marked ↗ opens the repo page. Its attack surface is small, but not empty: it starts processes (`claude`, a headless browser with its sandbox on, `swiftc`, and `git` for the history seed, which is off unless you turn it on), reads and writes files under `~/.vantis` (its state folder is private to your user: folders 700, files 600), installs Claude Code hooks, and draws HTML that an agent wrote.

## Supported versions

This is version 0.1, early, tested by its author. Only the latest commit on `main` is supported.

## Reporting a vulnerability

Please report privately, not in a public issue. Use GitHub's private vulnerability reporting: open the **Security** tab of [vantis-x/ghost-intel](https://github.com/vantis-x/ghost-intel/security) and choose **Report a vulnerability**.

Include what you did, what you expected, what happened, and your macOS and Claude Code versions. A short reproduction is the most useful thing you can send.

This is a small project run by one person, so there is no response-time guarantee.

## In scope

- Reading or writing files outside the state folder and the temporary folders that [docs/privacy.md](docs/privacy.md) lists.
- Data leaving your machine other than through the model calls described in [docs/privacy.md](docs/privacy.md).
- Command injection or path traversal through option files, `--question`, `--project`, memory lines, notes folders or environment variables.
- A hook that blocks, alters or exposes more than [docs/architecture.md](docs/architecture.md#claude-code-hooks) says it does.
- Memory content that can steer the agent in ways the intent page's format is meant to prevent (for example, a stored line that escapes the page's markdown).

## Out of scope

- What an option's own HTML does when it is drawn: options are written by your agent and are treated like any web page you open. Links they contain are fetched when they are drawn, as [docs/privacy.md](docs/privacy.md) says.
- What `claude`, or the command you set in `GHOST_LLM_CMD`, does with the text it is sent.
- Anyone who already has write access to your home folder or your Claude Code settings.
- Platforms other than macOS on Apple silicon.

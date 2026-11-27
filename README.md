# Claude Tracker

A Mac menu bar app that shows your **Claude Code** usage: plan limits (session + weekly), tokens, cache hit rate,
estimated cost, per-day / per-model / per-project breakdowns and recent sessions.

It only reads files on your own Mac (`~/.claude`). **Nothing is sent anywhere**; the dashboard is served on `127.0.0.1`.

## Install (macOS, needs [uv](https://docs.astral.sh/uv/))

```bash
uv tool install git+https://github.com/<you>/claude-tracker
```

(From a local checkout: `uv tool install .`) Update: `uv tool upgrade claude-tracker`.

## Set up

```bash
claude-tracker                       # starts in the menu bar; click the icon, then "Open Dashboard…"
claude-tracker --install-statusline  # one time: enables the plan usage limits
claude-tracker --install-login       # optional: start automatically at login
```

Click the ✻ icon for a quick popover (plan limits, cost sparkline, per-model usage, range 1H–ALL). **Open Dashboard**
opens the full window: stacked cost chart ($ / tokens / requests), KPI cards with change vs the prior period,
breakdown by project, model or session, plan limits, and connected tools. Only one copy and one window ever run;
closing the window keeps the icon. Quit from the popover's power button (or ⌘Q in the window).

Other commands: `--browser` (dashboard in your browser), `--summary` (text summary), `--days N`,
`--uninstall-statusline`, `--uninstall-login`.

## Plan usage limits

Claude Code hands your plan limits (5-hour session and weekly) to its status line command. `--install-statusline`
adds a small `statusLine` entry to `~/.claude/settings.json` that saves them locally. It never overwrites a status
line you already have. Numbers update while Claude Code is active; after ~3 hours of silence they're greyed out as
possibly out of date. If it doesn't update from a particular Claude app, try the `claude` CLI.

## Cost is an estimate

The ≈$ figures use approximate API list prices, **not your bill** (subscriptions aren't billed per token).
Override prices in `~/.config/claude-tracker/prices.json` (USD per million tokens, `[input, output]`; keys are
matched against the model name):

```json
{"opus": [15, 75], "sonnet": [3, 15], "haiku": [1, 5]}
```

## Uninstall

```bash
claude-tracker --uninstall-statusline   # first! removes the hook from Claude Code settings
claude-tracker --uninstall-login
uv tool uninstall claude-tracker
```

(If you forget the first step, nothing breaks: the hook is written to fail silently.)
Optionally delete `~/.cache/claude-tracker`.

## Develop

```bash
uv run --with pytest python -m pytest
uv build          # wheel + sdist, ready for PyPI (uv publish)
```

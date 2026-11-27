# Claude Tracker

A small Mac app that shows your **Claude Code** token usage and stats in a window.
It reads the transcripts Claude Code already stores in `~/.claude/projects` — everything stays on your machine.

## Install (needs [uv](https://docs.astral.sh/uv/))

```bash
uv tool install git+https://github.com/saurabhfit/claude-tracker
# or from a local checkout:
uv tool install .
```

## Use

```bash
claude-tracker                     # start in the menu bar (one icon, one window, only ever one copy)
claude-tracker --install-statusline  # one-time: enable plan usage limits (see below)
claude-tracker --browser           # dashboard in your browser instead
claude-tracker --summary           # text summary in the terminal
```

Click the ✻ icon, then **Open Dashboard…**. Closing the window leaves the app in the menu bar; quit from the icon.

## Plan usage limits (session + weekly)

Claude Code passes your plan limits to its status line command. `--install-statusline` registers a tiny hook
(adds a `statusLine` entry to `~/.claude/settings.json`; refuses to overwrite an existing one) that saves
those numbers locally. They update whenever Claude Code is active. Remove with `--uninstall-statusline`.

Shows: tokens today / total, input / output / cache split, cache hit rate, estimated cost,
per-day chart, activity by hour, per-model and per-project breakdown, recent sessions.

Cost is an **estimate** at API list prices (see `PRICES` in `stats.py`); subscription plans aren't billed per token.

## Update:

uv tool upgrade claude-tracker

## Remove:

uv tool uninstall claude-tracker

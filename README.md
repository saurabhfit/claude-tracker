# Claude Tracker

A Mac menu bar app that shows your **Claude Code** usage: plan limits (session + weekly), tokens, cache hit rate,
estimated cost, per-day / per-model / per-project breakdowns and recent sessions.

<p>
  <img src="docs/dashboard.png" alt="Claude Tracker dashboard" width="68%">
  <img src="docs/popover.png" alt="Claude Tracker menu bar popover" width="28%">
</p>

<sub>Screenshots use sample data.</sub>

It only reads files on your own Mac (`~/.claude`). **Nothing is sent anywhere**; the dashboard is served on `127.0.0.1`.

## Install (macOS, needs [uv](https://docs.astral.sh/uv/))

```bash
uv tool install git+https://github.com/saurabhfit/claude-tracker
```

(From a local checkout: `uv tool install .`) Update: `uv tool upgrade claude-tracker`.

## Themes

Two looks, switchable from the popover's ⚙ or the dashboard toolbar (saved in `~/.config/claude-tracker/config.json`):
**Dark** (default) and **Glass Light** (a Liquid Glass-style look: frosted translucent panels, bright edge highlights,
system colours). Glass Light is a CSS imitation of the macOS look, not the system material itself.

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

## Plan usage limits (session + weekly)

Two sources, best one wins:

1. **Live account usage (opt-in, exact).** `claude-tracker --enable-live-usage` (or the toggle in the popover's ⚙ /
   dashboard's Connected tools). It shows the same numbers as your account page, covering **all** Claude usage on
   your plan (claude.ai, desktop, Claude Code, other devices), plus per-model weekly limits when Anthropic reports them.
   How: it reads the login token Claude Code keeps in your macOS keychain (macOS asks you to allow it), and asks
   Anthropic's own server for your usage. The token stays in memory, is sent only to `api.anthropic.com`, and is
   never written to disk, logged or displayed. The app never refreshes or changes your login itself: if it has
   expired, the app runs one tiny `claude -p` prompt (at most every 30 minutes, using a little of your usage) so
   Claude Code renews it, then retries. **The endpoint is
   undocumented and may change**; if it fails the app falls back to source 2 and says why. Turn off any time with
   `--disable-live-usage`. Quick test: `claude-tracker --live-check`.
2. **Claude Code status line hook.** `--install-statusline` saves the numbers Claude Code passes to its status
   line command. No credentials involved, but it only updates while Claude Code is running and only sees what Claude
   Code sees; numbers older than 10 minutes are greyed out as possibly out of date.

Token and cost stats (the rest of the dashboard) can only come from Claude Code's local logs; claude.ai chat usage
isn't recorded on your Mac.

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

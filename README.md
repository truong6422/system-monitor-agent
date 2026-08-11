# system-monitor-agent

System monitoring that explains itself in plain language, powered by Claude.

*[Tiếng Việt](README.vi.md)*

htop gives you a table of numbers. This gives you a sentence:

> ⚠️ **Chrome is using 9.2GB of RAM, 3× its usual amount**
> Only 1.1GB left — open one more app and things start crawling.
> → Close some Chrome tabs, starting with video and social media.

Alerts reach Microsoft Teams **before** the machine grinds to a halt, not after.

> **Note on language:** the app speaks **Vietnamese** — alerts, dashboard labels,
> and Claude's explanations. The code and docs are in English. See
> [Changing the output language](#changing-the-output-language) if you need English output.

---

## How it differs from htop

| | htop | system-monitor-agent |
|---|---|---|
| Vocabulary | `load avg`, `RSS`, `swap` | everyday language |
| Processes | 60 rows of `chrome --type=renderer` | one row: "Google Chrome · 22 processes" |
| Thresholds | fixed, same on every machine | learns what's normal for **this** machine |
| Timing | tells you how things **are** | warns you how things are **about to be** |
| Conclusion | you work it out | written for you, with what to do next |
| Team alerts | none | Microsoft Teams |

## Requirements

- Linux, Python 3.10+
- [`claude` CLI](https://docs.claude.com/en/docs/claude-code) installed and logged in
- Optional: `nvidia-smi` for the discrete GPU, `lm-sensors` for temperatures.
  Missing either just hides that section.

## Install

```bash
git clone git@github.com:truong6422/system-monitor-agent.git
cd system-monitor-agent

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env && chmod 600 .env
$EDITOR .env          # set TEAMS_WEBHOOK_URL, keep DRY_RUN=1 at first
```

`DRY_RUN=1` prints alerts instead of sending them. Leave it on for the first day.

## Commands

```bash
.venv/bin/python -m src.cli once            # measure once, print a table
.venv/bin/python -m src.cli analyze         # measure once + Claude explains
.venv/bin/python -m src.cli watch           # monitor continuously (use with systemd)
.venv/bin/python -m src.cli serve           # dashboard at http://127.0.0.1:8770
.venv/bin/python -m src.cli teams-test      # send a real message to Teams
.venv/bin/python -m src.cli teams-preview   # show the JSON without sending
.venv/bin/python -m src.cli alerts          # alert history
.venv/bin/python -m src.cli alerts --clear  # wipe history to test from scratch
.venv/bin/python -m src.cli stress          # generate real load to test alerting
```

## Run it in the background

```bash
mkdir -p ~/.config/systemd/user
cp deploy/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now system-monitor-agent-watch system-monitor-agent-web
journalctl --user -u system-monitor-agent-watch -f
```

## Architecture

```
every 2-15s     read /proc (psutil) → grade thresholds → write SQLite
                                          ↓
every 30 min    Claude rewrites it in plain language
or on level change      ↓
                    Teams + dashboard
```

Claude is **never on the critical path**. Reading metrics, grading thresholds,
deciding whether to alert, sending to Teams — all plain Python. Claude only adds
the explanation. Lose your connection or run out of quota and alerting still
works, just less polished (there's a Python-generated fallback).

| File | Role |
|---|---|
| `src/collectors/system_metrics.py` | Full system snapshot |
| `src/collectors/process_grouper.py` | Collapse processes into applications |
| `src/collectors/friendly_names.py` | `postgres` → "PostgreSQL · database" |
| `src/collectors/gpu_metrics.py` | Discrete NVIDIA GPU via `nvidia-smi` |
| `src/collectors/amd_gpu_metrics.py` | Integrated AMD GPU via sysfs |
| `src/baseline_store.py` | Learns this machine's normal |
| `src/trend_predictor.py` | Predicts "RAM exhausted in 8 minutes" |
| `src/threshold_checks.py` | Per-metric checks, phrased for humans |
| `src/threshold_engine.py` | Combines them into ok/strained/overloaded |
| `src/claude_analyzer.py` | Prompt + response parsing |
| `src/analysis_fallback.py` | Python-written explanation when Claude fails |
| `src/notifier.py` | Decides when interrupting people is justified |
| `src/message_template.py` | Builds messages from `config/teams-message.yaml` |
| `src/viewer_presence.py` | Detects an open dashboard to adjust sampling rate |
| `src/monitor_daemon.py` | Main loop |
| `src/stress_tester.py` | Synthetic load for testing alerts |
| `src/web/` | Dashboard and API |

Deep dive: [docs/how-it-works.md](docs/how-it-works.md)

## Not spamming people

The hard part of monitoring isn't detecting problems — it's not crying wolf. A
developer machine crosses CPU thresholds dozens of times a day. Alert on all of
them and within two days everyone mutes the channel, taking the real alerts with it.

Four gates, in order:

1. **Severity floor** — `MIN_ALERT_LEVEL=critical` by default. "Strained" is
   neither sent nor recorded. Set to `warning` if you want those too.
2. **Confirmation** — a level must hold for 3 consecutive samples.
   *Exception:* `critical` skips this, because waiting 15 more seconds while the
   machine dies is too long. `warning` gets no exception — that's the spiky one.
3. **Cooldown** — 15 minutes of silence after each alert at the same level.
4. **Escalation** — `warning → critical` breaks the cooldown and fires immediately.

A "back to normal" message is sent exactly once, and only if a real alert preceded it.

## Adaptive sampling

| Situation | Interval |
|---|---|
| Dashboard open | 2s — effectively live |
| Nobody watching | 15s — easier on battery and disk |
| Machine overloaded | 2s, watched or not |

The web process touches `data/viewer-ping` whenever the dashboard asks for data;
the daemon reads its mtime. No ports, no locks, no SQLite writes on the hot path.

## Dashboard

Dark theme. Charts drawn with **ECharts**, vendored into
`src/web/static/lib/` — the page makes no external requests and works offline,
which is exactly when you need it most.

| Chart | Question it answers |
|---|---|
| Timeline | Is the machine getting better or worse? (15 min → 24 h) |
| Memory breakdown | Where is the RAM going, how thin is the free slice |
| Per-core CPU | One core pinned, or genuinely maxed out |
| Application trend | Which app is growing and never releasing |
| Disk usage | Which volume is running out |

## Configuration

| File | What it controls |
|---|---|
| `.env` | Webhook, intervals, severity floor, Claude settings |
| `config/thresholds.yaml` | When each metric counts as strained or overloaded |
| `config/teams-message.yaml` | Message content **and JSON field names** |

Notable knobs in `thresholds.yaml`:

- `memory.min_available_mb` — alert when free RAM drops below this regardless of
  percentage. More meaningful than `%`: 85% on a 64GB machine leaves 9GB, on an
  8GB machine it leaves 1.2GB.
- `prediction.ram_exhaust_within_minutes` — how far ahead to warn.
- `baseline.spike_multiplier` — how many times above normal counts as anomalous.

## Microsoft Teams

Office 365 Connectors were retired in May 2026. Use Workflows instead:
Teams → channel → `⋯` → **Workflows** → *"Post to a channel when a webhook request
is received"* → copy the URL into `TEAMS_WEBHOOK_URL`.

Message content lives entirely in `config/teams-message.yaml`, including the JSON
field names. Edit it and the next alert picks it up — no code change, no restart.

But what Teams *displays* is decided by your Power Automate flow: if the flow has
a hardcoded Adaptive Card, you'll see its labels no matter what you send.
[docs/teams-flow-setup.md](docs/teams-flow-setup.md) covers converting the flow to
accept free-form content.

## Testing alerts for real

The only way to be sure alerting works is to make the machine genuinely struggle.
Requires `watch` running in parallel.

```bash
.venv/bin/python -m src.cli stress --level warning --duration 60
.venv/bin/python -m src.cli alerts
```

`--level critical` pushes RAM to ~94%. Save your work first — the machine will
noticeably slow down.

Safety: always leaves at least 700MB free, hard time limit, Ctrl+C releases
immediately, and it stops allocating if free memory drops to a dangerous level.

Run `alerts --clear` before retrying: cooldown is measured from the most recent
alert, so leftover records make the next test silent — easy to mistake for a bug.

## Laptops with two GPUs

On Optimus laptops (`prime-select on-demand`) the dashboard tracks both:

| | Integrated (AMD) | Discrete (NVIDIA) |
|---|---|---|
| Who uses it | Everything: browser, 4K video, desktop | Only apps that ask for it |
| Typical | 5–30% | 0%, asleep |
| Power | a few watts | 1W idle, 20–50W active |

A sleeping discrete GPU is **normal and good** — it saves battery. Don't judge by
temperature: a sleeping card still reads 50°C because it shares a heatsink with
the CPU. Power draw and clock speed are the real evidence, and that's what the
code uses.

Wake it when you need it:

```bash
prime-run blender     # any graphics app
```

CUDA workloads (PyTorch, Ollama, `ffmpeg -hwaccel cuda`, Blender with CUDA/OptiX)
use it automatically without that wrapper.

Ubuntu doesn't ship `prime-run`. Create it once:

```bash
mkdir -p ~/.local/bin
cat > ~/.local/bin/prime-run <<'EOF'
#!/bin/bash
exec env __NV_PRIME_RENDER_OFFLOAD=1 \
         __VK_LAYER_NV_optimus=NVIDIA_only \
         __GLX_VENDOR_LIBRARY_NAME=nvidia "$@"
EOF
chmod +x ~/.local/bin/prime-run
```

## Changing the output language

The app currently speaks Vietnamese. Three places produce user-facing text:

1. **`src/claude_analyzer.py`** — `_SYSTEM_RULES` instructs Claude to write in
   Vietnamese and to avoid technical jargon. Rewrite that prompt in your language;
   keep the anti-jargon rules, they're what make output readable.
2. **`config/teams-message.yaml`** — message templates. Plain text, edit freely.
3. **`src/threshold_checks.py`** and **`src/analysis_fallback.py`** — the
   Python-written sentences used when Claude is unavailable.

Dashboard labels live in `src/web/templates/dashboard.html` and the `render-*.js`
files. Application descriptions ("database", "web browser") are in
`src/collectors/friendly_names.py`.

There is no i18n framework — this was built for one machine and one team. Adding
one would be straightforward but nothing needs it yet.

## Privacy

- The dashboard binds to `127.0.0.1` only, with no authentication. Exposing it
  remotely requires a tunnel **and** an auth layer you add yourself.
- Prompts sent to Claude contain **application names** and resource figures.
  No file contents, no full command lines, no environment variables.
- `.env` is gitignored. Don't commit your webhook.

## Tests

```bash
.venv/bin/pytest tests/ -q
```

50 tests, concentrated on the parts where mistakes are expensive: the alert gate,
threshold grading, trend prediction, and message templating.

## License

MIT

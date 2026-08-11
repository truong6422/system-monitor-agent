# How it works

For people modifying the code. For daily use, see [README](../README.md).

*[Tiếng Việt](vi/cach-hoat-dong.md)*

## The governing principle

**Claude is never on the critical path.** Everything essential — reading metrics,
grading thresholds, deciding whether to alert, sending to Teams — is plain Python.
Claude only adds the explanation. Lose the network or run out of quota and alerting
still works, just less polished (`analysis_fallback.py` writes a replacement).

Design consequence: `claude_analyzer.analyse()` **never raises**.

## The main loop

Each pass in `monitor_daemon.py`:

1. `system_metrics.collect()` — full snapshot
2. `threshold_engine.evaluate()` — grade ok / warning / critical
3. `baseline_store.record()` — write history **before** analysis, because the next
   pass's prediction needs this sample
4. `state_store.save_state()` — write immediately, **before** asking Claude
5. If due: call Claude, then write again
6. `AlertGate.observe()` — decide whether to interrupt anyone

The order of steps 4 and 5 matters. Claude takes 15–20 seconds. Writing afterwards
means the dashboard believes the daemon is dead for that entire window, and every
restart shows a gap.

## Adaptive sampling

```
machine overloaded        → 2s   (dense data to reconstruct what happened)
someone watching          → 2s   (smooth on screen)
otherwise                 → 15s  (battery, disk)
```

Detecting a viewer: the web process touches `data/viewer-ping` whenever the
dashboard requests data, the daemon reads its mtime. No ports, no locks, no SQLite
writes on the hot path. `viewer_presence.touch()` rate-limits itself to once every
3 seconds to avoid pointless disk writes.

## Grouping processes into applications

`process_grouper.py` collapses 60 Chrome processes into one row. Easy things to
get wrong:

- **Prime the CPU counters** (`prime_cpu_counters()`) at startup. psutil computes
  `cpu_percent` as a delta between two calls; without priming, the first
  measurement reports 0% for everything.
- **Divide by core count.** psutil reports 800% when an app saturates 8 cores;
  users need "67% of the machine".
- **Summing RSS overcounts** because Chrome processes share memory. USS is accurate
  but very slow; `top` and `htop` sum RSS too, so the error is acceptable.
- **Rank with a CPU weight**: `memory_mb + cpu_percent * 50`. Without the
  multiplier, an app burning 100% CPU with little memory never makes the table —
  precisely when it's the culprit.

`friendly_names.py` translates process names. It matches longer keys first so
"chromium" isn't swallowed by "chrome". For `node`/`python`/`java` it digs the
script name out of the command line, since those three names say nothing alone.

## Baseline — learning the machine's habits

`baseline_store.py` uses the **median**, not the mean: one heavy build drags the
mean up for a week, while the median shrugs it off.

Comparison prefers **the same hour of day** — a machine at 9am (just booted) is
nothing like the same machine at 3pm (everything open). Not enough samples for
that hour, fall back to all history.

At least 30 samples before drawing conclusions (`baseline.min_samples`). This is
what makes "Chrome is using 3× its usual amount" possible instead of just
"Chrome is using 5GB".

## Prediction

`trend_predictor.py` — least-squares linear regression over the last 10 minutes of
samples. Simple, good enough for a steadily rising line, and **explainable**.

The RAM limit is set at 95%, not 100%: past that point the system is already
swapping hard and everything feels sluggish, so warning at 100% is too late.

Slopes below 0.15%/minute count as flat, which keeps noise from producing
predictions. Needs at least 6 samples.

## Not spamming people

The hard part of monitoring isn't detection — it's restraint. A developer machine
crosses CPU thresholds dozens of times a day. Alert on all of them and within two
days everyone mutes the channel, taking the real alerts with it.

`notifier.AlertGate` has four gates, in order:

1. **Severity floor** (`MIN_ALERT_LEVEL`) — defaults to `critical` only.
2. **Confirmation** — the level must hold for N consecutive samples. *Exception:*
   `critical` skips this, because waiting another 15 seconds while the machine
   dies is too long. `warning` gets no exception — it's the spiky one.
3. **Cooldown** — 15 minutes of silence at the same level.
4. **Escalation** — `warning → critical` breaks the cooldown.

The "back to normal" message fires exactly once, and only if a real alert preceded
it. It's recorded at level `ok`, so `recent_alerts()` deliberately keeps that level
even when filtering — otherwise history tells only half the story.

## Laptops with two GPUs

Optimus laptops have a discrete GPU (NVIDIA) and an integrated one (AMD). Under
`on-demand`, the discrete card sleeps until an app names it explicitly — meaning
**the integrated GPU is what actually draws your screen**, including 4K video.

Two traps already hit:

- **Temperature tells you nothing.** A sleeping discrete card still reads 50°C
  because it shares a heatsink with the CPU. Distinguish by **power draw**
  (1W asleep / 20–50W active) and **clock speed** (300MHz / ~1600MHz).
- **`--query-compute-apps` only sees CUDA processes (type C)** and misses graphics
  processes (type G) — that is, it misses games and Blender while they render.
  Use `nvidia-smi pmon`. That command samples for ~1 second, so only call it once
  the card is awake.

The integrated GPU is exempt from memory thresholds: it borrows system RAM, so
that figure filling up is routine, and RAM already has its own section.

## Sending to Teams

`teams_notifier.py` only sends. The content and the **JSON field names** live
entirely in `config/teams-message.yaml`.

The biggest trap: a Power Automate flow **concatenates** your values into a
pre-pasted Adaptive Card JSON blob, escaping nothing. So we escape, in this order:

1. `\` → `\\` (first, or step 3 gets double-escaped)
2. `"` → `\"` (Claude writes things like `press "Ctrl+Shift+Esc"`, enough to break it)
3. newline → the two-character sequence `\n`

Disable with `TEAMS_ESCAPE_NEWLINES=0` if your flow takes raw text without a card.

See [teams-flow-setup.md](teams-flow-setup.md) for converting a flow to accept
free-form content.

## Database

One SQLite file, four tables. **WAL is mandatory** because the daemon and the web
process run concurrently. `db.py` owns every table definition and the connection
helper — kept in one place so the two stores can't drift apart in configuration
and produce locking bugs that are miserable to trace.

| Table | Contents | Pruned |
|---|---|---|
| `samples` | Whole-machine metrics | after 7 days |
| `app_samples` | Per-application RAM/CPU | after 7 days |
| `current_state` | Exactly 1 row, latest snapshot | overwritten |
| `alerts` | Alert history | after 30 days |

## Testing

`stress_tester.py` generates real load to exercise the whole chain. Safety layers:
leaves at least 700MB free, hard time limit, Ctrl+C releases immediately, stops
allocating if free memory reaches a dangerous level. It writes into every page it
allocates — otherwise Linux only promises the memory without handing it over.

Run `alerts --clear` before retrying; cooldown is measured from the most recent alert.

## Easy things to break

- Touch `AlertGate` and run `tests/test_alert_gate.py`. The logic there is dense
  with edge cases, and one loosely written test previously hid a real bug where a
  single spike triggered an alert.
- Add a template variable and you must add it to `build_variables()` too, or it
  renders as a dash. A misspelled variable **won't** break the message — that's
  deliberate.
- Every string reaching an end user must be plain language: no "swap", no
  "load average", no "RSS". This rule lives in Claude's prompt and in
  `threshold_checks.py`.

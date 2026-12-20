# Plan: spark can take over Nestor's jobs

**Built 2026-12-20** (steps 1 to 5; departures in [sessions/2026-12-20.md](sessions/2026-12-20.md), how-to in [takeover.md](takeover.md)). A real takeover is still to be tried.

Written 2026-12-20. Owner's decision that day: **the Mac stays the job runner;
spark must be able to take over** when the Mac is away, broken or being
rebuilt. One code version for both hosts. Every host difference lives in a
gitignored `.env` or `.claude/settings.local.json`.

## What "take over" means

Spark runs the same four jobs (morning page, checks, meeting prep, wrap-up)
with the same skills, writes the same `briefings/` files, sends the same
phone alerts, and serves the phone pages. It does this only while it is the
runner. The Swift app stays Mac-only and is not part of this plan.

Known losses on spark, accepted:

- **No WhatsApp.** The chat database belongs to the Mac WhatsApp app and needs
  macOS Full Disk Access. The skills must leave the WhatsApp section out
  cleanly on a host without the tool. Never write "could not be written".
- **No Obsidian digests or news script** unless they are reachable. The vault
  is at `~/obsidian` on the Mac only, and the news script at
  `~/code/gemini-tasks/news-digest/run.sh`. Spark can read the Mac's files over
  the fleet mounts (see `~/.claude/docs/sections/fleet-hosts.md`). If the mount
  is not there, the papers and news sections are left out like WhatsApp.
- **Late mornings.** Spark powers off at 03:30 and starts when someone starts
  it. The boot times seen were 07:33, 08:16 and 09:24 (2026-12-18 to 12-20). The
  morning page is built at the first tick after boot, as `morning_due` already
  does for a Mac that slept.

## Steps

Each step is a branch off `main`, merged when verified.

### 1. Host-neutral skills (`~/.claude/skills/briefing`, `concierge-*`)

The skills are in the `~/.claude` repo, shared by both hosts. Today they name
`/Users/jeffdekerj/code/swift/concierge/...` about 25 times, plus the Mac
Chrome path and the Obsidian paths.

- Paths to `briefings/` become relative. Jobs always run with the project
  folder as the working directory (tick.py's `cwd`, the app's Refresh).
- The digest, news and nightly folders come from a line the job runner adds
  to the prompt, or a small `briefings/state/host.json` that tick.py writes
  before each run: `{"host": "mac"|"spark", "digests": path or null, "news":
  ..., "nightly": ..., "chrome": path, "whatsapp": true|false}`. The skill
  reads that file first and leaves out any section whose source is null.
- The Chrome check uses the `chrome` path from that file. Spark's is
  `/usr/bin/google-chrome`.
- The nightly folder is local on spark:
  `~/keymodule/code/experiments-ai/reaction-extract/out/nightly/`. The Mac
  reaches it through `~/mnt/mit_dgx/...`.

Check: one `claude -p "/briefing"` on the Mac gives the same page as before.
On spark it gives a whole page without a WhatsApp section.

### 2. The job runner (`Scripts/tick.py`)

- `mac_awake()` and the `osascript` notification run only when
  `sys.platform == "darwin"`. Phone alerts (ntfy) run everywhere.
- `CLAUDE`, `AGY`, `DIGESTS`, `NEWS` default to whatever is on `PATH` or present.
  Spark has `~/.local/bin/claude` and `~/.local/bin/agy`. Each can be
  overridden from `.env`. tick.py loads `.env` itself, since systemd and
  launchd pass no shell environment.
- **The runner switch.** `CONCIERGE_RUNNER=1` in `.env` on the runner only.
  Without it, tick.py exits at once and logs one line. The Mac gets
  `CONCIERGE_RUNNER=1`. Spark gets `0` until a takeover.
- Writes `briefings/state/host.json` (step 1) before each job.
- Tests: the existing pure-function tests, plus the platform branches through
  a seam. Pass the platform and a notifier in. Never monkeypatch
  `sys.platform`.

Check: the Mac tick runs as before. On spark, `CONCIERGE_RUNNER=0 python3
Scripts/tick.py` logs "not the runner" and exits 0.

### 3. Spark's settings and timer

- `.claude/settings.json` keeps only what both hosts share. The Mac Chrome
  path, the `sessions.py` path and the `additionalDirectories` move to a
  gitignored `.claude/settings.local.json` on each host. A tracked
  `settings.local.example.json` per host shows what goes in.
- Trust the folder on spark (`hasTrustDialogAccepted` in `~/.claude.json`).
  Check `claude auth status`.
- A systemd user timer (`Scripts/concierge-tick.timer` + `.service`, every
  15 minutes, `Persistent=true`) in place of the launchd plist. Its job is a
  short `claude -p` that mostly waits on the network. Decide whether it goes
  through Slurm (`spark-job -c 1 --mem 2G`). The fleet rule is that batch work
  on spark goes through Slurm, but a 15-minute tick that usually exits at once
  is a timer job. Run the real jobs through `spark-job`, and keep the tick
  itself plain.
- Register `recall` and the personal and finance searches on spark if they
  are missing (`claude mcp list` in the folder).

### 4. Pages from spark

- `docker-compose.yml` stays the same. Spark's `docker-compose.override.yml`
  (gitignored) is all that differs, if anything.
- caddy-proxy's tsnet `:39443` block sends to the Mac relay
  (`UPSTREAM_NESTOR_PAGES`). On a takeover it points at the spark container
  instead. Write this as an env switch in caddy-proxy, its own branch there:
  `caddy validate`, then a graceful reload.
- While the Mac is the runner, spark's pages container is not started.

### 5. Takeover and handback, written down

A short `docs/takeover.md`:

1. Mac: set `CONCIERGE_RUNNER=0`, or the Mac is off.
2. Copy the state across: `briefings/` from Mac to spark (rsync, keeping
   `dismissed.json`, `open-items.json`, `state/`). Without it the page
   repeats dismissed items.
3. Spark: set `CONCIERGE_RUNNER=1`, start the timer, start the pages
   container, switch caddy-proxy's upstream.
4. Handback is the same in reverse, with `briefings/` rsynced back.

Check it once for real: hand over for one morning, then hand back.

## Not in this plan

- Running the Swift app on Linux.
- WhatsApp on spark.
- Both hosts sharing one `briefings/` folder over NFS. macOS `._` files and two
  writers make this fragile. Copying on takeover is simpler.

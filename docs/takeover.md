# Takeover and handback

The Mac runs Nestor's jobs. Spark can take over when the Mac is away, broken
or being rebuilt, and hand back after. Plan and reasons:
[plan-spark-takeover.md](plan-spark-takeover.md).

Only one host may be the runner at a time. If both run, the phone gets every
notice twice and each host keeps its own page.

## What spark already has

These are in place since 2026-12-20. A takeover changes none of them.

- The checkout at `~/code/concierge`, with a gitignored `.env` made from
  `env.spark.example`. It holds `CONCIERGE_RUNNER=0`, and each claude job
  goes through Slurm (`srun`, adhoc queue, named `nestor`).
- The systemd user timer `concierge-tick.timer`, every 15 minutes. While the
  switch is 0, each tick logs one line ("not the runner on spark") and stops.
  Read it with `journalctl --user -u concierge-tick.service`.
- The pages image `concierge-pages:local`. Its container `nestor-pages` is
  stopped.
- The shared front's `:39443` route tries the Mac first and spark's
  `nestor-pages` second, checking the Mac every 30 seconds. So the phone
  shows spark's pages whenever the Mac's pages do not answer and spark's
  container runs. The proxy needs no change for a takeover.

- WhatsApp through its own server, `whatsapp-web-mcp` (repo
  `JeffDeKerj/whatsapp-web-mcp`, systemd user service, `127.0.0.1:47811`). It keeps
  a WhatsApp Web session linked in its own Chrome profile, and `.env` has
  `CONCIERGE_WHATSAPP=1`. Check it with `curl -s 127.0.0.1:47811/status`: it must
  say `ready`. If it does not, the page reports WhatsApp as down. Linking is in
  that repo's README.

What spark does not have: the Obsidian papers and news digests,
and the Mac's banners and voice. The page leaves those sections out and says
"Not on this host" in its footer. Spark powers off at 03:30, so the morning
page comes at the first tick after someone starts it.

## Takeover

1. **Stop the Mac.** If the Mac is on, add `CONCIERGE_RUNNER=0` to
   `~/code/swift/concierge/.env` there. If it is off or broken, skip this
   step, but do it as soon as the Mac is back: it is the runner by default.
   The Mac's checkout must be at `60e0194` or later. Older code ignores
   `.env`: run `git pull` in it first, and in `~/.claude` too for the skills.
2. **Copy the state to spark.** Without it the page repeats items the owner
   dismissed. From spark, with the Mac on:
   ```
   rsync -a --delete --exclude .tick.lock \
     jeffdekerj@100.85.65.117:code/swift/concierge/briefings/ ~/code/concierge/briefings/
   ```
   With the Mac off there is nothing to copy. Spark then starts from what it
   has, and dismissed items may come back once.
3. **Make spark the runner.** In `~/code/concierge/.env` on spark, set
   `CONCIERGE_RUNNER=1`. The next tick runs whatever is due.
4. **Serve the pages from spark.** `cd ~/code/concierge && docker compose up -d pages`.
   If the Mac is on, also stop its pages there: `docker compose stop pages`.
5. **Check.** `systemctl --user start concierge-tick.service`, then
   `journalctl --user -u concierge-tick.service -n 5` and `tail -3 briefings/runs.jsonl`.

## Handback

1. **Stop spark.** Set `CONCIERGE_RUNNER=0` in spark's `.env`, then
   `docker compose stop pages`.
2. **Copy the state back.** On the Mac:
   ```
   rsync -a --delete --exclude .tick.lock \
     spark-mit:code/concierge/briefings/ ~/code/swift/concierge/briefings/
   ```
3. **Make the Mac the runner.** Remove the `CONCIERGE_RUNNER=0` line from the
   Mac's `.env`, and start its pages container if it was stopped.

## Check it once

Not yet done. Hand over for one morning, then hand back. The Mac was off on
2026-12-20, so the pieces were checked one by one on spark:

| Check on spark, 2026-12-20 | Result |
|---|---|
| `/briefing` | whole page in 67 s, $0.71, sections without a source left out |
| one tick with the switch on | a check and a meeting prep ran through `srun` |
| the timer with the switch off | one line, exit 0 |
| pages through the front | spark's container served `/today` once the Mac was marked down |

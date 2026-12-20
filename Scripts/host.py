"""What this host gives Nestor's jobs, printed as JSON. Every skill runs it first
(`python3 -I Scripts/host.py`, from the project folder) and leaves out any section
whose source is null here. tick.py uses the same answer for its own paths.

The Mac is the usual runner and spark can take over (docs/plan-spark-takeover.md).
One code version serves both: what differs is found here, or set in the project's
gitignored `.env` (KEY=value lines), which this file reads itself because launchd
and systemd pass no shell environment.

  CONCIERGE_DIGESTS        folder of the papers digests (Obsidian)
  CONCIERGE_NEWS_DIGESTS   folder of the news digests (Obsidian)
  CONCIERGE_NEWS           the script that writes today's news digest
  CONCIERGE_NIGHTLY        folder of Keymodule's reaction nightly reports
  CONCIERGE_CHROME         Chrome binary for the page check
  CONCIERGE_WHATSAPP       1 or 0: whether this host has the WhatsApp tools
  CONCIERGE_RUNNER         1 on the host that runs the jobs, 0 elsewhere (default: the
                           Mac is the runner, spark is not)
  CONCIERGE_JOB_PREFIX     put in front of each claude job by tick.py (spark: srun ...)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Callable, Mapping

ROOT = Path(__file__).resolve().parent.parent
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
NIGHTLY = "keymodule/code/experiments-ai/reaction-extract/out/nightly"


def read_env(path: Path) -> dict[str, str]:
    """KEY=value lines of a .env file; blank lines and # comments skipped. Pure but for the read."""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return {}
    out = {}
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip().removeprefix("export ").strip()] = value.strip().strip("'\"")
    return out


def environment(root: Path = ROOT) -> dict[str, str]:
    """The process environment with the project's .env under it: a variable already
    set in the environment wins."""
    return {**read_env(root / ".env"), **os.environ}


def flag(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def host_info(platform: str, home: Path, env: Mapping[str, str], now: dt.datetime,
              is_dir: Callable[[Path], bool] = Path.is_dir,
              is_file: Callable[[Path], bool] = Path.is_file,
              which: Callable[[str], str | None] = shutil.which,
              root: Path = ROOT) -> dict:
    """What this host has. A source the host is meant to have keeps its path even when
    it cannot be read now, so the skill reports it as down; a source the host does not
    have is null, and the skill leaves its section out quietly. Pure, for tests."""
    mac = platform == "darwin"

    def path(key: str, default: Path, here: bool) -> str | None:
        """`here`: the host is meant to have it, so keep the path even if missing now."""
        p = Path(env[key]) if env.get(key) else default
        return str(p) if here or is_dir(p) or is_file(p) else None

    chrome = env.get("CONCIERGE_CHROME") or (MAC_CHROME if mac and is_file(Path(MAC_CHROME)) else None) \
        or which("google-chrome") or which("chromium") or which("chromium-browser")
    start = dt.datetime.combine(now.date(), dt.time())
    yesterday = start - dt.timedelta(days=1)
    return {
        "host": "mac" if mac else "spark",
        "runner": flag(env.get("CONCIERGE_RUNNER"), mac),
        "briefings": str(root / "briefings"),
        "whatsapp": flag(env.get("CONCIERGE_WHATSAPP"), mac),
        "digests": path("CONCIERGE_DIGESTS", home / "obsidian/Biochem Data Extraction/digests", mac),
        "newsDigests": path("CONCIERGE_NEWS_DIGESTS", home / "obsidian/News/digests", mac),
        "newsScript": path("CONCIERGE_NEWS", home / "code/gemini-tasks/news-digest/run.sh", False),
        # Keymodule's nightly runs on spark; the Mac reads it over the fleet mount.
        "nightly": path("CONCIERGE_NIGHTLY", home / ("mnt/mit_dgx/" if mac else "") / NIGHTLY, True),
        "chrome": chrome,
        # Dates the skills need, so no skill depends on BSD or GNU `date` flags.
        "today": now.date().isoformat(),
        "yesterday": yesterday.date().isoformat(),
        "twoDaysAgo": (start - dt.timedelta(days=2)).date().isoformat(),
        "yesterdayStartUnix": int(yesterday.timestamp()),
    }


def current() -> dict:
    return host_info(sys.platform, Path.home(), environment(), dt.datetime.now())


if __name__ == "__main__":
    print(json.dumps(current(), indent=1))

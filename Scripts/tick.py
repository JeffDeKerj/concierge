"""Run Concierge's daytime jobs when they are due. launchd starts this every
15 minutes on the Mac (Scripts/com.concierge.tick.plist), and a systemd timer on
spark (Scripts/concierge-tick.timer). It reads briefings/settings.json itself, so a
job that is switched off or paused costs no tokens.

Only the runner runs jobs: the Mac by default, spark only when its `.env` says
CONCIERGE_RUNNER=1 (docs/takeover.md). What differs between the hosts comes from
Scripts/host.py.

Jobs, each a Claude Code skill run headless in the project folder:
  briefing          the morning page, when today's is not written yet
  concierge-check   new urgent things since the last look
  concierge-prep    a note before a calendar event (from briefings/agenda/<day>.json)
  concierge-wrapup  the evening summary
Each run is logged to briefings/runs.jsonl like the app's own runs, and new
entries in briefings/updates/<day>.json marked "notify" become a Mac
notification and an ntfy message. The phone is also told when the morning
page is ready, or that it could not be built.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # host.py, also under python3 -I
import host  # noqa: E402

ROOT = Path(os.environ.get("CONCIERGE_DIR", Path(__file__).resolve().parent.parent))
B = ROOT / "briefings"
ENV = host.environment(ROOT)
HOST = host.host_info(sys.platform, Path.home(), ENV, dt.datetime.now(), root=ROOT)
MAC = sys.platform == "darwin"
CLAUDE = ENV.get("CONCIERGE_CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude")
# Put in front of every claude job, e.g. spark's Slurm queue:
# CONCIERGE_JOB_PREFIX=srun --quiet -p adhoc -t 25 -c 1 --mem 2G -J nestor
JOB_PREFIX = shlex.split(ENV.get("CONCIERGE_JOB_PREFIX", ""))
NTFY = ENV.get("CONCIERGE_NTFY", "https://apps.tailf7bf45.ts.net:31443/concierge")
DEFAULTS = dict(pausedOn=None, morning=True, morningAt="07:20", morningModel="sonnet", morningTries=3,
                morningRetryMinutes=30, checks=True, checkEveryMinutes=120, checkFrom="09:00",
                checkTo="19:00", prep=True, prepMinutes=30, wrapup=True, wrapupAt="18:30",
                notifyMac=True, notifyPhone=True, checkModel="haiku", prepModel="sonnet",
                wrapupModel="sonnet", speak=True, voice="", speakFrom="08:30", speakTo="17:00",
                quietInEvents=True, silenceUntil=None,
                papersModel="gemini-4-hydrogen-high", news=True)
DIGESTS = Path(HOST["digests"]) if HOST["digests"] else None
RUN_LIMIT = 1200  # seconds of clock time a job may take, sleep included
NEWS = Path(HOST["newsScript"]) if HOST["newsScript"] else None
NEWS_LIMIT = 900
NAME = "Nestor"  # what the owner calls it: the title of every notification
APP = os.environ.get("CONCIERGE_APP")  # set by the app's --tick launcher


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def hm(text: str) -> dt.time:
    h, m = text.split(":")
    return dt.time(int(h), int(m))


def page_done(page: Path, now: dt.datetime) -> bool:
    """Whether today's page is written. The skill writes it in parts, with a marker
    where each part goes: a page that still has markers and has not changed for ten
    minutes was left half-written by a run that died."""
    try:
        text = page.read_text(errors="replace")
        changed = dt.datetime.fromtimestamp(page.stat().st_mtime)
    except OSError:
        return False
    return "<!-- S:" not in text or now - changed < dt.timedelta(minutes=10)


def morning_due(s: dict, state: dict, now: dt.datetime, page_written: bool) -> bool:
    """Whether to build the morning page now: after the set time, while today's page
    is missing, a few tries at most with a pause between them. A Mac that slept
    through the set time builds the page at its first tick after waking. Pure, for tests."""
    if not s["morning"] or page_written or now.time() < hm(s["morningAt"]):
        return False
    tries = state.get("morning") or {}
    if tries.get("day") != now.date().isoformat():
        return True
    if tries.get("count", 0) >= s["morningTries"]:
        return False
    try:
        last = dt.datetime.fromisoformat(tries["last"])
    except (KeyError, ValueError):
        return True
    return now - last >= dt.timedelta(minutes=s["morningRetryMinutes"])


def due_jobs(s: dict, state: dict, now: dt.datetime, agenda: list,
             page_written: bool = True) -> list[tuple[str, str, str]]:
    """(kind, skill argument, model) for every job due now. Pure, for tests."""
    today = now.date().isoformat()
    if s.get("pausedOn") == today:
        return []
    jobs = []
    if morning_due(s, state, now, page_written):
        jobs.append(("morning", "/briefing", s["morningModel"]))
    if s["checks"] and hm(s["checkFrom"]) <= now.time() <= hm(s["checkTo"]):
        last = state.get("lastCheck")
        if not last or now - dt.datetime.fromisoformat(last) >= dt.timedelta(minutes=s["checkEveryMinutes"]):
            jobs.append(("check", "/concierge-check", s["checkModel"]))
    if s["prep"]:
        done = set(state.get("prepDone", []))
        for ev in agenda:
            try:
                start = dt.datetime.fromisoformat(ev["start"])
                if start.tzinfo:
                    start = start.astimezone().replace(tzinfo=None)
            except (KeyError, ValueError):
                continue
            ahead = start - now
            if dt.timedelta(0) < ahead <= dt.timedelta(minutes=s["prepMinutes"]) and ev.get("id") not in done:
                jobs.append(("prep", f"/concierge-prep {ev.get('id')}", s["prepModel"]))
    if s["wrapup"] and now.time() >= hm(s["wrapupAt"]) and state.get("wrapupDone") != today:
        jobs.append(("wrapup", "/concierge-wrapup", s["wrapupModel"]))
    return jobs


def full_wake(systemstate: str) -> bool:
    """Whether the Mac is properly awake. In a dark wake, the few seconds it wakes
    every quarter hour at night, `pmset -g systemstate` lists no Graphics. A job
    started then crawls along in those seconds for hours. Pure, for tests."""
    line = next((l for l in systemstate.splitlines() if "Capabilities" in l), None)
    return line is None or "Graphics" in line  # unknown output: do not block the jobs


def awake(mac: bool = MAC, probe=None) -> bool:
    """Whether to run now: only a Mac can be in a dark wake."""
    return not mac or (probe or mac_awake)()


def mac_awake() -> bool:
    try:
        out = subprocess.run(["pmset", "-g", "systemstate"], capture_output=True, text=True, timeout=10)
        return full_wake(out.stdout)
    except (subprocess.SubprocessError, OSError):
        return True


def run_until(cmd: list, limit: float, clock=time.time, poll: float = 30, **kw) -> str:
    """Run cmd and return its output, killing it once `limit` seconds of clock time
    have passed. subprocess's own timeout counts no time asleep, so a job caught by
    the Mac's sleep could hold the tick lock for a day."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)
    deadline = clock() + limit
    while True:
        try:
            return proc.communicate(timeout=poll)[0]
        except subprocess.TimeoutExpired:
            if clock() > deadline:
                proc.kill()
                proc.communicate()
                raise


def fetch_news(s: dict) -> None:
    """Before the morning page: today's news digest, written by Antigravity on
    the owner's sign-in. It skips at once when today's is there, and a missing
    digest only leaves the page's news section out."""
    if not s["news"] or not NEWS or not NEWS.is_file():
        return
    try:
        run_until([str(NEWS)], NEWS_LIMIT, env={**os.environ, "NEWS_TRIES": "2"})
    except (subprocess.SubprocessError, OSError):
        pass


def job_command(prefix: list, prompt: str, model: str, claude: str = CLAUDE) -> list:
    """The command line of one headless job, behind the host's prefix. Pure, for tests."""
    return [*prefix, claude, "-p", prompt, "--output-format", "json", "--model", model,
            # Unsaved, so the app's question box keeps resuming its own conversation.
            "--no-session-persistence"]


def run(kind: str, prompt: str, model: str) -> None:
    try:
        stdout = run_until(job_command(JOB_PREFIX, prompt, model), RUN_LIMIT,
                           cwd=ROOT,
                           # Nestor's own run: the desk hook leaves it alone.
                           env={**os.environ, "NESTOR_RUN": "1"})
        report = json.loads(stdout or "{}")
    except (subprocess.SubprocessError, ValueError, OSError) as exc:
        report = {"is_error": True, "result": str(exc)}
    usage = report.get("usage") or {}
    entry = {
        "when": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind,
        "backend": "claude", "costUSD": report.get("total_cost_usd"), "durationMs": report.get("duration_ms"),
        "inputTokens": sum(usage.get(k, 0) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")) or None,
        "outputTokens": usage.get("output_tokens"), "turns": report.get("num_turns"),
        "model": model, "failed": bool(report.get("is_error")), "sessionID": report.get("session_id"),
        "sessionCostUSD": report.get("total_cost_usd"),
    }
    with open(B / "runs.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def in_event(now: dt.datetime, agenda: list) -> bool:
    for ev in agenda:
        try:
            start, end = (dt.datetime.fromisoformat(ev[k]) for k in ("start", "end"))
        except (KeyError, ValueError):
            continue
        start, end = (t.astimezone().replace(tzinfo=None) if t.tzinfo else t for t in (start, end))
        if start <= now < end:
            return True
    return False


def may_speak(s: dict, now: dt.datetime, agenda: list) -> bool:
    """Whether Concierge may talk now. Pure, for tests."""
    if not s["speak"]:
        return False
    if s.get("silenceUntil"):
        try:
            if now < dt.datetime.fromisoformat(s["silenceUntil"]):
                return False
        except ValueError:
            pass
    if not hm(s["speakFrom"]) <= now.time() <= hm(s["speakTo"]):
        return False
    return not (s["quietInEvents"] and in_event(now, agenda))


def spoken(entries: list) -> str:
    """What is said for the new notifying entries, plainly. Pure, for tests."""
    lines = []
    for e in entries:
        title = str(e.get("title", "")).replace(" · ", ". ").strip()
        text = str(e.get("text", "")).strip()
        lines.append(f"{title}. {text}" if text else f"{title}.")
    if len(lines) > 1:
        lines.insert(0, f"{len(lines)} new things.")
    return " ".join(lines)


def say(s: dict, text: str) -> None:
    cmd = [APP, "--say", s["voice"], text] if APP else ["say", text]
    subprocess.run(cmd, capture_output=True, timeout=120)


def push(title: str) -> None:
    """One line to the phone, through ntfy on spark. Lost while spark is off."""
    try:
        req = urllib.request.Request(NTFY, data=title.encode(), headers={"Title": NAME})
        urllib.request.urlopen(req, timeout=10)
    except OSError:
        pass


def page_ready_text(html: str) -> str:
    """What the phone is told when the morning page is written. Pure, for tests."""
    urgent = re.search(r"<h2[^>]*>\s*Urgent actions\s*</h2>(.*?)(?:</section>|<h2)", html, re.S | re.I)
    count = len(re.findall(r"<li\b", urgent.group(1))) if urgent else 0
    what = "nothing urgent" if count == 0 else "1 urgent item" if count == 1 else f"{count} urgent items"
    return f"Morning page ready · {what}"


def morning_notice(s: dict, state: dict, page: Path, now: dt.datetime) -> str | None:
    """What to tell the phone after a morning build: the page is ready, or, after
    the last try, that there is none today. Nothing while tries are left."""
    if page_done(page, now) and "<!-- S:" not in page.read_text(errors="replace"):
        return page_ready_text(page.read_text(errors="replace"))
    if (state.get("morning") or {}).get("count", 0) >= s["morningTries"]:
        return "The morning page could not be built today. Press Refresh to try again."
    return None


def signin_warning(status: dict, now: dt.datetime) -> str | None:
    """What to tell the owner about the Claude sign-in, or None. The connectors for
    mail, calendar and Slack need the `claude auth login` sign-in, which has an end
    date; the tool gives the latest day and says it may end up to three days sooner.
    Said 10, 5, 2 and 1 days before the earliest day, then every day. Pure, for tests."""
    if not status:
        return None  # the tool could not be asked: say nothing rather than guess
    if not status.get("loggedIn"):
        return ("Nestor is signed out of Claude, so no page or check can run. "
                "Run claude auth login in a terminal.")
    try:
        latest = dt.datetime.fromisoformat(str(status["loginExpiresAt"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None
    earliest = (latest.astimezone() - dt.timedelta(days=3)).date()
    days = (earliest - now.date()).days
    if days > 10 or (days > 0 and days not in (10, 5, 2, 1)):
        return None
    when = ("any day now" if days <= 0 else "tomorrow at the earliest" if days == 1
            else f"in {days} days at the earliest, on {earliest.strftime('%A')} {earliest.day} {earliest.strftime('%B')}")
    return (f"Nestor's Claude sign-in ends {when}. Run claude auth login in a terminal before then, "
            "or the morning page and the checks stop.")


def signin_entry(text: str, now: dt.datetime) -> dict:
    """The warning as an entry of today's updates, shown on the page and notified."""
    return {"time": now.strftime("%H:%M"), "kind": "check", "tag": "HIGH", "title": "Claude sign-in",
            "text": text, "key": "topic:claude-sign-in", "notify": True}


def check_signin(s: dict, state: dict, now: dt.datetime, updates_path: Path, agenda: list) -> None:
    """Once a day, from the hour the checks start: ask the tool about the sign-in
    and warn the owner when it is about to end."""
    today = now.date().isoformat()
    if state.get("signinChecked") == today or now.time() < hm(s["checkFrom"]):
        return
    state["signinChecked"] = today
    try:
        out = subprocess.run([CLAUDE, "auth", "status"], capture_output=True, text=True, timeout=60)
        status = json.loads(out.stdout or "{}")
    except (subprocess.SubprocessError, ValueError, OSError):
        status = {}
    text = signin_warning(status, now)
    if not text:
        return
    entries = read_json(updates_path, [])
    if any(e.get("key") == "topic:claude-sign-in" for e in entries):
        return
    entry = signin_entry(text, now)
    updates_path.parent.mkdir(exist_ok=True)
    updates_path.write_text(json.dumps(entries + [entry], indent=1))
    notify(s, [entry], now, agenda)


def mac_banner(title: str) -> None:
    script = f"display notification {json.dumps(title)} with title {json.dumps(NAME)}"
    subprocess.run(["osascript", "-e", script], capture_output=True)


def notify(s: dict, entries: list, now: dt.datetime | None = None, agenda: list | None = None,
           speaker=None, mac: bool = MAC, banner=None, pusher=None) -> None:
    """Banners and the voice on the Mac only; the phone from either host."""
    entries = [e for e in entries if e.get("notify")]
    for e in entries:
        title = str(e.get("title", NAME))[:120]
        if mac and s["notifyMac"]:
            (banner or mac_banner)(title)
        if s["notifyPhone"]:
            (pusher or push)(title)
    # Spoken last: the banners show at once, the voice takes a few seconds.
    if mac and entries and may_speak(s, now or dt.datetime.now(), agenda or []):
        try:
            (speaker or say)(s, spoken(entries))
        except (OSError, subprocess.SubprocessError):
            pass


STOPPED = "This section could not be written this morning."
def gone(title: str) -> re.Pattern:
    """A section the skill left with the "could not be written" line."""
    return re.compile(r"(<h2>\s*" + re.escape(title) + r"\s*</h2>\s*)<p class=\"s\">\s*"
                      + re.escape(STOPPED) + r"\s*</p>", re.I)


PAPERS_GONE = gone("Papers to read")
MIT_GONE = gone("Yesterday in the MIT group")
PAPER = re.compile(r"^- \*\*(?P<title>[^*]+)\*\*.*?\]\((?P<url>https?://[^)\s]+)\)", re.M)
AGY = ENV.get("CONCIERGE_AGY") or shutil.which("agy") or "/opt/homebrew/bin/agy"
AGY_LIMIT = 300
AGY_PROMPT = (
    "From the digest below, pick the three papers most relevant to extracting bioactivity data "
    "from scientific documents. Prefer papers about reading documents, tables and figures over "
    "papers about compounds or targets. For each, output one HTML element: "
    '<li><span class="t"><a href="LINK">TITLE</a></span><div class="s">ONE short plain sentence '
    "on why it matters to document extraction work: what it reads, checks or benchmarks.</div></li>. "
    "Name no compound, target, assay, toxicity, dose or biological effect. "
    "Output only the three <li> elements. Do not use any tools.\n\n")
AGY_ITEM = re.compile(r'<li\b.*?<a href="(?P<url>https?://[^"]+)"[^>]*>(?P<title>.*?)</a>'
                      r'.*?class="s"[^>]*>(?P<why>.*?)</div>', re.S)


def digest_papers(digest: str, n: int = 3) -> list[tuple[str, str, str | None]]:
    """(title, link, None) of the first n items under "New papers" in a digest. Pure, for tests."""
    part = digest.split("**New papers", 1)
    if len(part) < 2:
        return []
    section = re.split(r"^\*\*", part[1].split("\n", 1)[-1], maxsplit=1, flags=re.M)[0]
    return [(m["title"].strip(), m["url"], None) for m in PAPER.finditer(section)][:n]


def agy_papers(response: str) -> list[tuple[str, str, str | None]]:
    """(title, link, why) from Antigravity's answer, tags stripped, so the page is
    built from plain text and never takes the model's HTML as it is. Pure, for tests."""
    plain = lambda s: unescape(re.sub(r"<[^>]+>", "", s)).strip()
    return [(plain(m["title"]), unescape(m["url"]), plain(m["why"]) or None)
            for m in AGY_ITEM.finditer(response)][:3]


def paper_key(url: str) -> str:
    last = url.rstrip("/").split("/")
    return "paper:" + (last[-2] if last[-1].startswith("v") and last[-1][1:].isdigit() else last[-1])


def fill_papers(html: str, papers: list, by: str) -> str | None:
    """The page with a papers section the safety filter stopped replaced by `papers`,
    (title, link, why or None). `by` says who wrote them, for the footer. None when
    there is nothing to fill. Pure, for tests."""
    if not papers or not PAPERS_GONE.search(html):
        return None
    items = "".join(
        f'\n      <li data-key="{escape(paper_key(url))}"><span class="t"><a href="{escape(url)}">'
        f"{escape(title)}</a></span>" + (f'\n        <div class="s">{escape(why)}</div>' if why else "")
        + "</li>" for title, url, why in papers)
    return fill_section(html, PAPERS_GONE, f"<ul>{items}\n    </ul>", "papers", by)


def fill_section(html: str, pattern: re.Pattern, body: str, name: str, by: str) -> str | None:
    """`html` with a stopped section's line replaced by `body`, and the footer
    saying who wrote it. None when the section was not stopped. Pure, for tests."""
    if not body.strip() or not pattern.search(html):
        return None
    html = pattern.sub(lambda m: m[1] + body, html, count=1)
    return html.replace(f"The {name} section was stopped by a safety filter.",
                        f"The {name} section was stopped by a safety filter, so {by}.")


class _Clean(HTMLParser):
    """Keeps only plain structure from a model's HTML: headings, paragraphs,
    lists and tables, with no attributes, links or scripts. Text is escaped."""
    KEEP = {"h3", "p", "ul", "li", "table", "tr", "th", "td", "b", "i"}
    DROP = {"script", "style"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.DROP:
            self.skip += 1
        elif tag in self.KEEP and not self.skip:
            self.out.append('<ul class="plain">' if tag == "ul" else f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in self.DROP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.KEEP and not self.skip:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data))


def clean_html(text: str) -> str:
    """Pure, for tests."""
    c = _Clean()
    c.feed(text)
    c.close()
    return "".join(c.out).strip()


MIT_PROMPT = """Use the whatsapp tools. Find the group chat named "MIT" with list_chats,
then read all its messages from {day} 00:00 to {next} 00:00 with read_chat. "me" is Jeff,
the owner. The group is Jeff and two Ixelis colleagues, Thierry and Stephane, who build and
evaluate machine-learning models from published data.

Write Jeff's summary of that day, in English: three or four short parts in time order
(morning, midday, afternoon, evening as fits). Each part is <h3>a short title</h3> then
<ul><li>…</li></ul> with the arguments each person made, where they ended up, any question
left open, and where Jeff took part. When a results table was shared, add it as a small
<table> with <tr>, <th> and <td>. Write it as a data-science discussion: methods,
comparisons, scores and decisions. Give datasets and prediction tasks neutral labels, and
name no compound, target, assay, toxicity, dose or biological effect. Skip greetings,
travel and personal or legal news about anyone. With no messages that day, output only
<p>No messages yesterday.</p>

Output only the HTML, nothing before or after it. Do not write any files."""


def ask_agy(prompt: str, model: str, tools: bool = False) -> str:
    """Antigravity's answer to `prompt`, on the owner's own sign-in, no API cost.
    Empty when agy is missing, signed out, slow or fails."""
    cmd = [AGY, "-p", prompt, "--model", model, "--output-format", "json"]
    if tools:
        cmd.append("--dangerously-skip-permissions")
    try:
        return json.loads(run_until(cmd, AGY_LIMIT, cwd=B) or "{}").get("response") or ""
    except (subprocess.SubprocessError, ValueError, OSError, AttributeError):
        return ""


def fill_stopped_mit(page: Path, model: str, day: dt.date) -> None:
    """After a morning build: if the filter stopped the MIT group section, have
    Antigravity read the group and write it. Left as it is when that fails."""
    try:
        html = page.read_text()
    except OSError:
        return
    if not model or not MIT_GONE.search(html):
        return
    prompt = MIT_PROMPT.format(day=day - dt.timedelta(days=1), next=day)
    body = clean_html(ask_agy(prompt, model, tools=True))
    filled = fill_section(html, MIT_GONE, body, "MIT group", "Gemini wrote it through Antigravity")
    if filled:
        page.write_text(filled)


def fill_stopped_papers(page: Path, model: str) -> None:
    """After a morning build: if the filter stopped the papers section, have
    Antigravity write it, or failing that list the digest's titles."""
    try:
        html = page.read_text()
        if not DIGESTS or not PAPERS_GONE.search(html):
            return
        digest = max(DIGESTS.glob("*.md"), key=lambda f: f.stat().st_mtime).read_text()
    except (OSError, ValueError):
        return
    filled = (model and fill_papers(html, agy_papers(ask_agy(AGY_PROMPT + digest, model)),
                                    "Gemini wrote it through Antigravity")) \
        or fill_papers(html, digest_papers(digest), "it lists the digest's titles")
    if filled:
        page.write_text(filled)


def main() -> int:
    if not HOST["runner"]:
        print(f"{dt.datetime.now():%Y-%m-%d %H:%M} not the runner on {HOST['host']}: "
              "CONCIERGE_RUNNER=1 in .env makes it one (docs/takeover.md)", flush=True)
        return 0
    if not B.is_dir() or not awake():
        return 0
    s = {**DEFAULTS, **read_json(B / "settings.json", {})}
    lock = open(B / ".tick.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0  # the previous tick is still running a job
    now = dt.datetime.now().replace(second=0, microsecond=0)
    today = now.date().isoformat()
    state_path = B / "state" / "tick.json"
    state_path.parent.mkdir(exist_ok=True)
    state = read_json(state_path, {})
    agenda = read_json(B / "agenda" / f"{today}.json", [])
    updates_path = B / "updates" / f"{today}.json"
    page = B / f"{today}.html"
    if s.get("pausedOn") != today:
        check_signin(s, state, now, updates_path, agenda)
        state_path.write_text(json.dumps(state, indent=1))
    for kind, prompt, model in due_jobs(s, state, now, agenda, page_done(page, now)):
        if kind == "morning":
            fetch_news(s)
        before = len(read_json(updates_path, []))
        run(kind, prompt, model)
        if kind == "morning":
            fill_stopped_papers(page, s["papersModel"])
            fill_stopped_mit(page, s["papersModel"], now.date())
            tries = state.get("morning") or {}
            count = tries.get("count", 0) + 1 if tries.get("day") == today else 1
            state["morning"] = {"day": today, "count": count, "last": now.isoformat()}
            notice = morning_notice(s, state, page, dt.datetime.now())
            if notice and s["notifyPhone"]:
                push(notice)
        elif kind == "check":
            state["lastCheck"] = now.isoformat()
        elif kind == "prep":
            state.setdefault("prepDone", []).append(prompt.split(" ", 1)[1])
        else:
            state["wrapupDone"] = today
        state_path.write_text(json.dumps(state, indent=1))
        notify(s, read_json(updates_path, [])[before:], now, agenda)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Tests for the pure parts of Scripts/tick.py: python3 -I -m unittest discover Tests/python"""
import datetime as dt
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("tick", Path(__file__).resolve().parents[2] / "Scripts/tick.py")
tick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tick)

NOON = dt.datetime(2026, 11, 26, 12, 0)
MEETING = [{"start": "2026-11-26T11:30:00+00:00", "end": "2026-11-26T12:30:00+00:00", "title": "Call"}]


def settings(**kw):
    return {**tick.DEFAULTS, **kw}


class MaySpeak(unittest.TestCase):
    def test_speaks_by_default_in_the_day(self):
        self.assertTrue(tick.may_speak(settings(), NOON, []))

    def test_switched_off(self):
        self.assertFalse(tick.may_speak(settings(speak=False), NOON, []))

    def test_outside_hours(self):
        self.assertFalse(tick.may_speak(settings(), NOON.replace(hour=7), []))
        self.assertFalse(tick.may_speak(settings(), NOON.replace(hour=22), []))
        self.assertFalse(tick.may_speak(settings(), NOON.replace(hour=17, minute=30), []))

    def test_muted_until_unmuted(self):
        self.assertFalse(tick.may_speak(settings(silenceUntil="9999-12-31T23:59"), NOON, []))

    def test_silenced_until_later(self):
        self.assertFalse(tick.may_speak(settings(silenceUntil="2026-11-26T13:00"), NOON, []))

    def test_silence_over(self):
        self.assertTrue(tick.may_speak(settings(silenceUntil="2026-11-26T11:00"), NOON, []))

    def test_quiet_in_a_meeting(self):
        self.assertFalse(tick.may_speak(settings(), NOON, MEETING))
        self.assertTrue(tick.may_speak(settings(quietInEvents=False), NOON, MEETING))

    def test_meeting_over(self):
        self.assertTrue(tick.may_speak(settings(), NOON.replace(hour=13), MEETING))


SEVEN = dt.datetime(2026, 11, 26, 7, 30)


class Morning(unittest.TestCase):
    def kinds(self, s, state, now, written):
        return [job[0] for job in tick.due_jobs(s, state, now, [], page_written=written)]

    def test_builds_the_page_after_the_set_time_when_it_is_missing(self):
        self.assertEqual(tick.due_jobs(settings(), {}, SEVEN, [], page_written=False),
                         [("morning", "/briefing", "sonnet")])
        self.assertEqual(self.kinds(settings(morningModel="opus", morningAt="07:45"), {}, SEVEN, False), [])

    def test_not_when_the_page_is_there_or_the_switch_is_off(self):
        self.assertEqual(self.kinds(settings(), {}, SEVEN, True), [])
        self.assertEqual(self.kinds(settings(morning=False), {}, SEVEN, False), [])
        self.assertEqual(self.kinds(settings(pausedOn="2026-11-26"), {}, SEVEN, False), [])

    def test_a_mac_that_slept_builds_it_on_waking(self):
        self.assertEqual(self.kinds(settings(), {}, NOON, False), ["morning", "check"])

    def test_tries_again_after_a_pause_and_gives_up_after_three(self):
        tried = lambda count, last: {"morning": {"day": "2026-11-26", "count": count, "last": last}}
        self.assertEqual(self.kinds(settings(), tried(1, "2026-11-26T07:20:00"), SEVEN, False), [])
        self.assertEqual(self.kinds(settings(), tried(1, "2026-11-26T07:20:00"), SEVEN.replace(minute=50), False),
                         ["morning"])
        self.assertEqual(self.kinds(settings(), tried(3, "2026-11-26T06:00:00"), SEVEN, False), [])
        # Yesterday's tries do not count.
        self.assertEqual(self.kinds(settings(), {"morning": {"day": "2026-11-25", "count": 3,
                                                             "last": "2026-11-25T09:00:00"}}, SEVEN, False),
                         ["morning"])

    def test_a_half_written_page_counts_once_it_has_gone_stale(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "2026-11-26.html"
            self.assertFalse(tick.page_done(page, SEVEN))
            page.write_text("<html><!-- S:urgent --></html>")
            at = dt.datetime.fromtimestamp(page.stat().st_mtime)
            # Being written right now: leave it alone.
            self.assertTrue(tick.page_done(page, at + dt.timedelta(minutes=2)))
            self.assertFalse(tick.page_done(page, at + dt.timedelta(minutes=11)))
            page.write_text("<html>whole</html>")
            self.assertTrue(tick.page_done(page, at + dt.timedelta(hours=1)))


class PageReady(unittest.TestCase):
    PAGE = ("<section><h2>Urgent actions</h2><ul><li data-key='a'>x</li><li data-key='b'>y</li></ul></section>"
            "<section><h2>Agenda</h2><ul><li class='row'>z</li></ul></section>")

    def test_counts_the_urgent_items_only(self):
        self.assertEqual(tick.page_ready_text(self.PAGE), "Morning page ready · 2 urgent items")
        self.assertEqual(tick.page_ready_text(self.PAGE.replace("<li data-key='b'>y</li>", "")),
                         "Morning page ready · 1 urgent item")
        self.assertEqual(tick.page_ready_text("<h2>Agenda</h2><ul><li>z</li></ul>"),
                         "Morning page ready · nothing urgent")

    def test_the_phone_hears_of_a_page_or_of_the_last_failed_try(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "2026-11-26.html"
            first = {"morning": {"day": "2026-11-26", "count": 1, "last": "2026-11-26T07:20:00"}}
            last = {"morning": {"day": "2026-11-26", "count": 3, "last": "2026-11-26T08:20:00"}}
            # No page and tries left: say nothing yet.
            self.assertIsNone(tick.morning_notice(settings(), first, page, SEVEN))
            self.assertIn("could not be built", tick.morning_notice(settings(), last, page, SEVEN))
            page.write_text(self.PAGE)
            self.assertEqual(tick.morning_notice(settings(), first, page, SEVEN), "Morning page ready · 2 urgent items")
            # A page still being written is not ready.
            page.write_text(self.PAGE + "<!-- S:low -->")
            self.assertIsNone(tick.morning_notice(settings(), first, page, dt.datetime.now()))


class Signin(unittest.TestCase):
    ENDS = {"loggedIn": True, "loginExpiresAt": "2026-12-23T21:48:45.684Z"}  # earliest: 20 December

    def on(self, month, day):
        return tick.signin_warning(self.ENDS, dt.datetime(2026, month, day, 9, 0))

    def test_quiet_until_ten_days_before_the_earliest_end(self):
        self.assertIsNone(self.on(11, 27))
        self.assertIsNone(self.on(12, 9))
        self.assertIsNone(self.on(12, 11))

    def test_warns_ten_five_two_and_one_days_before(self):
        self.assertIn("in 10 days at the earliest, on Sunday 20 December", self.on(12, 10))
        self.assertIn("in 5 days", self.on(12, 15))
        self.assertIn("in 2 days", self.on(12, 18))
        self.assertIn("tomorrow at the earliest", self.on(12, 19))
        self.assertIsNone(self.on(12, 16))

    def test_warns_every_day_once_it_may_have_ended(self):
        self.assertIn("any day now", self.on(12, 20))
        self.assertIn("any day now", self.on(12, 22))

    def test_signed_out_is_said_and_no_answer_is_not(self):
        self.assertIn("signed out", tick.signin_warning({"loggedIn": False}, NOON))
        self.assertIsNone(tick.signin_warning({}, NOON))
        self.assertIsNone(tick.signin_warning({"loggedIn": True}, NOON))

    def test_the_entry_shows_on_the_page_and_notifies(self):
        entry = tick.signin_entry("text", NOON)
        self.assertEqual((entry["time"], entry["key"], entry["notify"], entry["tag"]),
                         ("12:00", "topic:claude-sign-in", True, "HIGH"))


class Spoken(unittest.TestCase):
    def test_one_entry(self):
        self.assertEqual(tick.spoken([{"title": "MIT group · Stephane asks", "text": "About assays."}]),
                         "MIT group. Stephane asks. About assays.")

    def test_several_entries_are_counted(self):
        text = tick.spoken([{"title": "A"}, {"title": "B", "text": "b."}])
        self.assertEqual(text, "2 new things. A. B. b.")


class Notify(unittest.TestCase):
    def test_silent_entries_are_not_spoken(self):
        said = []
        quiet = settings(notifyMac=False, notifyPhone=False)
        record = lambda s, text: said.append(text)
        tick.notify(quiet, [{"title": "x", "notify": False}], NOON, [], speaker=record, mac=True)
        tick.notify(quiet, [{"title": "y", "notify": True}], NOON, [], speaker=record, mac=True)
        self.assertEqual(said, ["y."])

    def calls(self, mac):
        got = []
        tick.notify(settings(), [{"title": "y", "notify": True}], NOON, [], mac=mac,
                    speaker=lambda s, text: got.append(("say", text)),
                    banner=lambda title: got.append(("banner", title)),
                    pusher=lambda title: got.append(("phone", title)))
        return got

    def test_mac_gets_banner_voice_and_phone(self):
        self.assertEqual(self.calls(True), [("banner", "y"), ("phone", "y"), ("say", "y.")])

    def test_spark_only_tells_the_phone(self):
        self.assertEqual(self.calls(False), [("phone", "y")])


class Awake(unittest.TestCase):
    def test_spark_never_waits_for_a_wake(self):
        self.assertTrue(tick.awake(mac=False, probe=lambda: self.fail("probed")))

    def test_mac_asks_pmset(self):
        self.assertFalse(tick.awake(mac=True, probe=lambda: False))


class JobCommand(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(tick.job_command([], "/briefing", "sonnet", "claude")[:3], ["claude", "-p", "/briefing"])

    def test_behind_slurm(self):
        cmd = tick.job_command(["srun", "--quiet"], "/concierge-check", "haiku", "claude")
        self.assertEqual(cmd[:4], ["srun", "--quiet", "claude", "-p"])
        self.assertIn("--no-session-persistence", cmd)


if __name__ == "__main__":
    unittest.main()


class FullWake(unittest.TestCase):
    def test_awake(self):
        self.assertTrue(tick.full_wake("Current System Capabilities are: CPU Graphics Audio Network \nCurrent Power State: 4"))

    def test_dark_wake(self):
        self.assertFalse(tick.full_wake("Current System Capabilities are: CPU Network \nCurrent Power State: 4"))

    def test_unknown_output_does_not_block(self):
        self.assertTrue(tick.full_wake(""))


class RunUntil(unittest.TestCase):
    def test_returns_output(self):
        self.assertEqual(tick.run_until(["echo", "hi"], 60, poll=1), "hi\n")

    def test_killed_when_the_clock_jumps(self):
        # A clock that jumps an hour after the first read, as after a night asleep.
        times = iter([0.0] + [3600.0] * 100)
        with self.assertRaises(tick.subprocess.TimeoutExpired):
            tick.run_until(["sleep", "30"], 1200, clock=lambda: next(times), poll=0.2)


DIGEST = """# Biochem digest

**TL;DR**
- **Something** ([arXiv:1](https://arxiv.org/abs/1)).

**New papers / preprints**
- **When Ink Meets Pixel** (A. Bhat, [arXiv:2611.32446](https://arxiv.org/abs/2611.32446), November 2026). Long text.
- **Structural Metrics & Classification** (L. Garland, bioRxiv, [DOI: 10.64898/2026.11.24.768978](https://doi.org/10.64898/2026.11.24.768978)).
- **The Limits of Library Scaling** (Y. Liu, ChemRxiv, [DOI](https://doi.org/10.26434/chemrxiv.15012804/v1)).
- **A fourth** ([arXiv:9](https://arxiv.org/abs/9)).

**Tools & model releases**
- **Not a paper** ([x](https://example.org/x)).
"""

STOPPED_PAGE = """<section>
    <h2>Papers to read</h2>
    <p class="s">This section could not be written this morning.</p>
  </section>
  <footer>found.<br>The papers section was stopped by a safety filter.<br>Built</footer>"""


class FillPapers(unittest.TestCase):
    def test_first_three_new_papers(self):
        self.assertEqual(tick.digest_papers(DIGEST), [
            ("When Ink Meets Pixel", "https://arxiv.org/abs/2611.32446", None),
            ("Structural Metrics & Classification", "https://doi.org/10.64898/2026.11.24.768978", None),
            ("The Limits of Library Scaling", "https://doi.org/10.26434/chemrxiv.15012804/v1", None)])

    def test_fills_a_stopped_section(self):
        page = tick.fill_papers(STOPPED_PAGE, tick.digest_papers(DIGEST), "it lists the digest's titles")
        self.assertNotIn(tick.STOPPED, page)
        self.assertEqual(page.count("<li "), 3)
        self.assertIn('data-key="paper:2611.32446"', page)
        self.assertIn('data-key="paper:chemrxiv.15012804"', page)
        self.assertIn("Structural Metrics &amp; Classification", page)
        self.assertIn("lists the digest's titles", page)

    def test_leaves_a_written_section_alone(self):
        self.assertIsNone(tick.fill_papers("<h2>Papers to read</h2><ul><li>x</li></ul>",
                                           tick.digest_papers(DIGEST), "x"))

    def test_no_papers_in_digest(self):
        self.assertIsNone(tick.fill_papers(STOPPED_PAGE, tick.digest_papers("# empty"), "x"))

    def test_antigravity_answer_is_rebuilt_from_plain_text(self):
        answer = ('<li data-key="paper:arxiv:2611.32446"><span class="t"><a href="https://arxiv.org/abs/2611.32446">'
                  'When Ink &amp; Pixel</a></span><div class="s">Reads <b>edited</b> pages.<script>x</script></div></li>\n'
                  '<li><span class="t"><a href="https://doi.org/10.1/abc">Second</a></span><div class="s">Checks tables.</div></li>')
        papers = tick.agy_papers(answer)
        self.assertEqual(papers, [("When Ink & Pixel", "https://arxiv.org/abs/2611.32446", "Reads edited pages.x"),
                                  ("Second", "https://doi.org/10.1/abc", "Checks tables.")])
        page = tick.fill_papers(STOPPED_PAGE, papers, "Gemini wrote it through Antigravity")
        self.assertIn('data-key="paper:2611.32446"', page)
        self.assertIn('<div class="s">Reads edited pages.x</div>', page)
        self.assertNotIn("<b>", page)
        self.assertIn("so Gemini wrote it through Antigravity", page)

    def test_unusable_antigravity_answer(self):
        self.assertEqual(tick.agy_papers("Sorry, I cannot help."), [])


MIT_STOPPED = """<section>
    <h2>Yesterday in the MIT group</h2>
    <p class="s">This section could not be written this morning.</p>
  </section>
  <footer>x<br>The MIT group section was stopped by a safety filter.<br>Built</footer>"""


class FillMit(unittest.TestCase):
    def test_keeps_only_plain_structure(self):
        dirty = ('<h3 onclick="x()">Morning</h3><ul class="evil"><li>Scores <b>rose</b> & held'
                 '<a href="https://x.example">link</a></li></ul><script>alert(1)</script>'
                 '<table><tr><th>Model</th></tr><tr><td>0.59</td></tr></table>')
        self.assertEqual(tick.clean_html(dirty),
                         '<h3>Morning</h3><ul class="plain"><li>Scores <b>rose</b> &amp; heldlink</li></ul>'
                         '<table><tr><th>Model</th></tr><tr><td>0.59</td></tr></table>')

    def test_fills_a_stopped_mit_section(self):
        page = tick.fill_section(MIT_STOPPED, tick.MIT_GONE, "<h3>Morning</h3>", "MIT group",
                                 "Gemini wrote it through Antigravity")
        self.assertIn("<h2>Yesterday in the MIT group</h2>\n    <h3>Morning</h3>", page)
        self.assertNotIn(tick.STOPPED, page)
        self.assertIn("MIT group section was stopped by a safety filter, so Gemini wrote it", page)

    def test_empty_answer_leaves_the_page(self):
        self.assertIsNone(tick.fill_section(MIT_STOPPED, tick.MIT_GONE, "", "MIT group", "x"))

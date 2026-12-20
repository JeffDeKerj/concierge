"""Tests for Scripts/host.py: python3 -I -m unittest discover Tests/python"""
import datetime as dt
import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("host", Path(__file__).resolve().parents[2] / "Scripts/host.py")
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

NOW = dt.datetime(2026, 12, 20, 9, 0)
HOME = Path("/home/x")
NOTHING = dict(is_dir=lambda p: False, is_file=lambda p: False, which=lambda n: None)


def info(platform, env=None, **kw):
    return host.host_info(platform, HOME, env or {}, NOW, **{**NOTHING, **kw}, root=Path("/p"))


class HostInfo(unittest.TestCase):
    def test_mac_keeps_its_sources_even_when_unreadable(self):
        i = info("darwin")
        self.assertEqual(i["host"], "mac")
        self.assertTrue(i["whatsapp"])
        self.assertEqual(i["digests"], "/home/x/obsidian/Biochem Data Extraction/digests")
        self.assertEqual(i["nightly"], "/home/x/mnt/mit_dgx/" + host.NIGHTLY)
        self.assertIsNone(i["chrome"])

    def test_spark_leaves_out_what_it_lacks(self):
        i = info("linux")
        self.assertEqual(i["host"], "spark")
        self.assertFalse(i["whatsapp"])
        self.assertIsNone(i["digests"])
        self.assertIsNone(i["newsDigests"])
        self.assertIsNone(i["newsScript"])
        self.assertEqual(i["nightly"], "/home/x/" + host.NIGHTLY)

    def test_spark_uses_a_source_that_is_there(self):
        i = info("linux", is_dir=lambda p: "obsidian/News" in str(p), which=lambda n: "/usr/bin/" + n)
        self.assertEqual(i["newsDigests"], "/home/x/obsidian/News/digests")
        self.assertEqual(i["chrome"], "/usr/bin/google-chrome")

    def test_env_overrides(self):
        i = info("linux", {"CONCIERGE_WHATSAPP": "1", "CONCIERGE_RUNNER": "1",
                           "CONCIERGE_DIGESTS": "/d", "CONCIERGE_CHROME": "/c"},
                 is_dir=lambda p: str(p) == "/d")
        self.assertTrue(i["whatsapp"] and i["runner"])
        self.assertEqual((i["digests"], i["chrome"]), ("/d", "/c"))

    def test_the_mac_runs_by_default_spark_does_not(self):
        self.assertTrue(info("darwin")["runner"])
        self.assertFalse(info("linux")["runner"])
        self.assertFalse(info("darwin", {"CONCIERGE_RUNNER": "0"})["runner"])
        self.assertTrue(info("linux", {"CONCIERGE_RUNNER": "1"})["runner"])

    def test_dates(self):
        i = info("linux")
        self.assertEqual((i["today"], i["yesterday"], i["twoDaysAgo"]),
                         ("2026-12-20", "2026-12-19", "2026-12-18"))
        self.assertEqual(i["yesterdayStartUnix"], int(dt.datetime(2026, 12, 19).timestamp()))
        self.assertEqual(i["briefings"], "/p/briefings")


class ReadEnv(unittest.TestCase):
    def test_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("# note\n\nCONCIERGE_RUNNER=1\nexport A='b c'\nBAD\n")
            self.assertEqual(host.read_env(p), {"CONCIERGE_RUNNER": "1", "A": "b c"})

    def test_missing(self):
        self.assertEqual(host.read_env(Path("/nonexistent/.env")), {})


if __name__ == "__main__":
    unittest.main()

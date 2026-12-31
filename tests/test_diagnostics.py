"""Unit tests for connectivity diagnostics probes."""

from __future__ import annotations

import unittest

from tests.fakes import FakeRunner
from vpn_deck.diagnostics import DEFAULT_TARGETS, Diagnostics
from vpn_deck.runner import RC_TIMEOUT, CommandResult


class DiagnosticsTest(unittest.TestCase):
    def test_empty_stdout_or_nonzero_rc_is_not_ok(self):
        # Regression: previously empty stdout fell back to code="0", which satisfied `code != "000"` -> ok=True!
        runner = FakeRunner().on("curl", rc=6, stdout="", stderr="curl: (6) Could not resolve host")
        diag = Diagnostics(runner=runner)
        res = diag.check([{"name": "YouTube", "kind": "http", "url": "https://www.youtube.com/generate_204"}])
        self.assertFalse(res[0]["ok"])
        self.assertIn("Could not resolve host", res[0]["detail"])

    def test_http_5xx_and_403_and_timeout_after_headers_are_not_ok(self):
        for name, result in (
            ("502", CommandResult(0, "502 0.120", "")),
            ("403", CommandResult(0, "403 0.080", "")),
            ("451", CommandResult(0, "451 0.080", "")),
            ("timeout_mid_body", CommandResult(28, "200 6.000", "Operation timed out")),
            ("proc_timeout", CommandResult(RC_TIMEOUT, "", "timeout")),
        ):
            with self.subTest(case=name):
                runner = FakeRunner({("curl",): result})
                res = Diagnostics(runner=runner).check([{"name": "Site", "kind": "http", "url": "https://example.test"}])
                self.assertFalse(res[0]["ok"], res[0])

    def test_http_200_and_204_report_ok_with_ms_latency(self):
        runner = FakeRunner().on("curl", rc=0, stdout="204 0.048")
        res = Diagnostics(runner=runner).check([{"name": "YouTube", "kind": "http", "url": "https://www.youtube.com/generate_204"}])
        self.assertTrue(res[0]["ok"])
        self.assertEqual(res[0]["latency_ms"], 48.0)
        self.assertIn("48 мс", res[0]["detail"])
        argv = runner.calls[0]
        self.assertIn("-4", argv)
        self.assertIn("--", argv)
        self.assertIn("%{time_starttransfer}", " ".join(argv))

    def test_trace_reports_country_and_latency(self):
        runner = FakeRunner().on("curl", rc=0, stdout="ip=1.2.3.4\nloc=NL\n0.065")
        res = Diagnostics(runner=runner).check([{"name": "Cloudflare", "kind": "trace", "url": "https://cloudflare.com/cdn-cgi/trace"}])
        self.assertTrue(res[0]["ok"])
        self.assertIn("NL", res[0]["detail"])
        self.assertIn("65 мс", res[0]["detail"])

    def test_default_targets_avoid_icmp_ping_and_heavy_pages(self):
        kinds = [t["kind"] for t in DEFAULT_TARGETS]
        urls = [t.get("url", "") for t in DEFAULT_TARGETS]
        self.assertNotIn("ping", kinds)
        self.assertTrue(any("youtube.com/generate_204" in u for u in urls))

    def test_empty_targets_and_missing_fields_handled_cleanly(self):
        diag = Diagnostics(runner=FakeRunner())
        self.assertEqual(diag.check([]), [])
        bad = diag.check([{"name": "NoUrl", "kind": "http"}, {"name": "NoHost", "kind": "ping"}])
        self.assertEqual(len(bad), 2)
        self.assertFalse(bad[0]["ok"])
        self.assertFalse(bad[1]["ok"])


if __name__ == "__main__":
    unittest.main()

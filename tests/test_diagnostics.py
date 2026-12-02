import unittest

from diagnostics import app_groups, network_counters, process_delta


class DiagnosticsTests(unittest.TestCase):
    def test_browser_helpers_are_grouped_by_outer_bundle(self):
        rows = [
            {"path": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "rss": 200, "cpu": 5, "uid": 501},
            {"path": "/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Helper.app/Contents/MacOS/Helper", "rss": 300, "cpu": 10, "uid": 501},
        ]
        self.assertEqual(app_groups(rows, 501)[0], {
            "name": "Google Chrome", "rss": 500, "cpu": 15, "count": 2, "browser": True,
        })

    def test_reused_pid_does_not_inherit_cpu_time(self):
        before = "21 501 Mon Nov 30 15:20:00 2026 100 0:02.00 /bin/old"
        after = "21 501 Mon Nov 30 15:21:00 2026 300 0:03.00 /bin/new"
        self.assertIsNone(process_delta(before, after, 2)[0]["cpu"])

    def test_network_excludes_address_rows_and_virtual_interfaces(self):
        value = """Name Mtu Network Address Ipkts Ierrs Ibytes Opkts Oerrs Obytes Coll
en0 1500 <Link#1> xx 2 0 100 3 0 200 0
en0 1500 192.0 192.0.2.1 2 - 100 3 - 200 -
utun0 1500 <Link#2> 2 0 100 3 0 200 0
"""
        self.assertEqual(network_counters(value), {"en0": (100, 200)})

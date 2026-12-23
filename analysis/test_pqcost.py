"""Hand-calculated fixtures for pqcost. Run: python3 -m unittest discover -s analysis"""
import os
import tempfile
import unittest

import pqcost as pc


class Formulas(unittest.TestCase):
    def test_usd_per_million(self):
        # c7g.2xlarge at $0.29/h doing 900,000 ops/s: 0.29 * 1e6 / (3600 * 9e5) = 0.29 / 3240 = 8.950617e-5
        self.assertAlmostEqual(pc.usd_per_million(0.29, 900_000), 0.29 / 3240, places=12)
        # 1 op/s at $3.60/h costs exactly $1000 per million
        self.assertAlmostEqual(pc.usd_per_million(3.60, 1), 1000.0)
        with self.assertRaises(ValueError):
            pc.usd_per_million(1, 0)

    def test_hybrid_overhead(self):
        self.assertAlmostEqual(pc.hybrid_overhead_pct(1.25, 1.00), 25.0)
        self.assertAlmostEqual(pc.hybrid_overhead_pct(0.90, 1.00), -10.0)

    def test_server_count(self):
        # 10,000/s demand, 7,000/s qualifying, 0.7 headroom -> 10000/4900 = 2.04 -> 3
        self.assertEqual(pc.server_count(10_000, 7_000), 3)
        # exact fit must not round up: 4900/(0.7*7000) = 1.0 -> 1
        self.assertEqual(pc.server_count(4_900, 7_000), 1)
        self.assertEqual(pc.server_count(1_000, 10_000, headroom=1.0), 1)

    def test_monthly(self):
        # 3 x $0.357 x 730 = $781.83
        self.assertAlmostEqual(pc.monthly_compute_usd(3, 0.357), 781.83, places=2)


class Replicates(unittest.TestCase):
    def test_host_median(self):
        self.assertEqual(pc.host_median([5, 1, 3, 2, 4]), 3)

    def test_ratios_only_common_cohorts(self):
        a = {"c1": 1.0, "c2": 2.0, "c3": 3.0}
        b = {"c1": 2.0, "c2": 2.0, "c4": 9.0}
        self.assertEqual(pc.within_cohort_ratios(a, b), [0.5, 1.0])

    def test_ranking_rule(self):
        self.assertEqual(pc.ranking([0.90, 0.92, 0.95, 0.91, 1.02]), "A")         # 4/5 wins, median 0.92
        self.assertEqual(pc.ranking([1.10, 1.08, 1.05, 1.20, 0.99]), "B")
        self.assertEqual(pc.ranking([0.99, 0.98, 0.99, 0.985, 1.1]), "inconclusive")  # wins but effect < 3%
        self.assertEqual(pc.ranking([0.90, 0.90, 0.90, 1.10, 1.10]), "inconclusive")  # only 3 wins
        self.assertEqual(pc.ranking([0.5, 0.5, 0.5]), "inconclusive")                 # too few cohorts


class Tls(unittest.TestCase):
    def test_qualifying_load(self):
        pts = [dict(rate=4000, passes=True), dict(rate=5000, passes=True, client_limited=True),
               dict(rate=4500, passes=True), dict(rate=5500, passes=False)]
        self.assertEqual(pc.qualifying_load(pts), 4500)                         # 5000 was client-limited
        self.assertEqual(pc.qualifying_load(pts, exclude_limited=False), 5000)
        self.assertIsNone(pc.qualifying_load([dict(rate=1000, passes=False)]))  # protocol: no qualifying load


class Loading(unittest.TestCase):
    def test_host_cells_excludes_failed(self):
        hdr = ("run_id,timestamp_utc,host,lib,lib_version,fastpq_target,op,mode,workers,cpus,window,window_s,successes,"
               "failures,ops_per_s,cpu_user_pct,cpu_sys_pct,cpu_steal_pct,mhz_avg,p50_ns,p90_ns,p99_ns,p999_ns,max_ns,"
               "check_failures,peak_rss_kb,seed,pool\n")
        def row(run, lib, w, rate, fail=0, chk=0):
            return f"{run},t,h,{lib},v,,mlkem768-decaps,throughput,{w},0,1,20,1,{fail},{rate},,,,,,,,,,{chk},1,1,64\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.csv")
            with open(p, "w") as f:
                f.write(hdr)
                for r in (100, 300, 200):
                    f.write(row("c1", "fastpq", 8, r))
                f.write(row("c1", "openssl", 8, 50, chk=1))
            cells = pc.host_cells(pc.load_windows([p]))
        self.assertEqual(cells, {("c1", "fastpq", "mlkem768-decaps", 8): 200})


if __name__ == "__main__":
    unittest.main()

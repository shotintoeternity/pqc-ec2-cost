#!/usr/bin/env python3
"""Main-study report (protocol v1 §3, v1.1 item 9): cost per operation by family and library, the pre-registered
ranking rule, library ratios, and between-host variation. Standard library only.

  python3 -I analysis/study_report.py [--cohorts c1 c2 c3 c4 c5] [--workers 8]

Costs use On-Demand prices from infra/prices.json (v1.1 item 21), whatever market the hosts ran on.
"""
import argparse
import glob
import itertools
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pqcost as pc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAMS = ("c7g", "c7a", "c7i")
LIBS = ("fastpq", "openssl")
PRIMARY = "mlkem768-decaps"
OPS = ["mlkem768-decaps", "mlkem768-encaps", "mlkem768-keygen", "mlkem768-decaps-prepared",
       "mlkem768-encaps-prepared", "mlkem768-keygen-decaps", "mldsa65-keygen", "mldsa65-sign",
       "mldsa65-sign-prepared", "mldsa65-verify", "sha3-256-64", "sha3-256-4096"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cohorts", nargs="+", default=["c1", "c2", "c3", "c4", "c5"])
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    prices = json.load(open(os.path.join(ROOT, "infra", "prices.json")))["usd_per_hour"]

    present = [c for c in a.cohorts if len(glob.glob(os.path.join(ROOT, "data", "raw", c, f"{c}-*-primitives.csv"))) == 3]
    paths = [p for c in present for p in glob.glob(os.path.join(ROOT, "data", "raw", c, f"{c}-*-primitives.csv"))]
    cells = pc.host_cells(pc.load_windows(paths))

    # cost[(lib, op, fam)][cohort] = USD per million operations
    cost = {}
    for (run_id, lib, op, w), rate in cells.items():
        if w != a.workers:
            continue
        coh, fam = run_id.split("-")
        cost.setdefault((lib, op, fam), {})[coh] = pc.usd_per_million(prices[f"{fam}.2xlarge"], rate)

    print(f"# Main-study report: cohorts {', '.join(present)} ({len(present)}), {a.workers} workers, On-Demand prices\n")
    if len(present) < 5:
        print(f"**Only {len(present)} of 5 cohorts present: the ranking rule needs 4 wins, so results are provisional.**\n")

    print("## Cost per billion operations (median over cohorts; range in brackets)\n")
    print("| operation | library | " + " | ".join(FAMS) + " | cheapest |")
    print("|---|---|" + "---|" * len(FAMS) + "---|")
    for op in OPS:
        for lib in LIBS:
            meds = {}
            row = []
            for f in FAMS:
                v = [x * 1000 for x in cost.get((lib, op, f), {}).values()]
                if not v:
                    row.append("–"); continue
                meds[f] = statistics.median(v)
                row.append(f"${meds[f]:.3f} [{min(v):.3f}–{max(v):.3f}]")
            best = min(meds, key=meds.get) if meds else "–"
            print(f"| {op} | {lib} | " + " | ".join(row) + f" | {best} |")

    print("\n## Pre-registered ranking rule (A ahead of B: cheaper in ≥4 cohorts and median ratio >3% from 1)\n")
    print("| operation | library | pair | ratios A/B per cohort | median | wins A–B | verdict |")
    print("|---|---|---|---|---|---|---|")
    for op in OPS:
        for lib in LIBS:
            for fa, fb in itertools.combinations(FAMS, 2):
                r = pc.within_cohort_ratios(cost.get((lib, op, fa), {}), cost.get((lib, op, fb), {}))
                if not r:
                    continue
                v = pc.ranking(r)
                verdict = {"A": f"**{fa}** ahead", "B": f"**{fb}** ahead"}.get(v, "inconclusive")
                wins = f"{sum(x < 1 for x in r)}–{sum(x > 1 for x in r)}"
                print(f"| {op} | {lib} | {fa}/{fb} | {' '.join(f'{x:.2f}' for x in r)} | {statistics.median(r):.3f} | {wins} | {verdict} |")

    print("\n## Library effect: OpenSSL cost / fastpq cost, per family (median over cohorts)\n")
    print("| operation | " + " | ".join(FAMS) + " |")
    print("|---|" + "---|" * len(FAMS))
    for op in OPS:
        row = []
        for f in FAMS:
            r = pc.within_cohort_ratios(cost.get(("openssl", op, f), {}), cost.get(("fastpq", op, f), {}))
            row.append(f"{statistics.median(r):.1f}×" if r else "–")
        print(f"| {op} | " + " | ".join(row) + " |")

    print("\n## Between-host variation (coefficient of variation of cost across cohorts)\n")
    print("| family | library | median CV over operations | max CV (operation) |")
    print("|---|---|---|---|")
    for f in FAMS:
        for lib in LIBS:
            cvs = {}
            for op in OPS:
                v = list(cost.get((lib, op, f), {}).values())
                if len(v) >= 2:
                    cvs[op] = statistics.pstdev(v) / statistics.mean(v)
            if cvs:
                mx = max(cvs, key=cvs.get)
                print(f"| {f} | {lib} | {statistics.median(cvs.values())*100:.1f}% | {cvs[mx]*100:.1f}% ({mx}) |")

    print("\n## Primary endpoint: ML-KEM-768 decaps from an encoded key\n")
    for lib in LIBS:
        meds = {f: statistics.median(cost[(lib, PRIMARY, f)].values()) for f in FAMS if (lib, PRIMARY, f) in cost}
        order = sorted(meds, key=meds.get)
        print(f"- {lib}: " + " < ".join(f"{f} (${meds[f]*1000:.3f}/10⁹)" for f in order))
    for lib in LIBS:
        rate = 10_000 * 730 * 3600 / 1e6  # 10k ops/s for a month, in millions
        meds = {f: statistics.median(cost[(lib, PRIMARY, f)].values()) for f in FAMS if (lib, PRIMARY, f) in cost}
        f = min(meds, key=meds.get)
        print(f"- 10,000 decaps/s for a month on the cheapest family ({lib}, {f}): about ${meds[f]*rate:.2f} of compute")


if __name__ == "__main__":
    main()

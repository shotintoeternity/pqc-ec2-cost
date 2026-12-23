#!/usr/bin/env python3
"""Pilot go/no-go report (protocol v1 step 5 + v1.1 item 8). Standard library only.

  python3 -I analysis/pilot_gate.py --cohort pilot

Checks, per pilot host:
  1. every throughput/latency cell exists and has zero failed calls and zero correctness failures;
  2. fastpq chose the expected code path (c7g: sha3, c7a: zen, c7i: avx512);
  3. 1-worker fastpq times are within +-15% of upstream warm.tsv for the same core (ML-DSA sign/verify: -15%..+25%,
     v1.1 item 22), or need an explanation;
  4. the matrix fitted its time window (from the run_matrix log).
Exit 0 if every check passes, 1 otherwise.
"""
import argparse
import csv
import glob
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = {"c7g": "Neoverse V1", "c7a": "Zen 4", "c7i": "Sapphire Rapids"}
TARGET = {"c7g": "sha3", "c7a": "zen", "c7i": "avx512"}
WARM_OP = {
    "mlkem768-keygen": ("ML-KEM-768", "keygen"), "mlkem768-encaps": ("ML-KEM-768", "encaps"),
    "mlkem768-decaps": ("ML-KEM-768", "decaps"),
    "mlkem768-encaps-prepared": ("ML-KEM-768", "encaps, precomputed key"),
    "mlkem768-decaps-prepared": ("ML-KEM-768", "decaps, precomputed key"),
    "mlkem768-keygen-decaps": ("ML-KEM-768", "keygen and decaps"),
    "mldsa65-keygen": ("ML-DSA-65", "keygen"), "mldsa65-sign": ("ML-DSA-65", "sign"),
    "mldsa65-sign-prepared": ("ML-DSA-65", "sign, precomputed key"), "mldsa65-verify": ("ML-DSA-65", "verify"),
}
TOLERANCE = 0.15
# Protocol v1.1 item 22: our ML-DSA messages are 1 KiB (protocol v1), upstream's are 32 bytes, and signing attempts
# depend on the input set. These ops get a wider, one-sided bound and are marked as an explained departure.
EXPLAINED = {"mldsa65-sign", "mldsa65-sign-prepared", "mldsa65-verify"}
EXPLAINED_BOUNDS = (-0.15, 0.25)
EXPECTED_CELLS = 12 * 2 * 3 + 12 * 2  # throughput + latency


def warm_table():
    p = glob.glob(os.path.join(ROOT, "third_party", "crypto-notes", "notes", "000003-*", "bench", "results", "warm.tsv"))
    if not p:
        sys.exit("warm.tsv not found: run build/fetch.sh")
    t = {}
    with open(p[0]) as f:
        for r in csv.DictReader(f, delimiter="\t"):
            t[(r["cpu"], r["algorithm"], r["operation"])] = float(r["us"])
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cohort", default="pilot")
    a = ap.parse_args()
    raw = os.path.join(ROOT, "data", "raw", a.cohort)
    warm = warm_table()
    ok_all = True
    for path in sorted(glob.glob(os.path.join(raw, "*-primitives.csv"))):
        run_id = os.path.basename(path)[: -len("-primitives.csv")]
        fam = run_id.split("-")[-1]
        print(f"== {run_id} ({CORE.get(fam, '?')})")
        rows = list(csv.DictReader(open(path)))
        cells = defaultdict(list)
        bad = set()
        targets = set()
        for r in rows:
            key = (r["lib"], r["op"], int(r["workers"]), r["mode"])
            cells[key].append(float(r["ops_per_s"]))
            if int(r["failures"]) or int(r["check_failures"]):
                bad.add(key)
            if r["lib"] == "fastpq":
                targets.add(r["fastpq_target"])
        c1 = len(cells) == EXPECTED_CELLS and not bad
        print(f"  [{'PASS' if c1 else 'FAIL'}] cells {len(cells)}/{EXPECTED_CELLS}, with failures: {sorted(bad) or 'none'}")
        c2 = targets == {TARGET.get(fam)}
        print(f"  [{'PASS' if c2 else 'FAIL'}] fastpq target {sorted(targets)} (expected {TARGET.get(fam)})")
        c3 = True
        for op, (alg, wop) in WARM_OP.items():
            v = cells.get(("fastpq", op, 1, "throughput"))
            ref = warm.get((CORE.get(fam), alg, wop))
            if not v or ref is None:
                print(f"  [ -- ] {op:26s} no data or no upstream reference")
                continue
            ours = 1e6 / statistics.median(v)
            dev = ours / ref - 1
            if op in EXPLAINED:
                within = EXPLAINED_BOUNDS[0] <= dev <= EXPLAINED_BOUNDS[1]
                label = "PASS*" if within else "CHECK"
            else:
                within = abs(dev) <= TOLERANCE
                label = "PASS" if within else "CHECK"
            c3 &= within
            print(f"  [{label}] {op:26s} ours {ours:7.2f} us  upstream {ref:7.2f} us  {dev:+6.1%}")
        logp = path + ".log.jsonl"
        c4 = False
        if os.path.exists(logp):
            ev = [json.loads(l) for l in open(logp)]
            t = [datetime.strptime(e["t"], "%Y-%m-%dT%H:%M:%SZ") for e in ev if e["event"] in ("plan", "done")]
            if len(t) == 2:
                mins = (t[1] - t[0]).total_seconds() / 60
                c4 = mins <= 180
                print(f"  [{'PASS' if c4 else 'FAIL'}] matrix took {mins:.0f} min (allocation 180 incl. setup)")
        if not c4 and not os.path.exists(logp):
            print("  [FAIL] no run_matrix log")
        ok_all &= c1 and c2 and c3 and c4
    for path in sorted(glob.glob(os.path.join(raw, "*-tls-probe.json"))):
        d = json.load(open(path))
        print(f"== {os.path.basename(path)}")
        for g, v in d.items():
            print(f"  {g:16s} knee {v['knee']:>8.0f}/s  client_limited_seen={v['client_limited_seen']}  "
                  f"grid {v['suggested_loads']}")
    print("\n* explained departure (v1.1 item 22): 1 KiB messages vs upstream's 32 B; bound -15%..+25%")
    print("\nGO" if ok_all else "\nNO-GO (or explain each CHECK before collecting main data)")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())

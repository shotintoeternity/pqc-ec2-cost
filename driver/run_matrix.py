#!/usr/bin/env python3
"""Run the primitive matrix on one host (protocol v1.1, Week 2 "Primitive runs").

Throughput: 12 operations x 2 libraries x {1,4,8} workers, each 10 s warmup + 5 x 20 s windows (132 min).
Latency:    12 operations x 2 libraries x 1 worker, separate instrumented runs (2 s + 3 x 10 s, ~13 min).
Cell order is shuffled with a recorded seed (protocol: randomize workload order within hosts). The *inputs* are the
same in every cell: pqbench's default input seed is fixed and is not varied here (protocol v1.1 item 14).
A correctness failure stops the run (exit code 3 from pqbench); the plan and progress are logged as JSON lines.

Standard library only. Usage:
  run_matrix.py --run-id c1-c7g --out data/raw/c1-c7g.csv [--seed N] [--dry-run] [--quick]
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OPS = ["mlkem768-keygen", "mlkem768-encaps", "mlkem768-decaps",
       "mlkem768-encaps-prepared", "mlkem768-decaps-prepared", "mlkem768-keygen-decaps",
       "mldsa65-keygen", "mldsa65-sign", "mldsa65-sign-prepared", "mldsa65-verify",
       "sha3-256-64", "sha3-256-4096"]
LIBS = ["fastpq", "openssl"]
WORKERS = [1, 4, 8]


def plan(seed, quick=False):
    t = dict(warmup=10, windows=5, window=20)
    lat = dict(warmup=2, windows=3, window=10)
    if quick:  # local smoke test of the orchestration only
        t = dict(warmup=0.2, windows=2, window=0.3)
        lat = dict(warmup=0.2, windows=1, window=0.3)
    cells = [dict(lib=l, op=o, workers=w, mode="throughput", **t) for l in LIBS for o in OPS for w in WORKERS]
    cells += [dict(lib=l, op=o, workers=1, mode="latency", **lat) for l in LIBS for o in OPS]
    rng = random.Random(seed)
    rng.shuffle(cells)
    return cells


def seconds(cells):
    return sum(c["warmup"] + c["windows"] * c["window"] for c in cells)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=None, help="shuffle seed (default: from time, recorded)")
    ap.add_argument("--bin", default=os.path.join(ROOT, "out", "driver", "pqbench"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    seed = a.seed if a.seed is not None else int(time.time())
    cells = plan(seed, a.quick)
    log = open(os.devnull if a.dry_run else a.out + ".log.jsonl", "a")

    def note(**kw):
        kw["t"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        log.write(json.dumps(kw) + "\n")
        log.flush()

    note(event="plan", run_id=a.run_id, seed=seed, cells=len(cells), est_seconds=seconds(cells))
    print(f"{len(cells)} cells, seed {seed}, about {seconds(cells) / 60:.0f} min of measurement", file=sys.stderr)
    if a.dry_run:
        for c in cells:
            print(json.dumps(c))
        return 0
    for i, c in enumerate(cells):
        cmd = [a.bin, "--lib", c["lib"], "--op", c["op"], "--workers", str(c["workers"]),
               "--warmup", str(c["warmup"]), "--windows", str(c["windows"]), "--window", str(c["window"]),
               "--run-id", a.run_id, "--out", a.out]
        if c["mode"] == "latency":
            cmd.append("--latency")
        note(event="start", i=i, **c)
        r = subprocess.run(cmd, capture_output=True, text=True)
        note(event="end", i=i, rc=r.returncode, stderr=r.stderr[-2000:])
        if r.returncode != 0:
            print(f"cell {i} {c} failed rc={r.returncode}\n{r.stderr}", file=sys.stderr)
            return r.returncode
    note(event="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())

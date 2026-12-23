#!/usr/bin/env python3
"""Run TLS handshake sweeps from a client host against one server host (protocol v1.1, TLS runs).

Main mode:  for each group (order shuffled by --seed): the frozen grid of offered loads in ascending order, then
            refinement: --refine bisection steps between the highest passing and the lowest failing load (or, if no
            grid load failed, up to --refine steps of +10% until one fails). Each point is 10 s warmup + 3 x 30 s windows
            of `tlsbench client`, appended to --out. The qualifying load (highest passing point) and per-point flags go
            to --summary. Before any load, one `tlsbench check` per group confirms the negotiated group (exit 4).
Probe mode: pilot only. Doubles the offered load from --probe-start until a point fails the target, then bisects
            three times; prints JSON with the knee and the grid to freeze: 60/75/85/95/105% of the knee, dense near the
            knee so that the qualifying load is not quantized to coarse steps.

A point "passes" when p99 <= 10 ms and failure rate <= 0.1% in every window (the illustrative same-AZ target). A point
is flagged client-limited when client CPU (user + sys) exceeds 85% or the p99 start lag exceeds 1 ms, and
network-limited when an ENA allowance counter (`ethtool -S`: pps, bandwidth, conntrack, link-local) rose on the client
during it. Server-side counters are logged by driver/host/ena_sampler.sh and joined in analysis by the point times
recorded in --summary. Flagged points must be repeated with more capacity or reported as limited.
Standard library only.
"""
import argparse
import csv
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GROUPS = ["X25519", "X25519MLKEM768"]
P99_LIMIT_NS = 10_000_000
FAIL_LIMIT = 0.001
CLIENT_CPU_LIMIT = 85.0
LAG_LIMIT_NS = 1_000_000


def tlsbench():
    return os.path.join(ROOT, "out", "driver", "tlsbench")


def port_for(group, base):
    return base + GROUPS.index(group)


def check(ip, base):
    for g in GROUPS:
        r = subprocess.run([tlsbench(), "check", "--host", ip, "--port", str(port_for(g, base)), "--group", g],
                           capture_output=True, text=True)
        print(f"check {g}: rc={r.returncode} {r.stdout.strip()} {r.stderr.strip()[-300:]}", file=sys.stderr)
        if r.returncode != 0:
            sys.exit(4)


def run_point(ip, base, group, rate, out, run_id, warmup, windows, window):
    before = 0
    if os.path.exists(out):
        with open(out) as f:
            before = sum(1 for _ in f)
    cmd = [tlsbench(), "client", "--host", ip, "--port", str(port_for(group, base)), "--group", group,
           "--rate", str(rate), "--warmup", str(warmup), "--windows", str(windows), "--window", str(window),
           "--run-id", run_id, "--out", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in (0,):
        print(r.stderr[-1000:], file=sys.stderr)
    with open(out) as f:
        rows = list(csv.DictReader(f))
    new = rows[max(0, before - 1):]  # header counted in `before` when the file existed
    return new, r.returncode


def iface():
    try:
        out = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True).stdout.split()
        return out[out.index("dev") + 1]
    except (OSError, ValueError, IndexError):
        return None


def ena_counters(dev):
    """ENA allowance counters from `ethtool -S` (None where unavailable, e.g. off EC2)."""
    if not dev:
        return None
    try:
        out = subprocess.run(["ethtool", "-S", dev], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    c = {}
    for line in out.splitlines():
        k, _, v = line.strip().partition(":")
        if "allowance" in k:
            try:
                c[k.strip()] = int(v)
            except ValueError:
                pass
    return c or None


def ena_delta(a, b):
    if a is None or b is None:
        return None
    return {k: b[k] - a.get(k, 0) for k in b if k.endswith("exceeded")}


def judge(rows):
    passes = all(int(r["p99_ns"]) <= P99_LIMIT_NS and float(r["failure_rate"]) <= FAIL_LIMIT for r in rows)
    cpu = max(float(r["client_cpu_user_pct"]) + float(r["client_cpu_sys_pct"]) for r in rows)
    lag = max(int(r["lag_p99_ns"]) for r in rows)
    limited = cpu > CLIENT_CPU_LIMIT or lag > LAG_LIMIT_NS
    return passes, limited, cpu, lag


def note(**kw):
    print(json.dumps(kw), file=sys.stderr, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server-ip", required=True)
    ap.add_argument("--port", type=int, default=4433, help="X25519 port; X25519MLKEM768 uses port + 1")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--loads", help='JSON {"X25519": [r1..r5], "X25519MLKEM768": [...]}')
    ap.add_argument("--summary", help="JSON summary: qualifying load per group and per-point flags")
    ap.add_argument("--refine", type=int, default=3, help="refinement points per group after the grid")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--probe-start", type=float, default=1000)
    ap.add_argument("--probe-max", type=float, default=400000)
    ap.add_argument("--probe-warmup", type=float, default=3)
    ap.add_argument("--probe-window", type=float, default=7)
    ap.add_argument("--warmup", type=float, default=10)
    ap.add_argument("--windows", type=int, default=3)
    ap.add_argument("--window", type=float, default=30)
    a = ap.parse_args()
    check(a.server_ip, a.port)
    groups = GROUPS[:]
    random.Random(a.seed).shuffle(groups)

    if a.probe:
        result = {}
        for g in groups:
            def trial(rate):
                rows, _ = run_point(a.server_ip, a.port, g, rate, a.out, a.run_id, a.probe_warmup, 1, a.probe_window)
                ok, limited, cpu, lag = judge(rows)
                note(probe=g, rate=rate, passes=ok, client_limited=limited, client_cpu=cpu, lag_p99_ns=lag,
                     p99_ns=int(rows[-1]["p99_ns"]))
                return ok, limited
            lo, hi, rate, any_limited = 0.0, None, a.probe_start, False
            while rate <= a.probe_max:
                ok, limited = trial(rate)
                any_limited |= limited
                if not ok:
                    hi = rate
                    break
                lo, rate = rate, rate * 2
            if hi is not None and lo > 0:
                for _ in range(3):
                    mid = (lo + hi) / 2
                    ok, limited = trial(mid)
                    any_limited |= limited
                    lo, hi = (mid, hi) if ok else (lo, mid)
            knee = lo
            result[g] = {"knee": knee, "first_fail": hi, "client_limited_seen": any_limited,
                         "suggested_loads": [round(knee * f / 100) * 100 for f in (0.60, 0.75, 0.85, 0.95, 1.05)]}
        print(json.dumps(result, indent=2))
        return 0

    loads = json.loads(a.loads)
    dev = iface()
    summary = {"run_id": a.run_id, "server_ip": a.server_ip, "seed": a.seed, "iface": dev, "groups": {}}

    def point(g, rate, phase):
        c0, t0 = ena_counters(dev), time.time()
        rows, rc = run_point(a.server_ip, a.port, g, rate, a.out, a.run_id, a.warmup, a.windows, a.window)
        t1, c1 = time.time(), ena_counters(dev)
        ok, limited, cpu, lag = judge(rows)
        d = ena_delta(c0, c1)
        net = bool(d and any(v > 0 for v in d.values()))
        rec = dict(group=g, rate=rate, phase=phase, rc=rc, passes=ok, client_limited=limited, network_limited=net,
                   client_cpu=cpu, lag_p99_ns=lag, p99_ns=max(int(r["p99_ns"]) for r in rows),
                   start_unix=round(t0, 3), end_unix=round(t1, 3), client_ena_delta=d)
        note(**rec)
        summary["groups"].setdefault(g, {"points": []})["points"].append(rec)
        return rec

    for g in groups:
        recs = [point(g, r, "grid") for r in sorted(loads[g])]
        if any(r["rc"] == 4 for r in recs):
            return 4
        passing = [r["rate"] for r in recs if r["passes"]]
        lo = max(passing) if passing else None
        failing = [r["rate"] for r in recs if not r["passes"] and (lo is None or r["rate"] > lo)]
        hi = min(failing) if failing else None
        for _ in range(a.refine):
            if lo is None:
                break  # nothing passes: report no qualifying load (protocol)
            rate = round((lo + hi) / 2) if hi is not None else round(lo * 1.1)
            if hi is not None and hi - lo <= max(100, 0.01 * lo):
                break
            if point(g, rate, "refine")["passes"]:
                lo = rate
            else:
                hi = rate
        pts = summary["groups"][g]["points"]
        summary["groups"][g].update(qualifying_load=lo, first_failing_load=hi,
                                    any_client_limited=any(p["client_limited"] for p in pts),
                                    any_network_limited=any(p["network_limited"] for p in pts))
    if a.summary:
        with open(a.summary, "w") as f:
            json.dump(summary, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run TLS handshake sweeps from a client host against one server host (protocol v1.1, TLS runs).

Main mode:  for each group (order shuffled by --seed), each offered load in ascending order:
            10 s warmup + 3 x 30 s windows of `tlsbench client`, appended to --out. Before any load, one `tlsbench check`
            per group confirms the negotiated group (exit 4 on mismatch).
Probe mode: pilot only. Doubles the offered load from --probe-start until a point fails the target, then bisects
            three times; prints JSON with the knee and five suggested loads (25/50/75/100/125% of the knee).

A point "passes" when p99 <= 10 ms and failure rate <= 0.1% in every window (the illustrative same-AZ target). A point
is flagged client-limited when client CPU (user + sys) exceeds 85% or the p99 start lag exceeds 1 ms; those points
must be repeated with more client capacity or reported as client-limited.
Standard library only.
"""
import argparse
import csv
import json
import os
import random
import subprocess
import sys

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
                         "suggested_loads": [round(knee * f / 100) * 100 for f in (0.25, 0.5, 0.75, 1.0, 1.25)]}
        print(json.dumps(result, indent=2))
        return 0

    loads = json.loads(a.loads)
    for g in groups:
        for rate in sorted(loads[g]):
            rows, rc = run_point(a.server_ip, a.port, g, rate, a.out, a.run_id, a.warmup, a.windows, a.window)
            ok, limited, cpu, lag = judge(rows)
            note(group=g, rate=rate, rc=rc, passes=ok, client_limited=limited, client_cpu=cpu, lag_p99_ns=lag)
            if rc == 4:
                return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())

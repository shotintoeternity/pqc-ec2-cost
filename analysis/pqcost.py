"""Cost formulas and ranking rule for the PQC-on-EC2 study (protocol v1.1, sections 3 and Week 3).

Standard library only, so it runs on any host and in tests without pinned dependencies.
All rates are USD per instance-hour; throughput is successful operations per second.
"""
from __future__ import annotations

import csv
import math
import statistics
from collections import defaultdict
from typing import Iterable, Sequence

HOURS_PER_MONTH = 730
DEFAULT_HEADROOM = 0.7  # protocol: 30% headroom is a modelling choice


def usd_per_million(hourly_usd: float, ops_per_s: float) -> float:
    """Server USD per million successes = hourly rate x 1e6 / (3600 x successes per second)."""
    if ops_per_s <= 0:
        raise ValueError("throughput must be positive")
    return hourly_usd * 1_000_000 / (3600 * ops_per_s)


def hybrid_overhead_pct(hybrid_cost_per_million: float, classical_cost_per_million: float) -> float:
    """100 x (hybrid / classical - 1), compared at the same latency and error targets."""
    return 100 * (hybrid_cost_per_million / classical_cost_per_million - 1)


def server_count(demand_per_s: float, qualifying_per_s: float, headroom: float = DEFAULT_HEADROOM) -> int:
    """ceiling(demand / (headroom x qualifying throughput))."""
    if qualifying_per_s <= 0:
        raise ValueError("no qualifying throughput")
    return math.ceil(demand_per_s / (headroom * qualifying_per_s) - 1e-12)


def monthly_compute_usd(count: int, hourly_usd: float) -> float:
    return count * hourly_usd * HOURS_PER_MONTH


# ---------- replicates ----------

def host_median(window_rates: Sequence[float]) -> float:
    """Repeated windows collapse to one median per host; windows are not independent replicates."""
    if not window_rates:
        raise ValueError("no windows")
    return statistics.median(window_rates)


def within_cohort_ratios(cost_a: dict, cost_b: dict) -> list[float]:
    """cost_a / cost_b for every cohort present in both (keys: cohort id). <1 means A is cheaper."""
    common = sorted(set(cost_a) & set(cost_b))
    return [cost_a[c] / cost_b[c] for c in common]


def ranking(ratios: Sequence[float], min_wins: int = 4, min_effect: float = 0.03) -> str:
    """Pre-registered rule (v1.1): A ranks ahead of B if A is cheaper in >= min_wins cohorts AND the median ratio is
    more than min_effect away from 1. Returns 'A', 'B' or 'inconclusive'."""
    if len(ratios) < min_wins:
        return "inconclusive"
    med = statistics.median(ratios)
    a_wins = sum(r < 1 for r in ratios)
    b_wins = sum(r > 1 for r in ratios)
    if a_wins >= min_wins and med < 1 - min_effect:
        return "A"
    if b_wins >= min_wins and med > 1 + min_effect:
        return "B"
    return "inconclusive"


# ---------- loading driver output ----------

def load_windows(paths: Iterable[str]) -> list[dict]:
    rows = []
    for p in paths:
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                for k in ("workers", "window", "successes", "failures", "check_failures"):
                    r[k] = int(r[k])
                for k in ("window_s", "ops_per_s"):
                    r[k] = float(r[k])
                rows.append(r)
    return rows


def host_cells(rows: Iterable[dict], mode: str = "throughput") -> dict:
    """{(run_id, lib, op, workers): median ops/s over windows}. Cells with any check failure are excluded."""
    acc = defaultdict(list)
    bad = set()
    for r in rows:
        if r["mode"] != mode:
            continue
        key = (r["run_id"], r["lib"], r["op"], r["workers"])
        if r["check_failures"] or r["failures"]:
            bad.add(key)
        acc[key].append(r["ops_per_s"])
    return {k: host_median(v) for k, v in acc.items() if k not in bad}


# ---------- TLS ----------

def qualifying_load(points: Sequence[dict], exclude_limited: bool = True):
    """Highest offered load that met the target (tls_sweep summary points). With exclude_limited, points flagged
    client- or network-limited do not count, since their pass/fail says nothing about the server. None if none qualify."""
    ok = [p["rate"] for p in points
          if p["passes"] and not (exclude_limited and (p.get("client_limited") or p.get("network_limited")))]
    return max(ok) if ok else None

#!/usr/bin/env python3
"""Write a run manifest (manifests/schema.json) for this host. Standard library only; run with python3 -I.

  collect_manifest.py --run-id c1-c7g --role server --price 0.29 --price-checked 2026-12-23 > manifests/c1-c7g.json

On EC2 it reads instance metadata through IMDSv2 (1 s timeout); elsewhere the ec2 block is null.
"""
import argparse
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def pins():
    p = {}
    with open(os.path.join(ROOT, "build", "pins.env")) as f:
        for line in f:
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.strip())
            if m:
                p[m.group(1)] = m.group(2)
    return p


def study_source():
    """Commit of the study code: from git when run in the repo, else from STUDY_COMMIT written by infra/package.sh."""
    if os.path.isdir(os.path.join(ROOT, ".git")):
        return {"study_commit": sh("git", "-C", ROOT, "rev-parse", "HEAD"),
                "study_dirty": bool(sh("git", "-C", ROOT, "status", "--porcelain")), "study_source": "git"}
    f = os.path.join(ROOT, "STUDY_COMMIT")
    commit = open(f).read().strip() if os.path.exists(f) else None
    return {"study_commit": commit, "study_dirty": False, "study_source": "archive"}


def imds():
    def req(path, token=None, method="GET"):
        h = {"X-aws-ec2-metadata-token": token} if token else {"X-aws-ec2-metadata-token-ttl-seconds": "60"}
        r = urllib.request.Request("http://169.254.169.254/latest/" + path, method=method, headers=h)
        with urllib.request.urlopen(r, timeout=1) as resp:
            return resp.read().decode()
    try:
        tok = req("api/token", method="PUT")
    except OSError:
        return None
    out = {}
    for k, path in [("instance_type", "meta-data/instance-type"), ("instance_id", "meta-data/instance-id"),
                    ("ami_id", "meta-data/ami-id"), ("az", "meta-data/placement/availability-zone"),
                    ("az_id", "meta-data/placement/availability-zone-id"), ("region", "meta-data/placement/region"),
                    ("lifecycle", "meta-data/instance-life-cycle")]:
        try:
            out[k] = req(path, tok)
        except OSError:
            out[k] = None
    return out


def topology():
    cpus = []
    base = "/sys/devices/system/cpu"
    if not os.path.isdir(base):
        return None
    for d in sorted(os.listdir(base)):
        if not re.fullmatch(r"cpu\d+", d):
            continue
        t = os.path.join(base, d, "topology")
        try:
            rd = lambda n: open(os.path.join(t, n)).read().strip()
            cpus.append({"cpu": int(d[3:]), "core_id": int(rd("core_id")), "package": int(rd("physical_package_id")),
                         "siblings": rd("thread_siblings_list")})
        except OSError:
            pass
    return sorted(cpus, key=lambda c: c["cpu"])


def as_int(v):
    """lscpu prints '-' for fields it cannot determine (seen in VMs); keep those as null instead of failing."""
    try:
        return int(v)
    except ValueError:
        return None


def kernel_info():
    """CPU vulnerability mitigations and boot options: they differ by CPU and affect syscall-heavy work (TLS)."""
    vul = {}
    d = "/sys/devices/system/cpu/vulnerabilities"
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            try:
                vul[n] = open(os.path.join(d, n)).read().strip()
            except OSError:
                pass
    cmdline = open("/proc/cmdline").read().strip() if os.path.exists("/proc/cmdline") else None
    return {"release": platform.release(), "cmdline": cmdline, "vulnerabilities": vul or None}


def cpu_info():
    info = {"model": None, "logical": os.cpu_count(), "flags_of_interest": []}
    if sys.platform == "darwin":
        info["model"] = sh("sysctl", "-n", "machdep.cpu.brand_string")
        info["physical_cores"] = int(sh("sysctl", "-n", "hw.physicalcpu") or 0)
        return info
    lscpu = sh("lscpu") or ""
    for line in lscpu.splitlines():
        k, _, v = line.partition(":")
        v = v.strip()
        if k == "Model name":
            info["model"] = v
        elif k == "Thread(s) per core":
            info["threads_per_core"] = as_int(v)
        elif k == "Core(s) per socket":
            info["cores_per_socket"] = as_int(v)
        elif k == "Socket(s)":
            info["sockets"] = as_int(v)
        elif k == "Flags":
            want = {"avx2", "avx512f", "avx512vl", "avx512vbmi2", "bmi2", "adx", "sha3", "sha512", "asimd", "dit", "sb"}
            info["flags_of_interest"] = sorted(set(v.split()) & want)
    info["topology"] = topology()
    return info


def driver_target():
    b = os.path.join(ROOT, "out", "driver", "pqbench")
    out = sh(b, "--lib", "fastpq", "--op", "sha3-256-64", "--warmup", "0", "--windows", "1", "--window", "0.05")
    if not out:
        return None
    return out.splitlines()[-1].split(",")[5]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--role", choices=["server", "client", "build", "dev"], default="dev")
    ap.add_argument("--price", type=float, help="On-Demand USD per hour, confirmed on launch day")
    ap.add_argument("--price-checked", help="date the price was confirmed (YYYY-MM-DD)")
    a = ap.parse_args()
    p = pins()
    up = os.path.join(ROOT, "third_party", "crypto-notes")
    osr = {}
    if os.path.exists("/etc/os-release"):
        for line in open("/etc/os-release"):
            k, _, v = line.strip().partition("=")
            osr[k] = v.strip('"')
    flags_file = os.path.join(ROOT, "out", "openssl", "build-flags.txt")
    m = {
        "schema_version": 1,
        "run_id": a.run_id,
        "role": a.role,
        "collected_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": {"hostname": socket.gethostname(), "os": osr.get("PRETTY_NAME") or platform.platform(),
                 "kernel": platform.release(), "arch": platform.machine()},
        "cpu": cpu_info(),
        "kernel": kernel_info(),
        "toolchain": {"cc": (sh("cc", "--version") or "").splitlines()[0:1], "python": platform.python_version()},
        "sources": {"upstream_commit_pinned": p.get("UPSTREAM_COMMIT"),
                    "upstream_commit_checked_out": sh("git", "-C", up, "rev-parse", "HEAD"),
                    "openssl_version": p.get("OPENSSL_VERSION"), "openssl_sha256": p.get("OPENSSL_SHA256"),
                    **study_source()},
        "builds": {"fastpq_cflags": "-O2 (upstream Makefile default)",
                   "fastpq_target_observed": driver_target(),
                   "openssl_flags": open(flags_file).read().strip().splitlines() if os.path.exists(flags_file) else None},
        "ec2": imds(),
        "pricing": {"usd_per_hour": a.price, "checked": a.price_checked, "basis": "Linux On-Demand, shared tenancy"},
    }
    if m["sources"]["upstream_commit_checked_out"] != m["sources"]["upstream_commit_pinned"]:
        print("warning: upstream checkout differs from pin", file=sys.stderr)
    json.dump(m, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()

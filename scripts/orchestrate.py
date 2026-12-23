#!/usr/bin/env python3
"""Drive a cohort from the laptop through SSM Run Command (protocol v1.1, Weeks 1-2).

Reads hosts from `terraform -chdir=infra output -json`. Long tasks run on each host as transient systemd units
(`systemd-run`), so they do not depend on SSM's command timeout; each writes data/raw/<cohort>/<host>-<task>.done or
.failed, and uploads results to the bucket. Standard library + AWS CLI only.

  orchestrate.py hosts                       # what Terraform says is running
  orchestrate.py ready                       # bootstrap finished on every host? (/opt/study/READY)
  orchestrate.py primitives --cohort c1      # start the primitive matrix on all server/pilot hosts at once
  orchestrate.py tls-probe --cohort pilot --pair c7g:c7a --pair c7a:c7i --pair c7i:c7g
  orchestrate.py tls --cohort c1             # servers X paired with clients cli-X; loads from driver/tls_loads.json
  orchestrate.py status --cohort c1          # markers and last log lines
  orchestrate.py stop --cohort c1            # stop pqc units on all hosts
  orchestrate.py fetch --cohort c1           # S3 -> data/raw/c1, manifests/c1
"""
import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES = os.path.join(ROOT, "infra", "prices.json")
LOADS = os.path.join(ROOT, "driver", "tls_loads.json")


def sh(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"command failed: {' '.join(cmd)}\n{r.stderr}")
    return r.stdout


def tf_outputs():
    out = json.loads(sh(["terraform", f"-chdir={os.path.join(ROOT, 'infra')}", "output", "-json"]))
    return {k: v["value"] for k, v in out.items()}


def ssm(instance_ids, script, timeout=600):
    """Run a bash script on instances; return {instance_id: (status, stdout, stderr)}."""
    params = json.dumps({"commands": [script], "executionTimeout": [str(timeout)]})
    cid = sh(["aws", "ssm", "send-command", "--document-name", "AWS-RunShellScript", "--instance-ids", *instance_ids,
              "--parameters", params, "--comment", "pqc-ec2", "--query", "Command.CommandId", "--output", "text"]).strip()
    res = {}
    deadline = time.time() + timeout + 60
    pending = set(instance_ids)
    while pending and time.time() < deadline:
        time.sleep(2)
        for iid in list(pending):
            r = subprocess.run(["aws", "ssm", "get-command-invocation", "--command-id", cid, "--instance-id", iid,
                                "--output", "json"], capture_output=True, text=True)
            if r.returncode != 0:
                continue  # invocation not registered yet
            inv = json.loads(r.stdout)
            if inv["Status"] in ("Success", "Failed", "Cancelled", "TimedOut", "Undeliverable", "Terminated"):
                res[iid] = (inv["Status"], inv.get("StandardOutputContent", ""), inv.get("StandardErrorContent", ""))
                pending.discard(iid)
    for iid in pending:
        res[iid] = ("Timeout(local)", "", "")
    return res


START_FAILED = False


def start_unit(iid, unit, cmd):
    script = (f"systemctl stop {unit} 2>/dev/null; systemctl reset-failed {unit} 2>/dev/null; "
              f"test -f /opt/study/READY || {{ echo NOT_READY; exit 1; }}; "
              f"systemd-run --unit={unit} -p WorkingDirectory=/opt/study /opt/study/{cmd}")  # systemd needs an absolute path
    status, out, err = ssm([iid], script, timeout=60)[iid]
    if status != "Success":
        global START_FAILED
        START_FAILED = True
    return status, (out + err).strip()


def hosts_by_role(o, roles):
    return {k: v for k, v in o["hosts"].items() if v["role"] in roles}


def load_prices():
    p = json.load(open(PRICES))
    today = datetime.date.today().isoformat()
    if p["checked"] != today:
        print(f"warning: prices in infra/prices.json were checked {p['checked']}, not today ({today}). "
              "Protocol: confirm against the AWS calculator on launch day.", file=sys.stderr)
    return p


def cmd_hosts(a):
    o = tf_outputs()
    print(json.dumps({"bucket": o["bucket"], "az": o["az"], "hosts": o["hosts"]}, indent=2))


def cmd_ready(a):
    o = tf_outputs()
    ids = {v["id"]: k for k, v in o["hosts"].items()}
    if not ids:
        sys.exit("no hosts")
    res = ssm(list(ids), "test -f /opt/study/READY && echo READY || { echo NOT_READY; tail -n 3 /var/log/pqc-bootstrap.log; }", 60)
    bad = 0
    for iid, (st, out, err) in res.items():
        print(f"{ids[iid]:10s} {iid} {st:8s} {out.strip()}")
        bad |= "NOT_READY" in out or st != "Success"
    return 1 if bad else 0


def cmd_primitives(a):
    o, p = tf_outputs(), load_prices()
    servers = hosts_by_role(o, ("server", "pilot"))
    if not servers:
        sys.exit("no server or pilot hosts")
    seed = a.seed or int(time.time())
    print(f"cohort {a.cohort}, seed {seed}; starting {len(servers)} hosts in the same window", file=sys.stderr)
    for i, (name, h) in enumerate(sorted(servers.items())):
        price = p["usd_per_hour"][h["type"]]
        cmd = f"driver/host/primitives.sh {shlex.quote(a.cohort)} {price} {p['checked']} {seed + i}"
        st, msg = start_unit(h["id"], f"pqc-primitives-{a.cohort}", cmd)
        print(f"{name:10s} {st}: {msg}")


def pairs_from(a, o):
    servers = hosts_by_role(o, ("server", "pilot"))
    clients = {k: v for k, v in o["hosts"].items() if v["role"] in ("client", "pilot")}
    if a.pair:
        pairs = [tuple(x.split(":")) for x in a.pair]
    else:
        pairs = [(s, f"cli-{s}") for s in sorted(servers)]
    for s, c in pairs:
        if s not in servers or c not in clients:
            sys.exit(f"bad pair {s}:{c} (servers: {sorted(servers)}, clients: {sorted(clients)})")
    return pairs, o["hosts"]


def run_tls(a, mode_arg):
    o = tf_outputs()
    pairs, hosts = pairs_from(a, o)
    seed = a.seed or int(time.time())
    for s, _ in pairs:
        st, msg = start_unit(hosts[s]["id"], f"pqc-tls-server-{a.cohort}", f"driver/host/tls_server.sh {shlex.quote(a.cohort)}")
        print(f"server {s:8s} {st}: {msg}")
    time.sleep(5)
    for i, (s, c) in enumerate(pairs):
        m = mode_arg(s) if callable(mode_arg) else mode_arg
        cmd = (f"driver/host/tls_client.sh {shlex.quote(a.cohort)} {s} {hosts[s]['private_ip']} {seed + i} {shlex.quote(m)}")
        st, msg = start_unit(hosts[c]["id"], f"pqc-tls-client-{a.cohort}-{s}", cmd)
        print(f"client {c:8s} -> {s:8s} {st}: {msg}")
    if START_FAILED:
        return
    print("clients started. Poll with `status`; run `stop` afterwards to stop the servers and upload their logs.",
          file=sys.stderr)


def cmd_tls_probe(a):
    run_tls(a, "--probe")


def cmd_tls(a):
    loads = json.load(open(LOADS))
    o = tf_outputs()
    run_tls(a, lambda s: json.dumps(loads[o["hosts"][s]["type"]], separators=(",", ":")))


def cmd_status(a):
    o = tf_outputs()
    ids = {v["id"]: k for k, v in o["hosts"].items()}
    c = shlex.quote(a.cohort)
    script = (f"cd /opt/study; systemctl list-units --all --no-legend 'pqc-*' | awk '{{print $1, $3, $4}}'; "
              f"ls data/raw/{c}/*.done data/raw/{c}/*.failed 2>/dev/null; "
              f"tail -n 1 data/raw/{c}/*.log.jsonl 2>/dev/null | tail -n 2")
    for iid, (st, out, err) in ssm(list(ids), script, 60).items():
        print(f"== {ids[iid]} ({iid}) {st}\n{out.strip()}\n")


def cmd_stop(a):
    o = tf_outputs()
    ids = [v["id"] for v in o["hosts"].values()]
    script = "systemctl stop 'pqc-*' 2>/dev/null; sleep 2; systemctl list-units --all --no-legend 'pqc-*'"
    for iid, (st, out, err) in ssm(ids, script, 60).items():
        print(iid, st, out.strip())


def cmd_fetch(a):
    b = tf_outputs()["bucket"]
    for src, dst in ((f"raw/{a.cohort}/", os.path.join(ROOT, "data", "raw", a.cohort)),
                     (f"manifests/{a.cohort}/", os.path.join(ROOT, "manifests", a.cohort))):
        os.makedirs(dst, exist_ok=True)
        subprocess.run(["aws", "s3", "sync", "--only-show-errors", f"s3://{b}/{src}", dst], check=True)
        print(dst)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("hosts").set_defaults(f=cmd_hosts)
    sp.add_parser("ready").set_defaults(f=cmd_ready)
    for name, f in (("primitives", cmd_primitives), ("tls", cmd_tls), ("tls-probe", cmd_tls_probe),
                    ("status", cmd_status), ("stop", cmd_stop), ("fetch", cmd_fetch)):
        x = sp.add_parser(name)
        x.add_argument("--cohort", required=True)
        x.set_defaults(f=f)
        if name in ("primitives", "tls", "tls-probe"):
            x.add_argument("--seed", type=int)
        if name in ("tls", "tls-probe"):
            x.add_argument("--pair", action="append", help="SERVER:CLIENT host names (default: X:cli-X)")
    a = ap.parse_args()
    rc = a.f(a) or 0
    if START_FAILED:
        print("error: at least one unit failed to start", file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

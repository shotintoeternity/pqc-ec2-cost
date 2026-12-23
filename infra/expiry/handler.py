"""Independent expiry for the PQC study (runs on a schedule, outside the hosts).

Terminates instances tagged Project=<PROJECT> whose age exceeds their ExpiresAfterHours tag (default
DEFAULT_MAX_HOURS) plus GRACE_HOURS, and deletes unattached volumes with the same tag. Hosts also schedule their own
shutdown; this is the backstop when a host hangs or its shutdown was cancelled.
"""
import datetime
import json
import os

import boto3

ec2 = boto3.client("ec2")
PROJECT = os.environ["PROJECT"]
DEFAULT_MAX_HOURS = float(os.environ.get("DEFAULT_MAX_HOURS", "6"))
GRACE_HOURS = float(os.environ.get("GRACE_HOURS", "0.25"))
DRY_RUN = os.environ.get("DRY_RUN", "false") == "true"


def max_hours(tags):
    try:
        return min(float(tags.get("ExpiresAfterHours", DEFAULT_MAX_HOURS)), 12.0)
    except ValueError:
        return DEFAULT_MAX_HOURS


def handler(event, context):
    now = datetime.datetime.now(datetime.timezone.utc)
    tag = {"Name": "tag:Project", "Values": [PROJECT]}
    doomed, alive = [], []
    pages = ec2.get_paginator("describe_instances").paginate(
        Filters=[tag, {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
    for page in pages:
        for r in page["Reservations"]:
            for i in r["Instances"]:
                tags = {t["Key"]: t["Value"] for t in i.get("Tags", [])}
                age = (now - i["LaunchTime"]).total_seconds() / 3600
                (doomed if age > max_hours(tags) + GRACE_HOURS else alive).append(
                    {"id": i["InstanceId"], "age_h": round(age, 2), "name": tags.get("Name")})
    if doomed and not DRY_RUN:
        ec2.terminate_instances(InstanceIds=[d["id"] for d in doomed])

    vols = ec2.describe_volumes(Filters=[tag, {"Name": "status", "Values": ["available"]}])["Volumes"]
    for v in vols:
        if not DRY_RUN:
            ec2.delete_volume(VolumeId=v["VolumeId"])

    out = {"terminated": doomed, "running": alive, "deleted_volumes": [v["VolumeId"] for v in vols], "dry_run": DRY_RUN}
    print(json.dumps(out))
    return out

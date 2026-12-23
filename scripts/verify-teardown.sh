#!/usr/bin/env bash
# After every cohort: confirm nothing billable tagged Project=pqc-ec2 is left (protocol: verify deletion of disks and
# release of addresses). Exit 1 if anything remains. Read-only.
set -euo pipefail
P=${PROJECT:-pqc-ec2}; R=${AWS_REGION:-us-east-1}; F="Name=tag:Project,Values=$P"; bad=0
check() { local what=$1 out=$2; if [ -n "$out" ] && [ "$out" != "None" ]; then echo "LEFT: $what: $out"; bad=1; else echo "ok: no $what"; fi; }
check instances "$(aws ec2 describe-instances --region "$R" --filters "$F" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)"
check volumes   "$(aws ec2 describe-volumes --region "$R" --filters "$F" --query 'Volumes[].VolumeId' --output text)"
check addresses "$(aws ec2 describe-addresses --region "$R" --filters "$F" --query 'Addresses[].PublicIp' --output text)"
vpc=$(aws ec2 describe-vpcs --region "$R" --filters "$F" --query 'Vpcs[0].VpcId' --output text)
if [ "$vpc" != "None" ]; then
  check "network interfaces in $vpc" "$(aws ec2 describe-network-interfaces --region "$R" --filters Name=vpc-id,Values="$vpc" --query 'NetworkInterfaces[].NetworkInterfaceId' --output text)"
fi
check "NAT gateways" "$(aws ec2 describe-nat-gateways --region "$R" --filter "$F" Name=state,Values=pending,available --query 'NatGateways[].NatGatewayId' --output text)"
exit $bad

# Infrastructure

One Terraform root for the whole study. The base resources (VPC, bucket, expiry job, budget) stay up between cohorts
at little or no cost. Instances exist only while `hosts` is non-empty.

| file | what it creates |
|---|---|
| `main.tf` | VPC, one public subnet in `az_id` (default use1-az4), IGW, free S3 gateway endpoint, security groups (server: TLS ports 4433–4434 from client SG only; nothing inbound from the internet) |
| `iam.tf` | host role: SSM Session Manager + S3 read `code/`, write `raw/ logs/ manifests/` |
| `s3.tf` | private results bucket (public access blocked, SSE, TLS-only, objects expire after 30 days), code archive upload |
| `instances.tf` | `hosts` map → instances: Ubuntu 24.04 per architecture, gp3 20 GB encrypted, IMDSv2 only, no key pair, shutdown = terminate |
| `userdata.sh.tftpl` | boot: schedule own shutdown at `max_hours`, disable apt/snap background jobs, fetch + build + test, write `/opt/study/READY` |
| `expiry.tf`, `expiry/handler.py` | Lambda every 10 min: terminate project instances older than `ExpiresAfterHours` + 15 min, delete unattached project volumes |
| `budget.tf` | monthly budget, $60 limit, email alerts at $20/$40/$55 actual spend |

## Workflow

```sh
cd infra
cp pilot.tfvars.example pilot.tfvars     # set budget_email; *.tfvars is gitignored
./package.sh                             # out/study.tar.gz from the committed HEAD
terraform init
terraform apply -var-file=pilot.tfvars   # creates base + 3 pilot hosts (this costs money)
cd ..
scripts/orchestrate.py ready                         # repeat until every host prints READY (~10 min)
scripts/orchestrate.py primitives --cohort pilot     # all hosts start in the same window
scripts/orchestrate.py status --cohort pilot         # .done/.failed markers and progress
scripts/orchestrate.py tls-probe --cohort pilot --pair c7g:c7a --pair c7a:c7i --pair c7i:c7g
scripts/orchestrate.py stop --cohort pilot           # after clients finish: stops servers, uploads logs
scripts/orchestrate.py fetch --cohort pilot          # -> data/raw/pilot, manifests/pilot
cd infra && terraform apply -var-file=pilot.tfvars -var 'hosts={}'   # tear down instances, keep base
../scripts/verify-teardown.sh            # must print only "ok" lines
```

## Notes

- **Budget scope.** With `budget_scope = "tag"` (default) the budget counts only resources tagged `Project=pqc-ec2`.
  It reports $0 until the cost allocation tag is active. AWS can activate the tag only after billing has seen it
  (up to 24 h after the first apply). Then re-apply with `activate_cost_tag = true`. If the account has no other spend,
  `budget_scope = "account"` works immediately. Either way, alerts lag by hours; the shutdown timer and the expiry Lambda are the real controls.
- **AMIs.** The pilot resolves Canonical's current images. Before cohort 1, copy `terraform output ami_ids` into
  `ami_ids` so every cohort uses the same image.
- **Costs here outside instance-hours:** public IPv4 while instances run (budgeted), S3 storage and requests (cents),
  Lambda and EventBridge (free tier), CloudWatch logs (14-day retention). No NAT gateway, interface endpoints or EIPs.
- **State** is local (`terraform.tfstate`, gitignored). Keep it until the base is destroyed. Destroying the bucket
  requires emptying it first (`force_destroy = false`, so results are not lost by accident).

# What does post-quantum cryptography cost on EC2?

Organic Intelligence Consulting • Research protocol v1 • 23 December 2026

**Decision to support**  Which of three equally sized EC2 instances delivers the most completed operations per dollar, and does that ranking hold for a TLS service with a latency target?

**Budget**  USD 39.81 expected for the complete CPU study, including a pilot, development time and first-month storage. Authorize $60 for planning. No infrastructure has been provisioned. Allow 40–60 hours of personal work over three weeks. Those hours are separate from the AWS bill.

## 1. Define the contribution

[Anthropic note 3](https://github.com/anthropics/crypto-notes/tree/main/notes/000003-fast-mlkem-mldsa) already compares its implementation with 25 others. Its [timings](https://github.com/anthropics/crypto-notes/blob/main/notes/000003-fast-mlkem-mldsa/bench/results/warm.tsv) and relative speedups come from different runs. Compare measured times directly only where CPU, operation, key representation, build and cache conditions agree. Document departures. Do not derive missing baseline timings by multiplying reported columns.

**Primary endpoint**  EC2 server dollars per million successful ML-KEM-768 decapsulations at eight workers, encoded keys, warm steady state. Report the note’s fastpq implementation and a pinned OpenSSL 3.5.x default provider separately. Record the exact patch release. Report the best-priced family within each implementation.

**Secondary endpoints**  Single-worker latency, scaling, cost per million TLS handshakes meeting a fixed service target, and the change in required server count at a given traffic level. Results apply to these instance offerings. CPU generation, SMT, libraries and pricing can all affect the ranking.

## 2. Run the study

### Week 1 • Build and pilot • 14–20 hours

1. Freeze the repository commit, [build instructions](https://github.com/anthropics/crypto-notes/tree/main/notes/000003-fast-mlkem-mldsa/code), toolchains, OS release and architecture-specific AMI IDs. Record compiler flags, CPU model, topology, library dispatch and versions in a machine-readable manifest. Use the default build and label differences from the note’s timing build.
2. Write Terraform for a single Availability Zone offering all three types. Use ephemeral Linux instances, 20 GB gp3 each, SSM management, no inbound internet access, and private addresses for test traffic. Restrict the server port to the client security group. Upload only synthetic results to a private S3 bucket. Keep credentials and production data off workers.
3. Use GLM or DeepSeek on an existing endpoint for parsers, test scaffolding, infrastructure review and charts. Keep model calls outside timed runs. Review generated code, pin dependencies and test arithmetic against hand-calculated fixtures. No model inference is required on AWS.
4. Run one two-hour pilot per family. Check the note’s [published vectors](https://github.com/anthropics/crypto-notes/tree/main/notes/000003-fast-mlkem-mldsa/vectors), applicable OpenSSL self-tests and successful cross-library round trips. Use the three pilot hosts for a short TLS smoke test. Confirm the negotiated group, observed CPU dispatch and result upload.
5. **Go/no-go**  Proceed only if every included operation passes its applicable correctness checks, the driver measures successful work and the matrix fits its time window. Exclude unsupported cells explicitly. If the run is too long, drop secondary workloads first. Finalize the manifest and protocol before collecting main data.

### Week 2 • Independent measurement • 16–24 hours

Launch five fresh cohorts across at least three days. Each cohort contains one instance per family. Run the three families in matched time windows and randomize workload order within hosts. Fresh launches do not guarantee distinct physical machines. Keep pilot observations out of the final sample.

| Workload | Cases per library | Measurement |
|---|---|---|
| ML-KEM-768 | Key generation, encapsulation, decapsulation | Successful operations/s and latency |
| ML-DSA-65 | Key generation, signing and verification of 1 KiB messages | Successful operations/s and latency |
| SHA3-256 | 64 B and 4 KiB inputs | Messages/s and bytes/s |
| TLS 1.3 via OpenSSL | X25519 and X25519MLKEM768 | Full handshakes/s, p50, p95, p99, errors and bytes |

**Primitive runs.** Use 1, 4 and 8 pinned workers per instance. Record physical cores and SMT siblings. Compare equal billed instances and separately report single-worker performance. Pre-generate synthetic input pools. State whether decoding, object setup and entropy are inside each timer. Where APIs differ, publish separate timings and avoid attributing API overhead to arithmetic. Consume outputs and check results outside timed regions.

For each of 8 operations × 2 libraries × 3 worker counts, warm up 10 seconds then collect five 20-second windows. This takes 88 minutes per host before setup and separate latency sampling, within a three-hour allocation. Use a monotonic clock and separate sampled latency runs to avoid per-operation instrumentation distorting throughput. Record CPU utilization, steal time, errors and peak RSS.

**TLS runs.** Allow one additional server hour per family per cohort, each paired with a separate c7i.2xlarge client. Use the same OpenSSL build on each architecture. Keep certificate chain, authentication algorithm, cipher suite and network path fixed. Disable resumption and 0-RTT. With an open-loop client, sweep five offered loads chosen in the pilot for both groups. Use 10 seconds of warmup and three 30-second samples per load. Verify the negotiated group and count timeouts as failures. Check client CPU, port capacity and network headroom. Repeat suspect points with added client capacity from reserve or mark them client-limited.

Use the highest measured load with p99 handshake latency ≤10 ms and failure rate ≤0.1% as an illustrative same-AZ target. Freeze any pilot changes before the main runs. Report no qualifying load if none passes. This tests OpenSSL’s hybrid exchange. It does not demonstrate the impact of inserting fastpq into TLS or migrating certificate signatures.

### Week 3 • Analysis and release • 10–16 hours

- Collapse repeated windows to a median for each host. Show all five host results, median and range. Compute within-cohort ratios. Treat inconsistent rankings as inconclusive. Do not treat millions of operations as independent host replicates.
- Reserve three hours per family for failed jobs or repeat measurements. Preserve original results and exclusion reasons. Do not selectively rerun slow hosts.
- Publish Terraform, pinned build manifests, correctness logs, raw CSV, analysis notebook and a two-page customer brief. Include cost versus throughput, p99 versus offered load, and a table of where implementation and instance rankings change.
- Separate measured facts from scenario estimates. Reconcile tagged costs with AWS billing and publish actual instance-hours. Limit claims to the tested software, region and period.

## 3. Translate rates into deployment costs

- Server USD per million successes = hourly rate × 1,000,000 / (3,600 × measured successes per second).
- Hybrid overhead = 100 × (hybrid cost per million / classical cost per million − 1). Compare at the same latency and error targets. Exclude the lab client from production server costs.
- For a scenario of 1,000 or 10,000 new connections/s, server count = ceiling(demand / (0.7 × qualifying throughput)). Monthly compute = count × hourly rate × 730. The 30% headroom is a modeling choice. Show both counts and dollar differences. Existing spare capacity may absorb the change.
- A production estimate also needs connection reuse, redundancy, load balancing, traffic charges and migration labor. The experiment measures the cryptographic workload only.

## 4. AWS cash budget

Linux On-Demand, shared tenancy, US East (N. Virginia), USD before tax and credits. Planning rates checked December 23, 2026. Confirm against the [AWS calculator](https://calculator.aws/) before launch.

| Resource | Quantity | Rate | USD |
|---|---:|---:|---:|
| [c7g.2xlarge](https://instances.vantage.sh/aws/ec2/c7g.2xlarge) Graviton | 25 h | 0.29000/h | 7.25 |
| [c7a.2xlarge](https://instances.vantage.sh/aws/ec2/c7a.2xlarge) AMD | 25 h | 0.41056/h | 10.26 |
| [c7i.2xlarge](https://instances.vantage.sh/aws/ec2/c7i.2xlarge) Intel | 25 h | 0.35700/h | 8.93 |
| Intel load generators | 15 h | 0.35700/h | 5.36 |
| Intel build and debugging | 12 h | 0.35700/h | 4.28 |
| [Public IPv4](https://aws.amazon.com/vpc/pricing/) | 102 address-hours | 0.005/h | 0.51 |
| [gp3](https://aws.amazon.com/ebs/pricing/) | 20 GB × 102 h / 730 | 0.08/GB-month | 0.22 |
| Small S3 results, requests and logs | First month allowance | Estimated | 3.00 |
| **Total** | **102 instance-hours** | | **39.81** |

Each server gets 2 pilot hours + 5 × (3 primitive hours + 1 TLS hour) + 3 rerun hours. The six-instance-hour pilot costs about $2.16 including disk and addresses, before shared setup. The full estimate includes it. Skipping TLS saves roughly $11. Double all running hours and the estimate becomes $76.62 with the same storage allowance.

**Cost controls.** Use a dedicated project tag and budget alerts at $20, $40 and $55. Alerts can lag. Configure an independent expiry job and instance-initiated shutdown behavior set to terminate. Apply expiry to clients and build hosts too. Verify deletion of disks and release of addresses after every cohort. No NAT gateway, paid machine images, GPUs, cross-AZ test traffic, persistent endpoints or large downloads are assumed. Expire raw cloud artifacts after 30 days once archived locally. External model fees, existing account overhead and labor are excluded.

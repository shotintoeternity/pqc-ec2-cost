# Research plan: PQC cost on EC2

Working plan for carrying out `AWS-PQC-Research-Plan.md` (protocol v1, 23 Dec 2026).

**Status (2026-12-23):** Pilot done (about $3.40, torn down and verified); gate GO with the ML-DSA bound of v1.1
item 22. Scope reduced to primitives only, on Spot with On-Demand cost basis (v1.1 items 20–23; expected total about
$11). Next: freeze the protocol, then five cohorts. D5 settled: blog post, with the repository public alongside it.
The protocol says *what* to measure. This file covers what upstream already provides,
gaps in v1, decisions still open, and the ordered work. Started 2026-12-23.

---

## 1. What upstream already gives us (checked 2026-12-23)

Source: `anthropics/crypto-notes`, `notes/000003-fast-mlkem-mldsa`.
Pin: **commit `a9d52cd52f439085d5bcb306a8c318cd258878e9`** (main, 2026-12-22). License **CC0-1.0**.

| Fact | Consequence for us |
|---|---|
| fastpq has assembly targets for x86-64 (AVX2/AVX-512) **and AArch64 Neon**. It picks one at run time with `fastpq_cpu()`. | All three families are in scope for fastpq. No cells need to be excluded for lack of support. |
| Target map: c7i (Sapphire Rapids) → `avx512`; c7a (Zen 4) → `zen`; c7g (Graviton3 = Neoverse V1) → `sha3`. | Log the target chosen at run time in the manifest. This is the "observed CPU dispatch" check. |
| `warm.tsv` already has single-core times for **all three of our cores**. ML-KEM-768 decaps: SPR 4.16 µs, Zen 4 3.94 µs, V1 8.89 µs. | Free validity check. Our 1-worker fastpq numbers should come close to these. Expect differences, because upstream times the lower quartile over back-to-back calls on idle cores with a variant build (≤1.3% adjustment). |
| Library has a SHA-3 API (`sha3.inc`) beside ML-KEM and ML-DSA. | The SHA3-256 workload is feasible for both libraries. |
| Upstream already benchmarked **OpenSSL 3.5.9 (LTS)** as build `openssl35`, sha256 `603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a`. | Pin **3.5.9** with that digest. Our OpenSSL numbers then line up with upstream's. |
| Upstream's `openssl35` calls the provider **dispatch tables**, not EVP, with `ml-kem.import_pct_type=none`. | Our "default provider" choice needs an explicit decision (see D1). |
| OpenSSL ML-KEM keys hold the expanded matrix. Private-key import runs a pairwise test (one encaps + one decaps). | "Encoded keys" means different amounts of work in each library unless key import is inside the timer. This affects the primary endpoint. |
| Upstream measured SMT effects. With a busy sibling thread, Ice Lake speedups fall from about 1.5 to 1.29 (KEM) and 1.07 (DSA). | c7i.2xlarge has 4 cores / 8 threads; c7a and c7g have 8 physical cores. At 8 workers, c7i runs with busy siblings. This is the largest expected source of ranking changes. |
| Toolchain: Ubuntu 24.04, gcc 13 / clang 18; `make` → `build/libfastpq.a`; gcc builds need `-fwrapv` and other Makefile flags. | Use Ubuntu 24.04 AMIs (x86-64 and arm64) and the stock Makefile. |
| `bench/compare` (the "plug" harness) measures single-call latency and does not measure multi-worker throughput. | Reuse its OpenSSL plug code as reference. Write our own throughput driver. |

## 2. Forecast from upstream single-core times (stated before collecting data)

This is a back-of-envelope figure, not a result. It assumes per-worker throughput = 1/latency
from `warm.tsv`, 8 workers, and On-Demand rates from the protocol.

| fastpq, ML-KEM-768 decaps | Instance ops/s | USD per 10¹² decaps |
|---|---:|---:|
| c7g.2xlarge (8 cores) | 0.90 M | 89.5 |
| c7a.2xlarge (8 cores) | 2.03 M | 56.2 |
| c7i.2xlarge, if SMT scaled perfectly | 1.92 M | 51.6 |
| c7i.2xlarge, if SMT adds 1.3× over 4 cores | 1.25 M | 79.3 |

**Hypotheses:**
- H1: c7g has the lowest hourly price but the highest cost per operation.
- H2: c7a vs c7i depends on how much c7i gains from SMT.
- H3: OpenSSL (portable C over one-lane Keccak) gives a different ranking because its bottleneck differs.

**Framing note:** the cryptography costs about $0.00006 per million operations. The customer brief
should therefore lead with server-count and CPU-share effects (§3 of the protocol and TLS),
not absolute dollars per million.

## 3. Gaps in protocol v1 and proposed fixes

I checked the arithmetic: budget lines, the 102 instance-hours, the 88-minute primitive matrix,
the $2.16 pilot, the roughly $11 TLS share and the $76.62 doubled estimate. All are consistent.
The problems are elsewhere:

1. **Primary endpoint and key encoding (comparability).** fastpq decaps takes the encoded `dk` on
   every call. OpenSSL needs an `EVP_PKEY`, and importing one runs a pairwise test by default.
   → Pre-register *what is inside the timer* for each library (see D1, D2).
2. **No decision rule for rankings.** "Treat inconsistent rankings as inconclusive" needs a threshold.
   → Proposal, matching upstream: A ranks ahead of B if it is cheaper in **≥4 of 5** within-cohort
   ratios **and** the median ratio is >3% from 1. Otherwise report "no clear ranking".
3. **TLS clients have no rerun reserve.** The 3 h per family of reserve covers servers only.
   Re-testing client-limited points needs client hours. → Add about 5 client hours (≈$1.80). The total rises to about $41.6, still well under the $60 authorization.
4. **Validity check against upstream.** → Add a pilot gate: 1-worker fastpq times within a
   stated tolerance of `warm.tsv` for the matching core (proposed ±15%, because the method differs).
   Larger gaps must be explained before main data collection starts.
5. **SMT is under-specified.** "Record SMT siblings" is not enough. → On c7i, add the 4-worker
   run pinned to one thread per core, so the SMT gain is measured directly (no new cells:
   pin the existing 4-worker run that way). State the pinning map for every family.
6. **Frequency / turbo.** Throughput at 8 workers can fall below 8× single-worker throughput because
   of clock behaviour, not crypto. → Record `/proc/cpuinfo` MHz, or perf cycles if available, per window.
7. **External model use (GLM/DeepSeek).** This is fine for public CC0 code and synthetic data. → Add a rule:
   never paste AWS account IDs, ARNs, credentials or Terraform state into prompts.
8. **Price check.** Rates match public On-Demand pricing (Pricing API, 2026-12-23: c7g $0.290, c7a $0.41056, c7i $0.357).
   Recheck in the calculator on launch day and record it in the manifest.

## 4. Decisions (D1–D4 adopted with the recommended defaults on 2026-12-23; see protocol/v1.1-changes.md)

- **D1 – OpenSSL interface.** EVP (what applications and TLS use; my recommendation for the primary endpoint)
  or provider dispatch tables (matches upstream's `openssl35`, 1–4 µs cheaper where a key is made)?
- **D2 – "Encoded keys" timer boundary.** Recommendation: primary = key decode/import **inside** the
  timer for both libraries (OpenSSL with `import_pct_type=none`, noting it as a non-default setting).
  Secondary = key object reused across calls (fastpq "prepared" vs OpenSSL key object).
- **D3 – OpenSSL tuning.** Distro-style `-O2` build, or upstream's `-O3 -fPIC -ffunction-sections` clang build?
  Recommendation: upstream flags, for comparability.
- **D4 – Region / AZ.** us-east-1 assumed. Which AZ ID offers all three types? This is checked in Week 0.
- **D5 – Publication venue.** Your own repo, or a PR/issue to upstream? This affects licence and format.

## 5. Work breakdown

### Week 0 – Preparation, no AWS spend (done 2026-12-23)
- [x] Git repo with the protocol and this plan.
- [x] Upstream pinned at `a9d52cd…` (`build/pins.env`, `build/fetch.sh`; sparse clone plus OpenSSL sha256 check).
- [x] `build/build-fastpq.sh` (Makefile defaults plus upstream vector tests: 0 failures) and `build/build-openssl.sh` (3.5.9).
- [x] `manifests/schema.json` + `scripts/collect_manifest.py` (reads EC2 instance metadata via IMDSv2, sysfs topology, observed fastpq target).
- [x] Throughput/latency driver `driver/pqbench.c` + per-host matrix runner `driver/run_matrix.py` (shuffled with a recorded seed).
- [x] Local run: all 16 operation × library cells pass the correctness and cross-library checks. Ratios match upstream's V1 figures.
- [x] `analysis/pqcost.py` (protocol §3 formulas, host medians, ranking rule) + 8 hand-calculated tests.
- [x] D1–D5 settled; protocol v1.1 drafted. D5 (2026-12-23): blog post, repository public alongside it.

### Week 1 – Build and pilot (14–20 h, about $6 AWS)
- [x] Terraform written (`infra/`): VPC, single AZ, SGs (server port from client SG only), SSM role, private S3 bucket,
      project tag, budget alerts at $20/$40/$55, expiry Lambda, `instance_initiated_shutdown_behavior=terminate`.
      `terraform validate` and plans (base: 31 resources; pilot: +3 instances + code object) pass. **Not applied.**
- [x] Orchestrator `scripts/orchestrate.py` (SSM Run Command + systemd-run units; done/failed markers; S3 upload and fetch)
      and host task scripts `driver/host/*.sh`.
- [x] TLS: `driver/tlsbench.c` (multi-threaded handshake server + open-loop client + group check) and
      `driver/tls_sweep.py` (main sweep + pilot load probe). Tested locally on macOS and in an Ubuntu 24.04 container.
      `openssl s_server` was not used because it handles one connection at a time.
- [x] Build fastpq and OpenSSL 3.5.9 on each architecture; vectors and cross-library checks pass (pilot boot).
- [x] Pilot, one host per family (2026-12-23): 96/96 cells, code paths correct, ML-KEM within ±3% of upstream.
      ML-DSA sign/verify +9–17% (1 KiB vs 32-byte messages; v1.1 item 22). Gate GO.
- [x] TLS probes: group confirmed, but every pair was client-limited. TLS dropped from the main study (v1.1 item 20).
- [ ] Freeze protocol and manifest. Tag the repo `protocol-frozen`.

- [x] Validity review before the pilot (2026-12-23): fixed inputs, prepared-key and keygen-decaps operations, dense
      TLS grid with refinement, ENA allowance counters, kernel mitigations in manifests. Protocol v1.1 items 14–19.

### Week 2 – Main measurement (about $6.50 AWS on Spot)
- [ ] Five primitives-only cohorts (`infra/cohort.tfvars.example`, `spot = true`), one zone per cohort, back to back on one day (v1.1 item 24), with matched windows and randomized workload order (seed recorded).
- [ ] Teardown verification script after each cohort: no instances, volumes or EIPs left with the project tag.

### Week 3 – Analysis and release (10–16 h)
- [ ] Host medians, within-cohort ratios, and the ranking rule from §3.2.
- [ ] Charts: cost vs throughput; latency percentiles; ranking-change table.
- [ ] Reconcile with Cost Explorer by tag. Write the two-page brief. Publish the repository.

## 6. Proposed layout

```
research/
  AWS-PQC-Research-Plan.md   protocol v1 (as received)
  RESEARCH-PLAN.md           this file
  protocol/                  v1.1 once frozen, with changelog
  infra/                     Terraform
  driver/                    throughput driver (C) + TLS load client config
  build/                     build scripts, pinned sources & digests
  manifests/                 machine-readable run manifests
  data/raw/  data/derived/   CSV (synthetic only)
  analysis/                  notebook, fixtures, tests
  brief/                     customer brief
```

# PQC cost on EC2

Measures how much ML-KEM-768, ML-DSA-65, SHA3-256 and hybrid TLS 1.3 cost per dollar on c7g, c7a and c7i
(`.2xlarge`), for fastpq (anthropics/crypto-notes note 000003) and OpenSSL 3.5.9.

- Protocol: `AWS-PQC-Research-Plan.md` (v1) + `protocol/v1.1-changes.md`
- Working plan and status: `RESEARCH-PLAN.md`

## Build and run (Linux or macOS)

```sh
build/fetch.sh            # pinned upstream note + OpenSSL tarball (sha256-checked) into third_party/
build/build-fastpq.sh     # out/fastpq/libfastpq.a, then upstream's vector tests
build/build-openssl.sh    # out/openssl (static)
make -C driver            # out/driver/pqbench, out/driver/tlsbench

out/driver/pqbench --list
out/driver/pqbench --lib fastpq --op mlkem768-decaps --workers 8          # 10 s warmup + 5 x 20 s windows
driver/run_matrix.py --run-id c1-c7g --out data/raw/c1-c7g.csv            # full per-host matrix, about 97 min
python3 -I scripts/collect_manifest.py --run-id c1-c7g --role server --price 0.289 --price-checked YYYY-MM-DD
python3 -m unittest discover -s analysis

driver/make_cert.sh out/tls
out/driver/tlsbench server --port 4433 --group X25519MLKEM768 --cert out/tls/cert.pem --key out/tls/key.pem
out/driver/tlsbench check  --host 127.0.0.1 --port 4433 --group X25519MLKEM768
out/driver/tlsbench client --host 127.0.0.1 --port 4433 --group X25519MLKEM768 --rate 2000
```

On AWS, `scripts/orchestrate.py` drives the hosts; see `infra/README.md` for the cohort workflow.

Ubuntu 24.04 packages: `build-essential python3 git curl ca-certificates perl`.

## Layout

| path | contents |
|---|---|
| `build/` | pins, fetch and build scripts |
| `driver/` | `pqbench.c` (primitive throughput/latency), `run_matrix.py` (per-host matrix), `tlsbench.c` (TLS server + open-loop client), `tls_sweep.py` (load sweep and probe), `host/` (task scripts run on EC2) |
| `analysis/` | cost formulas, ranking rule, tests |
| `scripts/` | orchestrator (SSM), manifest collector, teardown check |
| `manifests/` | manifest schema; one manifest per host per cohort |
| `data/raw`, `data/derived` | CSV output (synthetic inputs only) |
| `infra/` | Terraform (Week 1) |
| `protocol/` | protocol changes and decisions |

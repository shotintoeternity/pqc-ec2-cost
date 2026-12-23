/* pqbench: multi-worker throughput and latency driver for fastpq and OpenSSL (EVP).
 *
 * One process runs one cell: (library, operation, worker count). Output is one CSV row per measured window.
 *
 * Timer boundary (protocol v1.1, D2 "encoded keys"):
 *   - Inputs are pre-generated pools of synthetic data (SplitMix64; NOT a CSPRNG). Entropy is outside the timer for both
 *     libraries: fastpq takes seeds/m/rnd as arguments; OpenSSL receives the same bytes as the "seed", "ikme" and
 *     "test-entropy" parameters (as upstream's openssl plug does).
 *   - Every key is passed in its standard encoding on every call. For OpenSSL this means EVP_PKEY_fromdata + a new
 *     EVP_PKEY_CTX inside the timer; ML-KEM's private-key pairwise test is disabled (import_pct_type=none, D2).
 *   - Key generation includes exporting both encoded keys (fastpq writes them directly).
 *   - SHA3-256 reuses one hash context per worker (EVP_MD_CTX / fastpq_sha3 on the stack).
 * Correctness: after the measured windows, each worker repeats every pool item once and compares the output with the
 * expected value computed by fastpq at setup. For --lib openssl this is also the cross-library check.
 *
 * Throughput mode: workers only bump a padded per-worker counter; the main thread sleeps to absolute deadlines and
 * snapshots the counters, so no per-operation clock reads happen in timed code.
 * Latency mode: each operation is timed with CLOCK_MONOTONIC into per-window log-linear histograms (~1.6% resolution).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <getopt.h>
#include <inttypes.h>
#include <math.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#ifdef __linux__
#include <sched.h>
#endif
#ifdef __APPLE__
#include <pthread/qos.h>
#endif

#include <openssl/core_names.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/opensslv.h>
#include <openssl/params.h>
#include <openssl/provider.h>

#include "fastpq.h"

#define MAXW 256
#define MAXWIN 64
#define MSG_DSA 1024
#define MSG_SHA_MAX 4096
#define HBITS 6 /* sub-buckets per power of two = 64 */
#define HBUCKETS (64 * (1 << HBITS))

enum lib { LIB_FASTPQ, LIB_OPENSSL };
enum op { KEM_KEYGEN, KEM_ENCAPS, KEM_DECAPS, DSA_KEYGEN, DSA_SIGN, DSA_VERIFY, SHA3_64, SHA3_4K, NOPS };
static const char *op_names[NOPS] = {"mlkem768-keygen", "mlkem768-encaps", "mlkem768-decaps", "mldsa65-keygen",
                                     "mldsa65-sign",    "mldsa65-verify",  "sha3-256-64",     "sha3-256-4096"};
enum { EK = FASTPQ_MLKEM768_EK, DK = FASTPQ_MLKEM768_DK, CT = FASTPQ_MLKEM768_CT };
enum { PK = FASTPQ_MLDSA65_PK, SK = FASTPQ_MLDSA65_SK, SIG = FASTPQ_MLDSA65_SIG };

/* ---------- configuration ---------- */
static struct {
  enum lib lib;
  enum op op;
  int workers, windows, latency, pool;
  double warmup, window;
  uint64_t seed;
  const char *cpus, *out, *run_id, *pin;
} cfg = {.workers = 1, .windows = 5, .pool = 64, .warmup = 10, .window = 20, .seed = 1, .pin = "cores", .run_id = ""};

static unsigned fq_cpu;

/* ---------- synthetic input pool ---------- */
static uint64_t splitmix(uint64_t *s) {
  uint64_t z = (*s += 0x9e3779b97f4a7c15ULL);
  z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
  z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
  return z ^ (z >> 31);
}
static void fill(uint64_t *s, uint8_t *p, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (i % 8 == 0) {
      uint64_t v = splitmix(s);
      memcpy(p + i, &v, n - i < 8 ? n - i : 8);
    }
  }
}

typedef struct {
  /* inputs */
  uint8_t kseed[64], m[32], dseed[32], rnd[32], msg[MSG_SHA_MAX];
  /* expected values (computed by fastpq at setup) */
  uint8_t ek[EK], dk[DK], ct[CT], ss[32], pk[PK], sk[SK], sig[SIG], h64[32], h4k[32];
} item;

/* per-worker state; padded so counters do not share cache lines */
typedef struct {
  _Alignas(128) _Atomic uint64_t ok, fail;
  char pad[128 - 2 * sizeof(uint64_t)];
  int id, cpu;
  pthread_t th;
  item *pool;
  /* scratch outputs (consumed by the post-run check, so the compiler cannot drop the calls) */
  uint8_t o_ek[EK], o_dk[DK], o_ct[CT], o_ss[32], o_pk[PK], o_sk[SK], o_sig[SIG], o_h[32];
  /* OpenSSL per-worker objects */
  EVP_PKEY_CTX *gen, *imp;
  EVP_SIGNATURE *sa;
  EVP_MD *md;
  EVP_MD_CTX *mdc;
  /* latency histograms: [window][bucket] */
  uint64_t *hist;
  uint64_t check_fail;
} worker;

static worker *W;
static _Atomic int go, stop;
static struct timespec t_measure0; /* start of first measured window (latency mode) */

/* ---------- OpenSSL ---------- */
static OSSL_PROVIDER *prov;
#define OCT(k, p, n) OSSL_PARAM_octet_string(k, (void *)(p), n)
static const char *alg_name(void) { return cfg.op <= KEM_DECAPS ? "ML-KEM-768" : "ML-DSA-65"; }

static int ossl_setup(worker *w) {
  if (cfg.op >= SHA3_64) {
    w->md = EVP_MD_fetch(NULL, "SHA3-256", NULL);
    w->mdc = EVP_MD_CTX_new();
    return w->md && w->mdc;
  }
  w->gen = EVP_PKEY_CTX_new_from_name(NULL, alg_name(), NULL);
  w->imp = EVP_PKEY_CTX_new_from_name(NULL, alg_name(), NULL);
  if (!w->gen || !w->imp || EVP_PKEY_keygen_init(w->gen) <= 0 || EVP_PKEY_fromdata_init(w->imp) <= 0)
    return 0;
  if (cfg.op >= DSA_KEYGEN && !(w->sa = EVP_SIGNATURE_fetch(NULL, "ML-DSA-65", NULL)))
    return 0;
  return 1;
}
static EVP_PKEY *ossl_import(worker *w, int priv, const uint8_t *p, size_t n) {
  OSSL_PARAM q[] = {OCT(priv ? "priv" : "pub", p, n), OSSL_PARAM_END};
  EVP_PKEY *k = NULL;
  if (EVP_PKEY_fromdata(w->imp, &k, priv ? EVP_PKEY_KEYPAIR : EVP_PKEY_PUBLIC_KEY, q) <= 0)
    return NULL;
  return k;
}
static int ossl_keygen(worker *w, const uint8_t *seed, size_t sl, uint8_t *pub, size_t pl, uint8_t *prv, size_t kl) {
  OSSL_PARAM q[] = {OCT("seed", seed, sl), OSSL_PARAM_END};
  EVP_PKEY *k = NULL;
  int r = EVP_PKEY_CTX_set_params(w->gen, q) > 0 && EVP_PKEY_generate(w->gen, &k) > 0;
  if (r) {
    OSSL_PARAM g[] = {OCT("pub", pub, pl), OCT("priv", prv, kl), OSSL_PARAM_END};
    r = EVP_PKEY_get_params(k, g) > 0;
  }
  EVP_PKEY_free(k);
  return r;
}
static int ossl_op(worker *w, const item *it) {
  EVP_PKEY *k = NULL;
  EVP_PKEY_CTX *x = NULL;
  int r = 0;
  size_t l1, l2;
  switch (cfg.op) {
  case KEM_KEYGEN:
    return ossl_keygen(w, it->kseed, 64, w->o_ek, EK, w->o_dk, DK);
  case DSA_KEYGEN:
    return ossl_keygen(w, it->dseed, 32, w->o_pk, PK, w->o_sk, SK);
  case KEM_ENCAPS: {
    OSSL_PARAM q[] = {OCT("ikme", it->m, 32), OSSL_PARAM_END};
    l1 = CT, l2 = 32;
    r = (k = ossl_import(w, 0, it->ek, EK)) && (x = EVP_PKEY_CTX_new_from_pkey(NULL, k, NULL)) &&
        EVP_PKEY_encapsulate_init(x, q) > 0 && EVP_PKEY_encapsulate(x, w->o_ct, &l1, w->o_ss, &l2) > 0;
    break;
  }
  case KEM_DECAPS:
    l2 = 32;
    r = (k = ossl_import(w, 1, it->dk, DK)) && (x = EVP_PKEY_CTX_new_from_pkey(NULL, k, NULL)) &&
        EVP_PKEY_decapsulate_init(x, NULL) > 0 && EVP_PKEY_decapsulate(x, w->o_ss, &l2, it->ct, CT) > 0;
    break;
  case DSA_SIGN: {
    OSSL_PARAM q[] = {OCT("test-entropy", it->rnd, 32), OSSL_PARAM_END};
    l1 = SIG;
    r = (k = ossl_import(w, 1, it->sk, SK)) && (x = EVP_PKEY_CTX_new_from_pkey(NULL, k, NULL)) &&
        EVP_PKEY_sign_message_init(x, w->sa, q) > 0 && EVP_PKEY_sign(x, w->o_sig, &l1, it->msg, MSG_DSA) > 0;
    break;
  }
  case DSA_VERIFY:
    r = (k = ossl_import(w, 0, it->pk, PK)) && (x = EVP_PKEY_CTX_new_from_pkey(NULL, k, NULL)) &&
        EVP_PKEY_verify_message_init(x, w->sa, NULL) > 0 && EVP_PKEY_verify(x, it->sig, SIG, it->msg, MSG_DSA) == 1;
    break;
  case SHA3_64:
  case SHA3_4K: {
    unsigned n = 32;
    r = EVP_DigestInit_ex2(w->mdc, w->md, NULL) > 0 &&
        EVP_DigestUpdate(w->mdc, it->msg, cfg.op == SHA3_64 ? 64 : 4096) > 0 && EVP_DigestFinal_ex(w->mdc, w->o_h, &n) > 0;
    return r;
  }
  default:
    break;
  }
  EVP_PKEY_CTX_free(x);
  EVP_PKEY_free(k);
  if (!r)
    ERR_clear_error();
  return r;
}

/* ---------- fastpq ---------- */
static int fq_op(worker *w, const item *it) {
  fastpq_sha3 h;
  switch (cfg.op) {
  case KEM_KEYGEN:
    fastpq_mlkem768_keygen(fq_cpu, w->o_ek, w->o_dk, it->kseed);
    return 1;
  case KEM_ENCAPS:
    return fastpq_mlkem768_encaps(fq_cpu, w->o_ct, w->o_ss, it->ek, it->m);
  case KEM_DECAPS:
    return fastpq_mlkem768_decaps(fq_cpu, w->o_ss, it->ct, it->dk);
  case DSA_KEYGEN:
    return fastpq_mldsa65_keygen(fq_cpu, w->o_pk, w->o_sk, it->dseed);
  case DSA_SIGN:
    return fastpq_mldsa65_sign(fq_cpu, w->o_sig, it->sk, it->msg, MSG_DSA, NULL, 0, it->rnd);
  case DSA_VERIFY:
    return fastpq_mldsa65_verify(fq_cpu, it->pk, it->sig, it->msg, MSG_DSA, NULL, 0);
  case SHA3_64:
  case SHA3_4K:
    fastpq_sha3_256_init(fq_cpu, &h);
    fastpq_sha3_absorb(&h, it->msg, cfg.op == SHA3_64 ? 64 : 4096);
    fastpq_sha3_squeeze(&h, w->o_h, 32);
    return 1;
  default:
    return 0;
  }
}

static inline int do_op(worker *w, const item *it) { return cfg.lib == LIB_FASTPQ ? fq_op(w, it) : ossl_op(w, it); }

/* compare scratch output of the last do_op with the expected value */
static int matches(worker *w, const item *it) {
  switch (cfg.op) {
  case KEM_KEYGEN:
    return !memcmp(w->o_ek, it->ek, EK) && !memcmp(w->o_dk, it->dk, DK);
  case KEM_ENCAPS:
    return !memcmp(w->o_ct, it->ct, CT) && !memcmp(w->o_ss, it->ss, 32);
  case KEM_DECAPS:
    return !memcmp(w->o_ss, it->ss, 32);
  case DSA_KEYGEN:
    return !memcmp(w->o_pk, it->pk, PK) && !memcmp(w->o_sk, it->sk, SK);
  case DSA_SIGN:
    return !memcmp(w->o_sig, it->sig, SIG);
  case DSA_VERIFY:
    return 1; /* do_op already required a return value of 1 */
  case SHA3_64:
    return !memcmp(w->o_h, it->h64, 32);
  case SHA3_4K:
    return !memcmp(w->o_h, it->h4k, 32);
  default:
    return 0;
  }
}

/* ---------- pool generation (outside all timing) ---------- */
static int make_pool(item *pool, int n, uint64_t seed) {
  for (int i = 0; i < n; i++) {
    item *it = &pool[i];
    uint64_t s = seed * 0x100000001b3ULL + (uint64_t)i;
    fill(&s, it->kseed, 64), fill(&s, it->m, 32), fill(&s, it->dseed, 32), fill(&s, it->rnd, 32);
    fill(&s, it->msg, MSG_SHA_MAX);
    fastpq_mlkem768_keygen(fq_cpu, it->ek, it->dk, it->kseed);
    if (!fastpq_mlkem768_encaps(fq_cpu, it->ct, it->ss, it->ek, it->m))
      return 0;
    uint8_t chk[32];
    if (!fastpq_mlkem768_decaps(fq_cpu, chk, it->ct, it->dk) || memcmp(chk, it->ss, 32))
      return 0;
    if (!fastpq_mldsa65_keygen(fq_cpu, it->pk, it->sk, it->dseed) ||
        !fastpq_mldsa65_sign(fq_cpu, it->sig, it->sk, it->msg, MSG_DSA, NULL, 0, it->rnd) ||
        !fastpq_mldsa65_verify(fq_cpu, it->pk, it->sig, it->msg, MSG_DSA, NULL, 0))
      return 0;
    fastpq_sha3 h;
    fastpq_sha3_256_init(fq_cpu, &h), fastpq_sha3_absorb(&h, it->msg, 64), fastpq_sha3_squeeze(&h, it->h64, 32);
    fastpq_sha3_256_init(fq_cpu, &h), fastpq_sha3_absorb(&h, it->msg, 4096), fastpq_sha3_squeeze(&h, it->h4k, 32);
  }
  return 1;
}

/* ---------- time ---------- */
static double now_s(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec * 1e-9;
}
static uint64_t now_ns(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}
static void sleep_until(double t) {
  for (;;) {
    double d = t - now_s();
    if (d <= 0)
      return;
    struct timespec ts = {(time_t)d, (long)((d - (time_t)d) * 1e9)};
    nanosleep(&ts, NULL);
  }
}

/* ---------- latency histogram: 64 octaves x 64 sub-buckets ---------- */
static inline unsigned hbucket(uint64_t v) {
  if (v < (1u << HBITS))
    return (unsigned)v;
  unsigned e = 63 - (unsigned)__builtin_clzll(v); /* >= HBITS */
  unsigned sub = (unsigned)(v >> (e - HBITS)) & ((1u << HBITS) - 1);
  return ((e - HBITS + 1) << HBITS) + sub;
}
static inline uint64_t hvalue(unsigned b) { /* upper bound of bucket */
  if (b < (1u << HBITS))
    return b;
  unsigned e = (b >> HBITS) + HBITS - 1, sub = b & ((1u << HBITS) - 1);
  return (((uint64_t)(1u << HBITS) + sub + 1) << (e - HBITS)) - 1;
}
static uint64_t hquant(const uint64_t *h, uint64_t total, double q) {
  if (!total)
    return 0;
  uint64_t target = (uint64_t)(q * (double)total), acc = 0;
  if (target >= total)
    target = total - 1;
  for (unsigned b = 0; b < HBUCKETS; b++)
    if ((acc += h[b]) > target)
      return hvalue(b);
  return 0;
}

/* ---------- workers ---------- */
static void pin_self(int cpu) {
#ifdef __linux__
  if (cpu < 0)
    return;
  cpu_set_t s;
  CPU_ZERO(&s);
  CPU_SET(cpu, &s);
  if (pthread_setaffinity_np(pthread_self(), sizeof s, &s))
    fprintf(stderr, "warning: cannot pin worker to cpu %d\n", cpu);
#else
  (void)cpu;
#ifdef __APPLE__ /* no affinity API; ask for performance cores (local development only) */
  pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
#endif
#endif
}

static void *run_worker(void *arg) {
  worker *w = arg;
  pin_self(w->cpu);
  if (cfg.lib == LIB_OPENSSL && !ossl_setup(w)) {
    fprintf(stderr, "worker %d: OpenSSL setup failed\n", w->id);
    ERR_print_errors_fp(stderr);
    exit(2);
  }
  while (!atomic_load(&go))
    ;
  unsigned n = (unsigned)cfg.pool, i = (unsigned)w->id % n;
  uint64_t ok = 0, fail = 0;
  if (!cfg.latency) {
    while (!atomic_load_explicit(&stop, memory_order_relaxed)) {
      if (do_op(w, &w->pool[i]))
        ok++;
      else
        fail++;
      atomic_store_explicit(&w->ok, ok, memory_order_relaxed);
      atomic_store_explicit(&w->fail, fail, memory_order_relaxed);
      if (++i == n)
        i = 0;
    }
  } else {
    uint64_t t0 = (uint64_t)t_measure0.tv_sec * 1000000000ULL + (uint64_t)t_measure0.tv_nsec;
    uint64_t wl = (uint64_t)(cfg.window * 1e9);
    while (!atomic_load_explicit(&stop, memory_order_relaxed)) {
      uint64_t a = now_ns();
      int r = do_op(w, &w->pool[i]);
      uint64_t b = now_ns();
      if (r)
        ok++;
      else
        fail++;
      if (a >= t0 && r) {
        uint64_t win = (a - t0) / wl;
        if (win < (uint64_t)cfg.windows)
          w->hist[win * HBUCKETS + hbucket(b - a)]++;
      }
      atomic_store_explicit(&w->ok, ok, memory_order_relaxed);
      atomic_store_explicit(&w->fail, fail, memory_order_relaxed);
      if (++i == n)
        i = 0;
    }
  }
  /* correctness check, outside timing */
  for (unsigned j = 0; j < n; j++)
    if (!do_op(w, &w->pool[j]) || !matches(w, &w->pool[j]))
      w->check_fail++;
  return NULL;
}

/* ---------- system sampling (Linux; NA elsewhere) ---------- */
typedef struct {
  unsigned long long user, nice, sys, idle, iow, irq, sirq, steal;
  int valid;
} cpustat;
static cpustat read_stat(void) {
  cpustat c = {0};
  FILE *f = fopen("/proc/stat", "r");
  if (f) {
    c.valid = fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu", &c.user, &c.nice, &c.sys, &c.idle, &c.iow, &c.irq,
                     &c.sirq, &c.steal) == 8;
    fclose(f);
  }
  return c;
}
static double read_mhz(void) {
  FILE *f = fopen("/proc/cpuinfo", "r");
  if (!f)
    return -1;
  char line[256];
  double sum = 0;
  int n = 0;
  while (fgets(line, sizeof line, f)) {
    double v;
    if (sscanf(line, "cpu MHz : %lf", &v) == 1)
      sum += v, n++;
  }
  fclose(f);
  return n ? sum / n : -1;
}

/* CPU assignment. "cores": one logical CPU per physical core first, then SMT siblings (Linux sysfs).
 * "none": no pinning. Or an explicit comma list via --cpus. */
#ifdef __linux__
static int read_int(const char *path) {
  FILE *f = fopen(path, "r");
  int v = -1;
  if (f) {
    if (fscanf(f, "%d", &v) != 1)
      v = -1;
    fclose(f);
  }
  return v;
}
#endif
static void assign_cpus(int *cpu) {
  for (int i = 0; i < cfg.workers; i++)
    cpu[i] = -1;
  if (cfg.cpus) {
    char *s = strdup(cfg.cpus), *tok = strtok(s, ",");
    for (int i = 0; i < cfg.workers; i++) {
      if (!tok) {
        fprintf(stderr, "--cpus lists fewer CPUs than workers\n");
        exit(1);
      }
      cpu[i] = atoi(tok);
      tok = strtok(NULL, ",");
    }
    free(s);
    return;
  }
#ifdef __linux__
  if (strcmp(cfg.pin, "cores"))
    return;
  long ncpu = sysconf(_SC_NPROCESSORS_ONLN);
  int order[MAXW], k = 0, seen[MAXW][2], ns = 0;
  /* pass 0: first logical CPU of each (package, core); pass 1: the rest */
  for (int pass = 0; pass < 2; pass++)
    for (int c = 0; c < ncpu && c < MAXW; c++) {
      char p[128];
      snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%d/topology/core_id", c);
      int core = read_int(p);
      snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%d/topology/physical_package_id", c);
      int pkg = read_int(p), first = 1;
      for (int j = 0; j < ns; j++)
        if (seen[j][0] == pkg && seen[j][1] == core)
          first = 0;
      if (pass == 0 && first) {
        seen[ns][0] = pkg, seen[ns][1] = core, ns++;
        order[k++] = c;
      } else if (pass == 1) {
        int dup = 0;
        for (int j = 0; j < k; j++)
          dup |= order[j] == c;
        if (!dup)
          order[k++] = c;
      }
    }
  for (int i = 0; i < cfg.workers; i++)
    cpu[i] = i < k ? order[i] : -1;
#endif
}

static void usage(void) {
  fprintf(stderr,
          "usage: pqbench --lib fastpq|openssl --op OP [--workers N] [--warmup S] [--windows K] [--window S]\n"
          "               [--latency] [--pool N] [--seed X] [--pin cores|none] [--cpus a,b,..] [--run-id ID]\n"
          "               [--out file.csv] [--list] [--header]\n");
  exit(1);
}

static const char *HEADER =
    "run_id,timestamp_utc,host,lib,lib_version,fastpq_target,op,mode,workers,cpus,window,window_s,successes,failures,"
    "ops_per_s,cpu_user_pct,cpu_sys_pct,cpu_steal_pct,mhz_avg,p50_ns,p90_ns,p99_ns,p999_ns,max_ns,check_failures,"
    "peak_rss_kb,seed,pool\n";

int main(int argc, char **argv) {
  static struct option o[] = {{"lib", 1, 0, 'l'},     {"op", 1, 0, 'o'},     {"workers", 1, 0, 'w'}, {"warmup", 1, 0, 'u'},
                              {"windows", 1, 0, 'k'}, {"window", 1, 0, 's'}, {"latency", 0, 0, 'L'}, {"pool", 1, 0, 'p'},
                              {"seed", 1, 0, 'x'},    {"pin", 1, 0, 'P'},    {"cpus", 1, 0, 'c'},    {"run-id", 1, 0, 'r'},
                              {"out", 1, 0, 'O'},     {"list", 0, 0, 'Z'},   {"header", 0, 0, 'H'},  {0, 0, 0, 0}};
  int c, have_op = 0;
  while ((c = getopt_long(argc, argv, "", o, NULL)) != -1) {
    switch (c) {
    case 'l':
      if (!strcmp(optarg, "fastpq"))
        cfg.lib = LIB_FASTPQ;
      else if (!strcmp(optarg, "openssl"))
        cfg.lib = LIB_OPENSSL;
      else
        usage();
      break;
    case 'o':
      for (int i = 0; i < NOPS; i++)
        if (!strcmp(optarg, op_names[i]))
          cfg.op = i, have_op = 1;
      if (!have_op)
        usage();
      break;
    case 'w': cfg.workers = atoi(optarg); break;
    case 'u': cfg.warmup = atof(optarg); break;
    case 'k': cfg.windows = atoi(optarg); break;
    case 's': cfg.window = atof(optarg); break;
    case 'L': cfg.latency = 1; break;
    case 'p': cfg.pool = atoi(optarg); break;
    case 'x': cfg.seed = strtoull(optarg, NULL, 0); break;
    case 'P': cfg.pin = optarg; break;
    case 'c': cfg.cpus = optarg; break;
    case 'r': cfg.run_id = optarg; break;
    case 'O': cfg.out = optarg; break;
    case 'Z':
      for (int i = 0; i < NOPS; i++)
        puts(op_names[i]);
      return 0;
    case 'H': fputs(HEADER, stdout); return 0;
    default: usage();
    }
  }
  if (!have_op || cfg.workers < 1 || cfg.workers > MAXW || cfg.windows < 1 || cfg.windows > MAXWIN || cfg.pool < 1)
    usage();

  fq_cpu = fastpq_cpu();
  if (cfg.lib == LIB_OPENSSL) {
    OPENSSL_init_crypto(OPENSSL_INIT_NO_LOAD_CONFIG, NULL);
    prov = OSSL_PROVIDER_load(NULL, "default");
    if (!prov || !OSSL_PROVIDER_add_conf_parameter(prov, OSSL_PKEY_PARAM_ML_KEM_IMPORT_PCT_TYPE, "none")) {
      fprintf(stderr, "cannot load default provider or set import_pct_type\n");
      return 2;
    }
  }

  /* pools: one per worker, distinct seeds, generated before any timing */
  W = aligned_alloc(128, sizeof(worker) * (size_t)cfg.workers);
  memset(W, 0, sizeof(worker) * (size_t)cfg.workers);
  int cpus[MAXW];
  assign_cpus(cpus);
  for (int i = 0; i < cfg.workers; i++) {
    W[i].id = i, W[i].cpu = cpus[i];
    W[i].pool = aligned_alloc(64, (sizeof(item) * (size_t)cfg.pool + 63) & ~(size_t)63);
    if (!W[i].pool || !make_pool(W[i].pool, cfg.pool, cfg.seed * 1000003ULL + (uint64_t)i)) {
      fprintf(stderr, "pool generation failed\n");
      return 2;
    }
    if (cfg.latency)
      W[i].hist = calloc((size_t)cfg.windows * HBUCKETS, sizeof(uint64_t));
  }

  /* schedule: warmup, then K windows, at absolute monotonic times */
  double t0 = now_s() + 0.2, tw = t0 + cfg.warmup;
  {
    double ip;
    double fr = modf(tw, &ip);
    t_measure0.tv_sec = (time_t)ip, t_measure0.tv_nsec = (long)(fr * 1e9);
  }
  for (int i = 0; i < cfg.workers; i++)
    pthread_create(&W[i].th, NULL, run_worker, &W[i]);
  sleep_until(t0);
  atomic_store(&go, 1);

  uint64_t ok0[MAXW], fl0[MAXW];
  struct {
    double len;
    uint64_t ok, fail;
    double user, sys, steal, mhz;
  } win[MAXWIN];
  sleep_until(tw);
  double tprev = now_s();
  cpustat sprev = read_stat();
  for (int i = 0; i < cfg.workers; i++)
    ok0[i] = atomic_load(&W[i].ok), fl0[i] = atomic_load(&W[i].fail);
  for (int k = 0; k < cfg.windows; k++) {
    sleep_until(tw + (k + 1) * cfg.window);
    double t = now_s();
    uint64_t ok = 0, fail = 0;
    for (int i = 0; i < cfg.workers; i++) {
      uint64_t a = atomic_load(&W[i].ok), b = atomic_load(&W[i].fail);
      ok += a - ok0[i], fail += b - fl0[i], ok0[i] = a, fl0[i] = b;
    }
    cpustat s = read_stat();
    win[k].len = t - tprev, win[k].ok = ok, win[k].fail = fail, win[k].mhz = read_mhz();
    if (s.valid && sprev.valid) {
      double tot = (double)((s.user + s.nice + s.sys + s.idle + s.iow + s.irq + s.sirq + s.steal) -
                            (sprev.user + sprev.nice + sprev.sys + sprev.idle + sprev.iow + sprev.irq + sprev.sirq + sprev.steal));
      win[k].user = 100.0 * (double)((s.user + s.nice) - (sprev.user + sprev.nice)) / tot;
      win[k].sys = 100.0 * (double)((s.sys + s.irq + s.sirq) - (sprev.sys + sprev.irq + sprev.sirq)) / tot;
      win[k].steal = 100.0 * (double)(s.steal - sprev.steal) / tot;
    } else
      win[k].user = win[k].sys = win[k].steal = -1;
    tprev = t, sprev = s;
  }
  atomic_store(&stop, 1);
  uint64_t check_fail = 0;
  for (int i = 0; i < cfg.workers; i++)
    pthread_join(W[i].th, NULL), check_fail += W[i].check_fail;

  struct rusage ru;
  getrusage(RUSAGE_SELF, &ru);
#ifdef __APPLE__
  long rss_kb = ru.ru_maxrss / 1024;
#else
  long rss_kb = ru.ru_maxrss;
#endif
  char host[128] = "", cpulist[1024] = "", ts[32];
  gethostname(host, sizeof host);
  for (int i = 0, n = 0; i < cfg.workers; i++)
    n += snprintf(cpulist + n, sizeof cpulist - (size_t)n, "%s%d", i ? " " : "", cpus[i]);
  time_t tt = time(NULL);
  strftime(ts, sizeof ts, "%Y-%m-%dT%H:%M:%SZ", gmtime(&tt));
  const char *ver = cfg.lib == LIB_FASTPQ ? "fastpq" : OPENSSL_VERSION_STR;
  static const char *tnames[] = {"portable", "avx2", "avx512y", "avx512", "neon", "sha3", "apple", "zen", "v2"};
  unsigned tg = fq_cpu & 255;

  FILE *out = stdout;
  if (cfg.out) {
    int fresh = access(cfg.out, F_OK) != 0;
    if (!(out = fopen(cfg.out, "a"))) {
      perror(cfg.out);
      return 1;
    }
    if (fresh)
      fputs(HEADER, out);
  }
  for (int k = 0; k < cfg.windows; k++) {
    uint64_t q[5] = {0};
    if (cfg.latency) {
      static uint64_t merged[HBUCKETS];
      uint64_t tot = 0;
      memset(merged, 0, sizeof merged);
      for (int i = 0; i < cfg.workers; i++)
        for (unsigned b = 0; b < HBUCKETS; b++)
          merged[b] += W[i].hist[(size_t)k * HBUCKETS + b], tot += W[i].hist[(size_t)k * HBUCKETS + b];
      q[0] = hquant(merged, tot, .50), q[1] = hquant(merged, tot, .90), q[2] = hquant(merged, tot, .99);
      q[3] = hquant(merged, tot, .999), q[4] = hquant(merged, tot, 1.0);
    }
    fprintf(out, "%s,%s,%s,%s,%s,%s,%s,%s,%d,%s,%d,%.6f,%" PRIu64 ",%" PRIu64 ",%.1f,%.1f,%.1f,%.2f,%.0f,", cfg.run_id, ts,
            host, cfg.lib == LIB_FASTPQ ? "fastpq" : "openssl", ver,
            cfg.lib == LIB_FASTPQ ? (tg < 9 ? tnames[tg] : "?") : "", op_names[cfg.op],
            cfg.latency ? "latency" : "throughput", cfg.workers, cpulist, k + 1, win[k].len, win[k].ok, win[k].fail,
            (double)win[k].ok / win[k].len, win[k].user, win[k].sys, win[k].steal, win[k].mhz);
    if (cfg.latency)
      fprintf(out, "%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",", q[0], q[1], q[2], q[3], q[4]);
    else
      fputs(",,,,,", out);
    fprintf(out, "%" PRIu64 ",%ld,%" PRIu64 ",%d\n", check_fail, rss_kb, cfg.seed, cfg.pool);
  }
  if (out != stdout)
    fclose(out);
  if (check_fail)
    fprintf(stderr, "CORRECTNESS CHECK FAILED: %" PRIu64 " items\n", check_fail);
  return check_fail ? 3 : 0;
}

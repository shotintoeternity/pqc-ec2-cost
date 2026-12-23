/* tlsbench: full TLS 1.3 handshake server and open-loop client on OpenSSL libssl (protocol v1.1, TLS runs).
 *
 *   tlsbench server --port P --group G --cert C --key K [--threads N] [--out server.csv]
 *   tlsbench client --host IP --port P --group G --rate R [--threads N] [--warmup S] [--windows K] [--window S]
 *                   [--timeout-ms T] [--run-id ID] [--out client.csv]
 *   tlsbench check  --host IP --port P --group G          (one handshake; prints the negotiated group)
 *
 * Fixed per protocol: TLS 1.3 only, TLS_AES_128_GCM_SHA256, one key-exchange group offered and accepted (no
 * HelloRetryRequest), no session tickets, no session cache, no resumption, no 0-RTT. The client does not validate the
 * certificate chain (no trust store), but OpenSSL still checks the CertificateVerify signature.
 *
 * Open loop: each client thread starts connections at fixed intervals (rate / threads, phase-offset per thread),
 * whatever the state of earlier connections. Latency runs from the *scheduled* start to handshake completion, so client
 * queueing counts against the result (no coordinated omission); "lag" (actual minus scheduled start) is reported
 * separately to detect a client-limited run. A connection not complete within --timeout-ms is a failure; so is a
 * handshake that negotiated a group other than --group. Results are attributed to the window of the scheduled start.
 *
 * Sockets close with SO_LINGER {1,0} (RST) after close_notify on both sides, so neither side accumulates TIME_WAIT.
 * Server threads each own a SO_REUSEPORT listener (Linux spreads connections across them).
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <getopt.h>
#include <inttypes.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include <openssl/err.h>
#include <openssl/ssl.h>

#define MAXT 256
#define MAXWIN 64
#define HBITS 6
#define HBUCKETS (64 * (1 << HBITS))
#define CIPHER "TLS_AES_128_GCM_SHA256"

static struct {
  const char *mode, *host, *group, *cert, *key, *out, *run_id;
  int port, threads, windows, timeout_ms, max_inflight;
  double rate, warmup, window;
} cfg = {.port = 4433, .windows = 3, .timeout_ms = 1000, .max_inflight = 8192, .warmup = 10, .window = 30, .run_id = ""};

static uint64_t now_ns(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}

static void die(const char *m) {
  fprintf(stderr, "%s\n", m);
  ERR_print_errors_fp(stderr);
  exit(2);
}

static void tune_socket(int fd) {
  int one = 1;
  struct linger l = {1, 0};
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
  setsockopt(fd, SOL_SOCKET, SO_LINGER, &l, sizeof l);
  fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
}

static SSL_CTX *make_ctx(int server) {
  SSL_CTX *c = SSL_CTX_new(server ? TLS_server_method() : TLS_client_method());
  if (!c || !SSL_CTX_set_min_proto_version(c, TLS1_3_VERSION) || !SSL_CTX_set_max_proto_version(c, TLS1_3_VERSION) ||
      !SSL_CTX_set_ciphersuites(c, CIPHER) || !SSL_CTX_set1_groups_list(c, cfg.group))
    die("SSL_CTX setup failed (unknown group?)");
  SSL_CTX_set_session_cache_mode(c, SSL_SESS_CACHE_OFF);
  SSL_CTX_set_options(c, SSL_OP_NO_TICKET);
  SSL_CTX_set_num_tickets(c, 0);
  SSL_CTX_set_max_early_data(c, 0);
  if (server) {
    if (SSL_CTX_use_certificate_chain_file(c, cfg.cert) != 1 || SSL_CTX_use_PrivateKey_file(c, cfg.key, SSL_FILETYPE_PEM) != 1 ||
        SSL_CTX_check_private_key(c) != 1)
      die("cannot load certificate/key");
  } else
    SSL_CTX_set_verify(c, SSL_VERIFY_NONE, NULL);
  return c;
}

/* ---------- histograms (as in pqbench) ---------- */
static inline unsigned hbucket(uint64_t v) {
  if (v < (1u << HBITS))
    return (unsigned)v;
  unsigned e = 63 - (unsigned)__builtin_clzll(v);
  return ((e - HBITS + 1) << HBITS) + ((unsigned)(v >> (e - HBITS)) & ((1u << HBITS) - 1));
}
static inline uint64_t hvalue(unsigned b) {
  if (b < (1u << HBITS))
    return b;
  unsigned e = (b >> HBITS) + HBITS - 1, sub = b & ((1u << HBITS) - 1);
  return (((uint64_t)(1u << HBITS) + sub + 1) << (e - HBITS)) - 1;
}
static uint64_t hquant(const uint64_t *h, double q) {
  uint64_t total = 0, acc = 0;
  for (unsigned b = 0; b < HBUCKETS; b++)
    total += h[b];
  if (!total)
    return 0;
  uint64_t target = (uint64_t)(q * (double)total);
  if (target >= total)
    target = total - 1;
  for (unsigned b = 0; b < HBUCKETS; b++)
    if ((acc += h[b]) > target)
      return hvalue(b);
  return 0;
}

/* ---------- /proc/stat ---------- */
typedef struct {
  unsigned long long v[8];
  int ok;
} cpustat;
static cpustat read_stat(void) {
  cpustat c = {{0}, 0};
  FILE *f = fopen("/proc/stat", "r");
  if (f) {
    c.ok = fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu", &c.v[0], &c.v[1], &c.v[2], &c.v[3], &c.v[4], &c.v[5],
                  &c.v[6], &c.v[7]) == 8;
    fclose(f);
  }
  return c;
}
static void cpu_pct(cpustat a, cpustat b, double *user, double *sys, double *steal) {
  *user = *sys = *steal = -1;
  if (!a.ok || !b.ok)
    return;
  double tot = 0;
  for (int i = 0; i < 8; i++)
    tot += (double)(b.v[i] - a.v[i]);
  if (tot <= 0)
    return;
  *user = 100 * (double)((b.v[0] + b.v[1]) - (a.v[0] + a.v[1])) / tot;
  *sys = 100 * (double)((b.v[2] + b.v[5] + b.v[6]) - (a.v[2] + a.v[5] + a.v[6])) / tot;
  *steal = 100 * (double)(b.v[7] - a.v[7]) / tot;
}

/* ================= server ================= */
static _Atomic int srv_stop;
static void on_term(int s) {
  (void)s;
  atomic_store(&srv_stop, 1);
}

typedef struct {
  _Alignas(128) _Atomic uint64_t ok, fail;
  pthread_t th;
  SSL_CTX *ctx;
} sworker;

typedef struct {
  int fd;
  SSL *ssl;
  uint64_t t0;
} sconn;

static void *server_thread(void *arg) {
  sworker *w = arg;
  int lfd = socket(AF_INET, SOCK_STREAM, 0), one = 1;
  setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  setsockopt(lfd, SOL_SOCKET, SO_REUSEPORT, &one, sizeof one);
  struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons((uint16_t)cfg.port), .sin_addr.s_addr = htonl(INADDR_ANY)};
  if (bind(lfd, (struct sockaddr *)&a, sizeof a) || listen(lfd, 4096))
    die("bind/listen failed");
  fcntl(lfd, F_SETFL, fcntl(lfd, F_GETFL) | O_NONBLOCK);
  int cap = 4096, n = 0;
  sconn *c = calloc((size_t)cap, sizeof *c);
  struct pollfd *p = calloc((size_t)cap + 1, sizeof *p);
  uint64_t ok = 0, fail = 0, limit = (uint64_t)cfg.timeout_ms * 1000000ULL;
  while (!atomic_load_explicit(&srv_stop, memory_order_relaxed)) {
    p[0] = (struct pollfd){.fd = lfd, .events = POLLIN};
    for (int i = 0; i < n; i++) {
      int want = SSL_want(c[i].ssl);
      p[i + 1] = (struct pollfd){.fd = c[i].fd, .events = (short)(want == SSL_WRITING ? POLLOUT : POLLIN)};
    }
    if (poll(p, (nfds_t)n + 1, 50) < 0 && errno != EINTR)
      break;
    uint64_t now = now_ns();
    /* drive existing connections (iterate backwards so swap-remove is safe) */
    for (int i = n - 1; i >= 0; i--) {
      int done = 0;
      if (p[i + 1].revents) {
        int r = SSL_do_handshake(c[i].ssl);
        if (r == 1)
          ok++, done = 1, SSL_shutdown(c[i].ssl);
        else {
          int e = SSL_get_error(c[i].ssl, r);
          if (e != SSL_ERROR_WANT_READ && e != SSL_ERROR_WANT_WRITE)
            fail++, done = 1;
        }
      } else if (now - c[i].t0 > limit)
        fail++, done = 1;
      if (done) {
        SSL_free(c[i].ssl);
        close(c[i].fd);
        c[i] = c[--n];
        ERR_clear_error();
      }
    }
    /* accept new connections */
    if (p[0].revents & POLLIN) {
      for (;;) {
        int fd = accept(lfd, NULL, NULL);
        if (fd < 0)
          break;
        if (n == cap) {
          close(fd);
          fail++;
          continue;
        }
        tune_socket(fd);
        SSL *s = SSL_new(w->ctx);
        SSL_set_fd(s, fd);
        SSL_set_accept_state(s);
        c[n++] = (sconn){fd, s, now};
        int r = SSL_do_handshake(s); /* ClientHello is usually already here */
        if (r != 1) {
          int e = SSL_get_error(s, r);
          if (e != SSL_ERROR_WANT_READ && e != SSL_ERROR_WANT_WRITE) {
            fail++;
            SSL_free(s);
            close(fd);
            n--;
            ERR_clear_error();
          }
        }
      }
    }
    atomic_store_explicit(&w->ok, ok, memory_order_relaxed);
    atomic_store_explicit(&w->fail, fail, memory_order_relaxed);
  }
  close(lfd);
  return NULL;
}

static int run_server(void) {
  signal(SIGPIPE, SIG_IGN);
  signal(SIGTERM, on_term);
  signal(SIGINT, on_term);
  SSL_CTX *ctx = make_ctx(1);
  sworker *w = aligned_alloc(128, sizeof(sworker) * (size_t)cfg.threads);
  memset(w, 0, sizeof(sworker) * (size_t)cfg.threads);
  for (int i = 0; i < cfg.threads; i++)
    w[i].ctx = ctx, pthread_create(&w[i].th, NULL, server_thread, &w[i]);
  FILE *out = cfg.out ? fopen(cfg.out, "a") : stdout;
  if (!out)
    die("cannot open output");
  fprintf(out, "unix_time,group,threads,interval_s,handshakes,failures,handshakes_per_s,cpu_user_pct,cpu_sys_pct,cpu_steal_pct\n");
  fflush(out);
  uint64_t pok = 0, pfail = 0, pt = now_ns();
  cpustat ps = read_stat();
  while (!atomic_load(&srv_stop)) {
    usleep(1000000);
    uint64_t ok = 0, fail = 0, t = now_ns();
    for (int i = 0; i < cfg.threads; i++)
      ok += atomic_load(&w[i].ok), fail += atomic_load(&w[i].fail);
    cpustat s = read_stat();
    double u, sy, st, dt = (double)(t - pt) / 1e9;
    cpu_pct(ps, s, &u, &sy, &st);
    fprintf(out, "%.3f,%s,%d,%.3f,%" PRIu64 ",%" PRIu64 ",%.1f,%.1f,%.1f,%.2f\n", (double)time(NULL), cfg.group, cfg.threads, dt,
            ok - pok, fail - pfail, (double)(ok - pok) / dt, u, sy, st);
    fflush(out);
    pok = ok, pfail = fail, pt = t, ps = s;
  }
  for (int i = 0; i < cfg.threads; i++)
    pthread_join(w[i].th, NULL);
  if (out != stdout)
    fclose(out);
  return 0;
}

/* ================= client ================= */
enum { C_CONNECTING, C_HANDSHAKE };
typedef struct {
  int fd, state;
  SSL *ssl;
  uint64_t sched;
} cconn;

typedef struct {
  uint64_t scheduled, ok, timeouts, errors, wrong_group, overload, bytes;
  uint64_t lat[HBUCKETS], lag[HBUCKETS];
} wstats;

typedef struct {
  pthread_t th;
  int id;
  SSL_CTX *ctx;
  wstats *win; /* [windows] */
} cworker;

static struct sockaddr_in server_addr;
static uint64_t t_start, t_measure, t_end; /* scheduling starts, first window starts, scheduling ends */

static int win_of(uint64_t sched) {
  if (sched < t_measure)
    return -1;
  uint64_t k = (sched - t_measure) / (uint64_t)(cfg.window * 1e9);
  return k < (uint64_t)cfg.windows ? (int)k : -1;
}

static void finish(cworker *w, cconn *c, int outcome, uint64_t now) {
  /* outcome: 0 ok, 1 timeout, 2 error, 3 wrong group */
  int k = win_of(c->sched);
  if (k >= 0) {
    wstats *s = &w->win[k];
    if (outcome == 0) {
      s->ok++;
      s->lat[hbucket(now - c->sched)]++;
      s->bytes += BIO_number_read(SSL_get_rbio(c->ssl)) + BIO_number_written(SSL_get_wbio(c->ssl));
    } else if (outcome == 1)
      s->timeouts++;
    else if (outcome == 2)
      s->errors++;
    else
      s->wrong_group++;
  }
  if (c->ssl) {
    if (outcome == 0)
      SSL_shutdown(c->ssl);
    SSL_free(c->ssl);
  }
  close(c->fd);
  ERR_clear_error();
}

/* returns 1 if the connection finished (and was released) */
static int drive(cworker *w, cconn *c, short revents, uint64_t now) {
  if (c->state == C_CONNECTING) {
    if (!(revents & (POLLOUT | POLLERR | POLLHUP)))
      return 0;
    int err = 0;
    socklen_t l = sizeof err;
    getsockopt(c->fd, SOL_SOCKET, SO_ERROR, &err, &l);
    if (err) {
      finish(w, c, 2, now);
      return 1;
    }
    c->ssl = SSL_new(w->ctx);
    SSL_set_fd(c->ssl, c->fd);
    SSL_set_connect_state(c->ssl);
    c->state = C_HANDSHAKE;
  }
  int r = SSL_do_handshake(c->ssl);
  if (r == 1) {
    const char *g = SSL_get0_group_name(c->ssl);
    finish(w, c, g && !strcasecmp(g, cfg.group) ? 0 : 3, now);
    return 1;
  }
  int e = SSL_get_error(c->ssl, r);
  if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE)
    return 0;
  finish(w, c, 2, now);
  return 1;
}

static void *client_thread(void *arg) {
  cworker *w = arg;
  int cap = cfg.max_inflight, n = 0;
  cconn *c = calloc((size_t)cap, sizeof *c);
  struct pollfd *p = calloc((size_t)cap, sizeof *p);
  double per_thread = cfg.rate / cfg.threads;
  uint64_t interval = (uint64_t)(1e9 / per_thread);
  uint64_t next = t_start + (uint64_t)((double)interval * w->id / cfg.threads); /* phase offset */
  uint64_t limit = (uint64_t)cfg.timeout_ms * 1000000ULL;
  for (;;) {
    uint64_t now = now_ns();
    /* start every connection whose scheduled time has come */
    while (next <= now && next < t_end) {
      int k = win_of(next);
      if (k >= 0) {
        w->win[k].scheduled++;
        w->win[k].lag[hbucket(now - next)]++;
      }
      if (n == cap) {
        if (k >= 0)
          w->win[k].overload++;
      } else {
        int fd = socket(AF_INET, SOCK_STREAM, 0);
        cconn *x = &c[n];
        *x = (cconn){.fd = fd, .state = C_CONNECTING, .ssl = NULL, .sched = next};
        if (fd < 0) {
          if (k >= 0)
            w->win[k].errors++;
        } else {
          tune_socket(fd);
          if (connect(fd, (struct sockaddr *)&server_addr, sizeof server_addr) == 0 || errno == EINPROGRESS)
            n++;
          else
            finish(w, x, 2, now);
        }
      }
      next += interval;
    }
    if (next >= t_end && n == 0)
      break;
    for (int i = 0; i < n; i++) {
      short ev = POLLOUT;
      if (c[i].state == C_HANDSHAKE)
        ev = SSL_want(c[i].ssl) == SSL_WRITING ? POLLOUT : POLLIN;
      p[i] = (struct pollfd){.fd = c[i].fd, .events = ev};
    }
    uint64_t wait = next < t_end && next > now ? next - now : (next < t_end ? 0 : 1000000);
#ifdef __linux__
    struct timespec ts = {(time_t)(wait / 1000000000ULL), (long)(wait % 1000000000ULL)};
    ppoll(p, (nfds_t)n, &ts, NULL);
#else
    poll(p, (nfds_t)n, (int)(wait / 1000000ULL));
#endif
    now = now_ns();
    for (int i = n - 1; i >= 0; i--) {
      int released = 0;
      if (p[i].revents)
        released = drive(w, &c[i], p[i].revents, now);
      if (!released && now - c[i].sched > limit) {
        finish(w, &c[i], 1, now);
        released = 1;
      }
      if (released)
        c[i] = c[--n], p[i] = p[n];
    }
  }
  free(c);
  free(p);
  return NULL;
}

static int resolve(void) {
  memset(&server_addr, 0, sizeof server_addr);
  server_addr.sin_family = AF_INET;
  server_addr.sin_port = htons((uint16_t)cfg.port);
  return inet_pton(AF_INET, cfg.host, &server_addr.sin_addr) == 1;
}

static int run_check(void) {
  if (!resolve())
    die("--host must be an IPv4 address");
  SSL_CTX *ctx = make_ctx(0);
  int fd = socket(AF_INET, SOCK_STREAM, 0);
  if (connect(fd, (struct sockaddr *)&server_addr, sizeof server_addr))
    die("connect failed");
  SSL *s = SSL_new(ctx);
  SSL_set_fd(s, fd);
  if (SSL_connect(s) != 1)
    die("handshake failed");
  const char *g = SSL_get0_group_name(s);
  printf("version=%s cipher=%s group=%s bytes_in=%lu bytes_out=%lu\n", SSL_get_version(s), SSL_get_cipher_name(s), g ? g : "?",
         (unsigned long)BIO_number_read(SSL_get_rbio(s)), (unsigned long)BIO_number_written(SSL_get_wbio(s)));
  int good = g && !strcasecmp(g, cfg.group);
  SSL_shutdown(s);
  SSL_free(s);
  close(fd);
  return good ? 0 : 4;
}

static int run_client(void) {
  signal(SIGPIPE, SIG_IGN);
  if (!resolve())
    die("--host must be an IPv4 address");
  if (cfg.rate <= 0)
    die("--rate must be positive");
  SSL_CTX *ctx = make_ctx(0);
  cworker *w = calloc((size_t)cfg.threads, sizeof *w);
  t_start = now_ns() + 200000000ULL;
  t_measure = t_start + (uint64_t)(cfg.warmup * 1e9);
  t_end = t_measure + (uint64_t)(cfg.windows * cfg.window * 1e9);
  cpustat sw[MAXWIN + 1];
  for (int i = 0; i < cfg.threads; i++) {
    w[i].id = i, w[i].ctx = ctx, w[i].win = calloc((size_t)cfg.windows, sizeof(wstats));
    pthread_create(&w[i].th, NULL, client_thread, &w[i]);
  }
  /* sample client CPU at window boundaries */
  for (int k = 0; k <= cfg.windows; k++) {
    uint64_t t = t_measure + (uint64_t)(k * cfg.window * 1e9);
    while (now_ns() < t)
      usleep(1000);
    sw[k] = read_stat();
  }
  for (int i = 0; i < cfg.threads; i++)
    pthread_join(w[i].th, NULL);

  FILE *out = stdout;
  if (cfg.out) {
    int fresh = access(cfg.out, F_OK) != 0;
    if (!(out = fopen(cfg.out, "a")))
      die("cannot open output");
    if (fresh)
      fputs("run_id,timestamp_utc,host,server,port,group,offered_per_s,threads,window,window_s,scheduled,successes,timeouts,"
            "errors,wrong_group,overload,achieved_per_s,failure_rate,p50_ns,p95_ns,p99_ns,p999_ns,max_ns,lag_p99_ns,"
            "bytes_per_handshake,client_cpu_user_pct,client_cpu_sys_pct,client_cpu_steal_pct\n",
            out);
  }
  char host[128] = "", ts[32];
  gethostname(host, sizeof host);
  time_t tt = time(NULL);
  strftime(ts, sizeof ts, "%Y-%m-%dT%H:%M:%SZ", gmtime(&tt));
  static wstats m;
  int worst = 0;
  for (int k = 0; k < cfg.windows; k++) {
    memset(&m, 0, sizeof m);
    for (int i = 0; i < cfg.threads; i++) {
      wstats *s = &w[i].win[k];
      m.scheduled += s->scheduled, m.ok += s->ok, m.timeouts += s->timeouts, m.errors += s->errors;
      m.wrong_group += s->wrong_group, m.overload += s->overload, m.bytes += s->bytes;
      for (unsigned b = 0; b < HBUCKETS; b++)
        m.lat[b] += s->lat[b], m.lag[b] += s->lag[b];
    }
    double u, sy, st;
    cpu_pct(sw[k], sw[k + 1], &u, &sy, &st);
    uint64_t failed = m.timeouts + m.errors + m.wrong_group + m.overload;
    double fr = m.scheduled ? (double)failed / (double)m.scheduled : 0;
    if (m.wrong_group)
      worst = 4;
    fprintf(out,
            "%s,%s,%s,%s,%d,%s,%.0f,%d,%d,%.3f,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64
            ",%.1f,%.6f,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%.0f,%.1f,%.1f,%.2f\n",
            cfg.run_id, ts, host, cfg.host, cfg.port, cfg.group, cfg.rate, cfg.threads, k + 1, cfg.window, m.scheduled, m.ok,
            m.timeouts, m.errors, m.wrong_group, m.overload, (double)m.ok / cfg.window, fr, hquant(m.lat, .50),
            hquant(m.lat, .95), hquant(m.lat, .99), hquant(m.lat, .999), hquant(m.lat, 1.0), hquant(m.lag, .99),
            m.ok ? (double)m.bytes / (double)m.ok : 0, u, sy, st);
  }
  if (out != stdout)
    fclose(out);
  return worst;
}

static void usage(void) {
  fprintf(stderr, "usage: tlsbench server|client|check [options]; see the comment at the top of tlsbench.c\n");
  exit(1);
}

int main(int argc, char **argv) {
  if (argc < 2)
    usage();
  cfg.mode = argv[1];
  static struct option o[] = {{"host", 1, 0, 'h'},    {"port", 1, 0, 'p'},       {"group", 1, 0, 'g'},   {"cert", 1, 0, 'c'},
                              {"key", 1, 0, 'k'},     {"threads", 1, 0, 't'},    {"rate", 1, 0, 'r'},    {"warmup", 1, 0, 'u'},
                              {"windows", 1, 0, 'K'}, {"window", 1, 0, 'w'},     {"out", 1, 0, 'o'},     {"run-id", 1, 0, 'i'},
                              {"timeout-ms", 1, 0, 'T'}, {"max-inflight", 1, 0, 'M'}, {0, 0, 0, 0}};
  int ch;
  optind = 2;
  while ((ch = getopt_long(argc, argv, "", o, NULL)) != -1) {
    switch (ch) {
    case 'h': cfg.host = optarg; break;
    case 'p': cfg.port = atoi(optarg); break;
    case 'g': cfg.group = optarg; break;
    case 'c': cfg.cert = optarg; break;
    case 'k': cfg.key = optarg; break;
    case 't': cfg.threads = atoi(optarg); break;
    case 'r': cfg.rate = atof(optarg); break;
    case 'u': cfg.warmup = atof(optarg); break;
    case 'K': cfg.windows = atoi(optarg); break;
    case 'w': cfg.window = atof(optarg); break;
    case 'o': cfg.out = optarg; break;
    case 'i': cfg.run_id = optarg; break;
    case 'T': cfg.timeout_ms = atoi(optarg); break;
    case 'M': cfg.max_inflight = atoi(optarg); break;
    default: usage();
    }
  }
  if (!cfg.group)
    usage();
  if (cfg.threads <= 0)
    cfg.threads = (int)sysconf(_SC_NPROCESSORS_ONLN);
  if (cfg.threads > MAXT || cfg.windows < 1 || cfg.windows > MAXWIN)
    usage();
  OPENSSL_init_ssl(OPENSSL_INIT_NO_LOAD_CONFIG, NULL);
  if (!strcmp(cfg.mode, "server")) {
    if (!cfg.cert || !cfg.key)
      usage();
    return run_server();
  }
  if (!cfg.host)
    usage();
  if (!strcmp(cfg.mode, "client"))
    return run_client();
  if (!strcmp(cfg.mode, "check"))
    return run_check();
  usage();
  return 1;
}

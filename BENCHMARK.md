# Benchmark: Rails `wishlists` vs Blood `blood-wishlist`

Measured 2026-12-30 on this machine, loopback only. Both apps serve the
same features from the same live data (8 users, 1 space, 74 wishes,
23 purchases — copies of the two real databases, never the originals).
The harness is in [`benchmark/`](benchmark/); raw numbers are in
[`benchmark/results.json`](benchmark/results.json),
[`benchmark/sizes_write.json`](benchmark/sizes_write.json) and
[`benchmark/scale.json`](benchmark/scale.json).

## TL;DR

| | Blood | Rails (development) | Rails (production) |
|---|---|---|---|
| Cold start to first `/up` 200 | **0.052 s** | 0.474 s (0.918 s first run) | 0.712 s |
| Median page load, authenticated | **0.8–1.2 ms** | 5.6–11.1 ms | 2.9–5.8 ms |
| Sign-in (form + POST, median) | **11.0 ms** | 144.2 ms | 138.2 ms |
| Throughput, `GET /wishes`, 20 clients | **1,421 req/s** | 76 req/s | 164 req/s |
| Idle memory (RSS) | **10.1 MiB** | 122.1 MiB | 148.7 MiB |
| Deploy footprint | **7.2 MiB binary** | 2.1 MiB app + 115 MiB gems + Ruby | same |
| SQL statements per page | ~45 (see audit) | **3–8 measured** | **3–8 measured** |

Blood is faster on every measured latency and uses roughly 1/13th the
memory. Rails issues far fewer SQL statements per page — its advantage
is query discipline, not speed. Both are comfortably fast for a family
app; the differences matter for a tiny host, a cold start, or a phone
on a slow connection, not for correctness.

## Environment

- Machine: `novacore`, x86_64, 24 CPUs, 30 GiB RAM, Linux 7.3.11.
- Rails: Ruby 4.0.10 (mise), Rails 8.1.4.1, Puma 8.2.1, 1 worker,
  3 threads (`config/puma.rb` default), SQLite. Development as
  `bin/dev` would run it; production with `db:prepare` +
  `assets:precompile` (as the `Dockerfile` build stage does) and
  `FORCE_SSL=false` (plain-HTTP LAN deployment, per the Rails README;
  the default `true` makes the session cookie `Secure`, so an HTTP
  client cannot sign in at all).
- Blood: pre-built `./blood_wishlist` (7.2 MiB), `BLOOD_ENV`
  development and production. The two differ only in seeding and
  email-dev behaviour, so their numbers are near-identical.
- Client: Python `requests` on the same host, loopback. Warm latency:
  10 warmup + 30 timed requests per endpoint. Concurrency: each
  client signed in first, then 20 requests per thread. Cold start:
  5 fresh processes per configuration, spawn to first `/up` 200.
- Account: `dana2@example.test` / `wishlists-dev-123` — the only
  account in the live databases still using the seed password.
  Concurrency clients used distinct `X-Forwarded-For` values, because
  both apps rate-limit sign-ins per visitor IP and 20 rapid sign-ins
  from one IP would measure the limiter, not the app.
- Caveat: the copied Rails database carries settings encrypted with
  the original server's secret, so `app_name` / `christmas_mode`
  fall back to defaults in the benchmark copies. This changes no
  timing materially. Blood's `storage/wishlist.sqlite3` and Rails'
  `storage/development.sqlite3` were never modified; the already
  running dev servers (Rails :3200, Blood :4200) were left alone.

## Cold startup

Time from process spawn to the first `200` on `GET /up`, 5 trials each.
`/up` is a cheap health check, so this measures process boot, not
first-page render.

| Config | Trials (s) | Median |
|---|---|---|
| Blood, development | 0.052, 0.052, 0.052, 0.052, 0.052 | **0.052** |
| Blood, production | 0.052 ×5 | **0.052** |
| Rails, development | 0.918, 0.474, 0.474, 0.472, 0.477 | 0.474 |
| Rails, production | 0.815, 0.713, 0.708, 0.712, 0.709 | 0.712 |

Blood boots in one poll interval — it is a single native binary that
opens the database, runs migrations, and listens. Rails' first trial
is slower because bootsnap builds its cache; steady-state boot is
still ~9–14× slower. Production boots slower than development here
because it eager-loads the whole app.

## Warm page latency

Median of 30 requests after 10 warmups, authenticated unless noted.
All responses were `200` (30/30) in every cell.

| Endpoint | Blood dev | Blood prod | Rails dev | Rails prod |
|---|---|---|---|---|
| `GET /up` (unauth) | 0.75 ms | 0.74 ms | 1.25 ms | 0.96 ms |
| `GET /users/sign_in/password` | 0.83 | 0.83 | 3.79 | 4.08 |
| `GET /` (Everyone) | 0.97 | 0.98 | 6.47 | 5.27 |
| `GET /wishes` (My list) | 0.97 | 1.00 | 11.07 | 5.79 |
| `GET /people/2` (Jim's list) | 1.03 | 1.02 | 8.65 | 4.35 |
| `GET /shopping` | 1.22 | 1.23 | 10.91 | 5.68 |
| `GET /account` | 0.80 | 0.85 | 5.59 | 2.88 |
| Static CSS | 0.84 | 0.76 | **0.45** | **0.42** |

p95 values were within ~1.4 ms of the median for Blood and within
~2× for Rails (production `/shopping` p95: 24.9 ms; development `/`
p95: 15.2 ms). The one place Rails wins is static assets: it serves
digested files from `public/assets` through the public file server,
while Blood reads the file from disk on every request after opening
the database and running migrations. Blood's authenticated pages are
all ~1 ms despite that fixed overhead, because the handler itself is
a handful of indexed SQLite lookups and string building, while Rails
pays for middleware, ActiveRecord, and ERB rendering.

### Sign-in and writes

| Action | Blood | Rails dev | Rails prod |
|---|---|---|---|
| Sign in: `GET` form + `POST` (median of 7) | **11.0 ms** | 144.2 ms | 138.2 ms |
| `POST /wishes` create (single sample) | 0.95 ms (303) | 4.96 ms (302) | — |

The sign-in gap is mostly password hashing, not the framework:
Blood uses Argon2id at 19,456 KiB / 2 iterations
(`util/crypto.blood`), Rails uses bcrypt at cost 12 (Devise
production default). Both are defensible; the Rails one is simply
slower per attempt. The write path itself is fast in both.

### Response sizes

Single sample, development. Same markup, different amounts of
framework chrome (Rails includes more head metadata / Turbo wiring).

| Page | Blood | Rails |
|---|---|---|
| `/` | 16,088 B | 18,122 B |
| `/wishes` | 94,227 B | 101,121 B |
| `/people/2` | 41,439 B | 45,371 B |
| `/shopping` | 53,345 B | 58,712 B |
| `/account` | 21,119 B | 29,568 B |
| `/users/sign_in/password` | 3,678 B | 5,009 B |

## Throughput under concurrency

`GET /wishes` (authenticated), 20 requests per client thread,
loopback. 0 errors in every run.

| Clients | Blood dev | Blood prod | Rails dev | Rails prod |
|---|---|---|---|---|
| 1 | 979 req/s | 1,008 req/s | 64 req/s | 50 req/s |
| 5 | 1,311 req/s | 1,310 req/s | 78 req/s | 149 req/s |
| 20 | 1,365 req/s | 1,421 req/s | 76 req/s | 164 req/s |
| Median at 20 clients | 10.8 ms | 10.6 ms | 256 ms | 134 ms |

Blood's throughput is bounded by the single Python client process
here (it stops scaling past 5 clients), so treat 1,421 req/s as a
floor for the server, not a ceiling. Rails is bounded by Puma's
3 threads and the GVL: development barely scales at all, production
roughly doubles from 1 to 20 clients. For a family app this is
irrelevant — 20 concurrent shoppers would be a record day — but the
shape (Blood scales with threads, Rails with workers) is real.
Adding `WEB_CONCURRENCY` workers would raise Rails' ceiling at the
cost of one process's memory per worker.

## Database calls

### Rails — measured

Counted from the `Completed … (N queries)` line in a debug-log run,
one request per endpoint, identical in development and production:

| Endpoint | Queries |
|---|---|
| `GET /up` | 0 (development; production does not log the health check at all) |
| `GET /users/sign_in/password` | 2 |
| `GET /` | 6 |
| `GET /wishes` | 5 |
| `GET /people/2` | 5 |
| `GET /shopping` | 8 |
| `GET /account` | 3 |

These stay flat as data grows: with 512 wishes on Jim's list,
`GET /people/2` still issues 5 queries (`includes(:purchases)`
eager load). Sessions are cookie-based, so authentication costs
no database round-trip.

### Blood — source audit

Blood has no query log, so these are counted from source
(`server/routes.blood`, `db/db.blood`, `auth/sessions.blood`,
`handlers/*`, `views/layout.blood`), for an authenticated request
with a valid session. They are estimates of statement executions,
not runtime traces.

Every request first runs `build_ctx` + dispatch:

- `migrate()` — **28 statements** (2 `PRAGMA`s + 26
  `CREATE … IF NOT EXISTS`) on *every* request, including `/up`.
- `session_lookup` (1) + `find_user` (1) for an authenticated
  request; `session_create` + `session_set_csrf` (2 writes) for a
  fresh visitor.
- `setup_gate_ok` → `setup_pending` (1 `SELECT COUNT(*) FROM users`).
- `html_page` flash handling: 2× `session_get` + 2× `session_set`,
  and each `session_get`/`session_set` re-runs `session_lookup`
  (6 statements total).
- `layout`: `christmas_mode` + `app_name` (2 settings reads) +
  `find_space` (1) + `photo_version_for` for the nav avatar (1).

That is **~41 statements of fixed overhead before the handler runs**,
plus view-rendered avatar lookups (one `photo_version_for` per
person card / buyer chip). Handler data queries on top:

| Endpoint | Handler queries (seed data) |
|---|---|
| `/` | 4: `space_users`, `user_wishes`, `user_purchases`, `space_list_counts` (one aggregate query) |
| `/wishes` | 3: `user_wishes`, `received_gifts`, `space_users` |
| `/people/2` | 3 + **1 per wish** (`wish_status` → `purchases_for_wish`): ~15 at 12 wishes, ~515 at 512 |
| `/shopping` | Loop: `user_purchases` re-run per other person, `find_wish` per purchase per person, plus `find_wish` again inside `purchase_cost_cents` — quadratic in people × purchases |
| Unauthenticated `/up` | 30–31 (28 migrate + session create + CSRF write), no handler SQL |

So Blood trades Rails' query discipline for simplicity: fewer
framework layers, but a fixed ~41-statement tax on every page and
per-row lookups where Rails eager-loads. On this 74-wish dataset
SQLite absorbs it easily (~1 ms pages); `/shopping` and
`/people/:id` are the two handlers worth fixing first if data ever
grows large.

### Scaling: 512 wishes on one list

Added 500 synthetic wishes to Jim (id 2) in isolated copies.

| `GET /people/2` | Median | p95 | Bytes |
|---|---|---|---|
| Blood | **8.57 ms** | 8.86 ms | 1,658,055 |
| Rails dev | 143.4 ms | 167.9 ms | 1,803,487 |

Rails stayed at 5 queries but view rendering took 148 ms of the
180 ms total — it renders 1.8 MB of HTML with ERB. Blood issued
~515 statements and still finished 17× faster, because the
statements are single-index lookups and the view is string
interpolation. Query *count* is not the same as time.

## Binary, disk, and memory

Rails makes no binary; its footprint is a Ruby runtime plus a gem
tree. Measured with `du` on this machine (gems and the Ruby install
are shared across all of the user's apps, so per-app attribution
uses only the gems in this app's production lockfile):

| | Blood | Rails |
|---|---|---|
| Executable | **7,530,904 B (7.2 MiB)**, stripped ELF, links only `libc` + `libm` | none — `ruby` (62 MiB binary) + Puma |
| App source | 908 KiB | 2.1 MiB |
| Static assets | 308 KiB (`assets/` + `public/`) | 1.9 MiB precompiled `public/assets` (dev source: `node_modules` 24 MiB) |
| Framework / runtime | built in | **115 MiB** of production-locked gems (99 gems; largest: thruster 14 MiB, prism/openssl/nokogiri ~11 MiB each, puma 8.8 MiB, sqlite3 5.4 MiB) + Ruby 4.0.10 install 885 MiB shared |
| Deploy total (per-app, excl. shared Ruby) | **~7.9 MiB** | ~119 MiB |
| Build | `blood build` clean: **6.1 s** | `bundle install` + `npm ci` + `assets:precompile` (incremental precompile: 1.3 s); no single build artifact |

A Docker image (the Rails deploy) bundles its own slim Ruby plus
the gems, so its size is larger than the per-app row above; it was
not built for this benchmark. Blood deploys as the one binary plus
its `assets/`/`public/` folders and a SQLite file.

Memory (RSS, process tree including Puma master + worker for Rails,
sampled after warmup):

| | Idle | Under load (20-client `/wishes` run) |
|---|---|---|
| Blood dev | **10.1 MiB** | 10.7 MiB |
| Blood prod | **10.1 MiB** | 10.6 MiB |
| Rails dev | 122.1 MiB | 157.5 MiB |
| Rails prod | 148.7 MiB | 198.5 MiB |

Blood's footprint is flat because it holds no connection pool,
cache, or loaded framework; Rails grows with its pool and GC.
At family scale both fit anywhere, but Blood can run on a host
with ~10× less RAM headroom, and a second Puma worker would cost
another ~150 MiB while a second Blood process costs ~10 MiB.

## Verdict

- **Speed, cold start, memory, disk, build time: Blood, by a wide
  margin.** ~1 ms pages, 52 ms boot, 10 MiB RSS, a 7.2 MiB binary.
- **Database discipline: Rails.** 3–8 measured queries per page
  with eager loading, versus Blood's ~41-statement fixed tax plus
  per-row lookups. This is the one axis where Rails is clearly
  better, and it is invisible at current data sizes.
- **Sign-in latency is a hash-policy difference**, not a framework
  one (Argon2id 2 iterations vs bcrypt cost 12).
- For this app — a handful of families, tens of wishes, one SQLite
  file — either is fast enough that users will never notice. Blood
  wins on operational footprint; Rails wins on query structure and
  ecosystem. If Blood's data ever grows (or `/shopping` gets a
  second family of hundreds), the first fixes are: hoist
  `migrate()` out of the request path, batch `wish_status` lookups,
  and rewrite `handle_shopping`'s nested loops.

## Reproduce

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood build   # in this repo; 6.1 s clean

# Harness (Python 3 + requests; Ruby 4.0.10 via mise on PATH for Rails).
# Uses only isolated copies under /tmp/opencode/bench/run — the real
# databases and the running dev servers are untouched.
cd /tmp/opencode/bench
python3 benchmark.py cold     # 5 fresh processes per config
python3 benchmark.py latency  # warm latency + sign-in + idle memory
python3 benchmark.py load     # concurrency on GET /wishes
python3 benchmark.py queries  # Rails query counts from a debug log
python3 sizes_write.py        # response sizes + POST /wishes
python3 scale.py              # GET /people/2 with 512 wishes
```

`benchmark.py` expects the harness and this repo at their current
paths (`/tmp/opencode/bench`, `../blood-wishlist`); adjust the
`BENCH`, `BLOOD_DIR`, `RAILS_SRC` constants at the top if yours
differ.

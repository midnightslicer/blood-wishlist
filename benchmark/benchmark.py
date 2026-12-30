#!/usr/bin/env python3
"""Rails vs Blood benchmark for wishlists / blood-wishlist.

Isolated copies only: Blood via BLOOD_DB_PATH, Rails via rsynced app
copies with their own storage/. Original DBs / dev servers untouched.
User: dana2@example.test / wishlists-dev-123 (the only account in the
live DBs still using the seed password).
"""
import json, os, re, shutil, signal, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

BENCH = Path("/tmp/opencode/bench")
BLOOD_DIR = Path("/home/drh/Work/hearth-suite/blood-wishlist")
RAILS_SRC = Path("/home/drh/Work/hearth-suite/wishlists")
RUBY_BIN = "/home/drh/.local/share/mise/installs/ruby/4.0.10/bin"
ENV = dict(os.environ, PATH=RUBY_BIN + ":" + os.environ["PATH"])
EMAIL, PASSWORD = "dana2@example.test", "wishlists-dev-123"
SECRET = "testbench-secret-key-base-for-local-benchmark-only-1234567890"
OUT = BENCH / "results.json"
results = {}


def pct(xs, p):
    if not xs: return None
    s = sorted(xs); k = (len(s) - 1) * p / 100.0
    f, c = int(k), min(int(k) + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def stats(xs):
    return {"n": len(xs), "median_ms": round(statistics.median(xs), 3),
            "mean_ms": round(statistics.mean(xs), 3),
            "p95_ms": round(pct(xs, 95), 3), "p99_ms": round(pct(xs, 99), 3),
            "min_ms": round(min(xs), 3), "max_ms": round(max(xs), 3)}


def log(msg): print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def wait_up(port, proc, timeout=90):
    """Poll /up; return seconds from spawn to first 200, or None."""
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if proc.poll() is not None: return None
        try:
            if requests.get(f"http://127.0.0.1:{port}/up", timeout=2).status_code == 200:
                return time.perf_counter() - t0
        except requests.RequestException: pass
        time.sleep(0.05)
    return None


def stop(proc, pidfile=None):
    try:
        if pidfile and Path(pidfile).exists():
            subprocess.run(["kill", Path(pidfile).read_text().strip()], check=False)
    except Exception: pass
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=10)
        except subprocess.TimeoutExpired: proc.kill()
    # reap stray puma children on this port's copy
    time.sleep(0.3)


def rss_of_tree(root_pid):
    """Sum VmRSS (KiB) of a process and its descendants."""
    kids = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            ppid = int((p / "stat").read_text().split()[3])
            kids.setdefault(ppid, []).append(int(p.name))
        except Exception: pass
    total, stack = 0, [root_pid]
    while stack:
        pid = stack.pop()
        try:
            m = re.search(r"VmRSS:\s*(\d+)", (Path(f"/proc/{pid}/status").read_text()))
            if m: total += int(m.group(1))
        except Exception: pass
        stack += kids.get(pid, [])
    return total / 1024.0  # MiB


def fresh_blood_db(name):
    dst = BENCH / "run" / f"{name}.sqlite3"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RAILS_SRC.parent / "blood-wishlist/storage/wishlist.sqlite3", dst)
    return dst


def fresh_rails_db(env, src_db):
    app = BENCH / "run" / f"rails-{env}"
    if app.exists(): shutil.rmtree(app)
    subprocess.run(["rsync", "-a", "--exclude", ".git", "--exclude", "node_modules",
                    "--exclude", "log", "--exclude", "tmp", "--exclude", "storage",
                    "--exclude", "vendor", "--exclude", ".bundle",
                    str(RAILS_SRC) + "/", str(app) + "/"], check=True, env=ENV)
    (app / "storage").mkdir(exist_ok=True)
    shutil.copyfile(src_db, app / "storage" / ("development.sqlite3" if env == "development"
                                               else "production.sqlite3"))
    return app


def prepare_production(app):
    """db:prepare + assets:precompile, as the Dockerfile build stage does."""
    envx = {**ENV, "RAILS_ENV": "production", "SECRET_KEY_BASE": SECRET,
            "SECRET_KEY_BASE_DUMMY": "1"}
    subprocess.run(["bundle", "exec", "rails", "db:prepare"], cwd=app, env=envx,
                   check=True, capture_output=True)
    subprocess.run(["bundle", "exec", "rails", "assets:precompile"], cwd=app, env=envx,
                   check=True, capture_output=True)


def start_blood(port, env, db):
    return subprocess.Popen([str(BLOOD_DIR / "blood_wishlist")],
        cwd=BLOOD_DIR, env={**os.environ, "PORT": str(port), "BLOOD_DB_PATH": str(db),
                            "BLOOD_ENV": env, "SECRET_KEY_BASE": SECRET},
        stdout=open(BENCH / f"run-blood-{env}.log", "ab"), stderr=subprocess.STDOUT)


def start_rails(port, env, app, log_level=None):
    pidfile = BENCH / f"run-rails-{env}.pid"
    envx = {**ENV, "PORT": str(port), "RAILS_ENV": env, "PIDFILE": str(pidfile),
            "SECRET_KEY_BASE": SECRET}
    if env == "production":
        envx["FORCE_SSL"] = "false"  # plain-http LAN deployment, per README
    if log_level: envx["RAILS_LOG_LEVEL"] = log_level
    proc = subprocess.Popen(["bundle", "exec", "rails", "server", "-b", "127.0.0.1", "-p", str(port)],
        cwd=app, env=envx, stdout=open(BENCH / f"run-rails-{env}.log", "ab"), stderr=subprocess.STDOUT)
    return proc, pidfile


def sign_in(port, ip=None):
    # Distinct X-Forwarded-For per client: both apps rate-limit sign-ins
    # per visitor IP, and 20 rapid sign-ins from one IP would measure the
    # limiter instead of the app.
    s = requests.Session()
    hdr = {"X-Forwarded-For": ip} if ip else {}
    r = s.get(f"http://127.0.0.1:{port}/users/sign_in/password", timeout=10, headers=hdr)
    m = re.search(r'name="authenticity_token" value="([^"]+)"', r.text)
    if not m: raise RuntimeError(f"no CSRF token (status {r.status_code})")
    r = s.post(f"http://127.0.0.1:{port}/users/sign_in",
                data={"user[email]": EMAIL, "user[password]": PASSWORD,
                      "authenticity_token": m.group(1), "user[remember_me]": "0"},
                timeout=10, allow_redirects=False, headers=hdr)
    if r.status_code not in (200, 303): raise RuntimeError(f"sign_in {r.status_code}")
    return s


def timed_get(session, url, timeout=15):
    t0 = time.perf_counter()
    r = session.get(url, timeout=timeout)
    return (time.perf_counter() - t0) * 1000, r


def discover_asset(port, session):
    _, r = timed_get(session, f"http://127.0.0.1:{port}/wishes")
    m = re.search(r'href="(/assets/[^"]+\.css)"', r.text)
    if m: return m.group(1)
    return "/assets/application.css"


def measure_latency(name, port, auth_session):
    endpoints = [
        ("GET /up (unauth)", f"http://127.0.0.1:{port}/up", None),
        ("GET /users/sign_in/password (unauth)", f"http://127.0.0.1:{port}/users/sign_in/password", None),
        ("GET / (Everyone, auth)", f"http://127.0.0.1:{port}/", auth_session),
        ("GET /wishes (My list, auth)", f"http://127.0.0.1:{port}/wishes", auth_session),
        ("GET /people/2 (Jim's list, auth)", f"http://127.0.0.1:{port}/people/2", auth_session),
        ("GET /shopping (auth)", f"http://127.0.0.1:{port}/shopping", auth_session),
        ("GET /account (auth)", f"http://127.0.0.1:{port}/account", auth_session),
        ("GET static CSS", f"http://127.0.0.1:{port}{discover_asset(port, auth_session)}", None),
    ]
    out = {}
    for label, url, sess in endpoints:
        for _ in range(10):  # warmup
            try: timed_get(sess or requests.Session(), url)
            except requests.RequestException: pass
        times, codes = [], {}
        for _ in range(30):
            try:
                ms, r = timed_get(sess or requests.Session(), url)
                times.append(ms); codes[r.status_code] = codes.get(r.status_code, 0) + 1
            except requests.RequestException as e: codes[str(e)] = codes.get(str(e), 0) + 1
        out[label] = {**stats(times), "statuses": codes}
        log(f"  {name} {label}: median {out[label]['median_ms']}ms p95 {out[label]['p95_ms']}ms {codes}")
    return out


def measure_signin(port):
    times = []
    for _ in range(7):
        s = requests.Session()
        t0 = time.perf_counter()
        r = s.get(f"http://127.0.0.1:{port}/users/sign_in/password", timeout=10)
        m = re.search(r'name="authenticity_token" value="([^"]+)"', r.text)
        s.post(f"http://127.0.0.1:{port}/users/sign_in",
               data={"user[email]": EMAIL, "user[password]": PASSWORD,
                     "authenticity_token": m.group(1), "user[remember_me]": "0"},
               timeout=15, allow_redirects=False)
        times.append((time.perf_counter() - t0) * 1000)
    return stats(times)


def measure_concurrency(name, port, url, levels=(1, 5, 20), per_thread=20):
    out = {}
    for conc in levels:
        sessions = [sign_in(port, ip=f"10.0.0.{i + 1}") for i in range(conc)]
        def work(i):
            ts = []
            for _ in range(per_thread):
                try: ts.append(timed_get(sessions[i], url)[0])
                except requests.RequestException: ts.append(None)
            return ts
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=conc) as ex:
            all_ts = list(ex.map(work, range(conc)))
        wall = time.perf_counter() - t0
        flat = [t for ts in all_ts for t in ts if t is not None]
        out[str(conc)] = {**stats(flat), "total_requests": conc * per_thread,
                          "errors": conc * per_thread - len(flat),
                          "requests_per_sec": round(len(flat) / wall, 1)}
        log(f"  {name} concurrency={conc} {url}: {out[str(conc)]['requests_per_sec']} req/s median {out[str(conc)]['median_ms']}ms")
    return out


def rails_query_counts(name, port, app, env):
    """Debug-log run: count SQL per request from the Completed line.
    Development logs to log/development.log; production logs to stdout."""
    logf = BENCH / f"run-rails-{env}.log" if env == "production" else app / "log" / f"{env}.log"
    def offset(): return logf.stat().st_size if logf.exists() else 0
    def measure(label, url, sess):
        before = offset()
        _, r = timed_get(sess, url)
        chunk = ""
        for _ in range(30):  # wait for the Completed line to flush
            time.sleep(0.1)
            chunk = logf.read_bytes()[before:].decode(errors="replace") if logf.exists() else ""
            if "Completed " in chunk: break
        cm = re.search(r"Completed .*?\((\d+) queries", chunk)
        sql_lines = re.findall(r"^\s*(?:\w+ Load|Insert|Update|Delete|Create|.*?: SELECT|.*?: INSERT|.*?: UPDATE|.*?: DELETE)", chunk, re.M)
        return {"status": r.status_code, "queries_completed_line": int(cm.group(1)) if cm else None,
                "sql_log_lines": len(sql_lines), "sql_lines": sql_lines[:40]}
    s = sign_in(port)
    return {
        "GET /up": measure("up", f"http://127.0.0.1:{port}/up", requests.Session()),
        "GET /users/sign_in/password": measure("signin-form", f"http://127.0.0.1:{port}/users/sign_in/password", requests.Session()),
        "GET /": measure("home", f"http://127.0.0.1:{port}/", s),
        "GET /wishes": measure("wishes", f"http://127.0.0.1:{port}/wishes", s),
        "GET /people/2": measure("people", f"http://127.0.0.1:{port}/people/2", s),
        "GET /shopping": measure("shopping", f"http://127.0.0.1:{port}/shopping", s),
        "GET /account": measure("account", f"http://127.0.0.1:{port}/account", s),
    }


def main():
    global results
    if OUT.exists():
        try: results = json.loads(OUT.read_text())
        except Exception: results = {}
    only = sys.argv[1:] or ["all"]
    def want(*names): return "all" in only or any(n in only for n in names)

    # ---- cold startup: 5 fresh processes per config ----
    if want("cold"):
        results["cold_startup"] = {}
        for env, port in [("development", 4211), ("production", 4212)]:
            times = []
            for trial in range(5):
                db = fresh_blood_db(f"cold-blood-{env}-{trial}")
                proc = start_blood(port, env, db)
                t = wait_up(port, proc)
                stop(proc)
                times.append(round(t, 3) if t is not None else None)
                log(f"BLOOD {env} cold trial {trial}: {times[-1]}s")
            results["cold_startup"][f"blood-{env}"] = times
        for env, port, src in [("development", 3211, RAILS_SRC / "storage/development.sqlite3"),
                               ("production", 3212, RAILS_SRC / "storage/development.sqlite3")]:
            app = fresh_rails_db(env, src)
            if env == "production":
                prepare_production(app)
            times = []
            for trial in range(5):
                proc, pidfile = start_rails(port, env, app)
                t = wait_up(port, proc, timeout=120)
                stop(proc, pidfile)
                times.append(round(t, 3) if t is not None else None)
                log(f"RAILS {env} cold trial {trial}: {times[-1]}s")
            results["cold_startup"][f"rails-{env}"] = times

    # ---- warm latency + sign-in + memory (idle, then under load) ----
    if want("latency"):
        results["latency"] = {}; results["signin"] = {}; results["memory"] = {}
        for env, port in [("development", 4221), ("production", 4222)]:
            db = fresh_blood_db(f"lat-blood-{env}")
            proc = start_blood(port, env, db)
            try:
                assert wait_up(port, proc), "blood did not come up"
                time.sleep(1)
                results["memory"][f"blood-{env}"] = {"idle_mib": round(rss_of_tree(proc.pid), 1)}
                sess = sign_in(port)
                results["latency"][f"blood-{env}"] = measure_latency(f"blood-{env}", port, sess)
                results["signin"][f"blood-{env}"] = measure_signin(port)
            finally: stop(proc)
        for env, port, src in [("development", 3221, RAILS_SRC / "storage/development.sqlite3"),
                               ("production", 3222, RAILS_SRC / "storage/development.sqlite3")]:
            app = fresh_rails_db(env, src)
            if env == "production":
                prepare_production(app)
            proc, pidfile = start_rails(port, env, app)
            try:
                assert wait_up(port, proc, timeout=120), "rails did not come up"
                time.sleep(1)
                # puma forks a worker; find it via pidfile (master) and children
                master = int(Path(pidfile).read_text().strip())
                results["memory"][f"rails-{env}"] = {"idle_mib": round(rss_of_tree(master), 1)}
                sess = sign_in(port)
                results["latency"][f"rails-{env}"] = measure_latency(f"rails-{env}", port, sess)
                results["signin"][f"rails-{env}"] = measure_signin(port)
            finally: stop(proc, pidfile)

    # ---- concurrency: GET /wishes (authenticated) ----
    if want("load"):
        results["concurrency_wishes"] = {}
        for env, port in [("development", 4231), ("production", 4232)]:
            db = fresh_blood_db(f"load-blood-{env}")
            proc = start_blood(port, env, db)
            try:
                assert wait_up(port, proc)
                results["concurrency_wishes"][f"blood-{env}"] = \
                    measure_concurrency(f"blood-{env}", port, f"http://127.0.0.1:{port}/wishes")
                results["memory"][f"blood-{env}-under-load"] = {"mib": round(rss_of_tree(proc.pid), 1)}
            finally: stop(proc)
        for env, port, src in [("development", 3231, RAILS_SRC / "storage/development.sqlite3"),
                               ("production", 3232, RAILS_SRC / "storage/development.sqlite3")]:
            app = fresh_rails_db(env, src)
            if env == "production":
                prepare_production(app)
            proc, pidfile = start_rails(port, env, app)
            try:
                assert wait_up(port, proc, timeout=120)
                results["concurrency_wishes"][f"rails-{env}"] = \
                    measure_concurrency(f"rails-{env}", port, f"http://127.0.0.1:{port}/wishes")
                master = int(Path(pidfile).read_text().strip())
                results["memory"][f"rails-{env}-under-load"] = {"mib": round(rss_of_tree(master), 1)}
            finally: stop(proc, pidfile)

    # ---- Rails query counts (debug log, separate run) ----
    if want("queries"):
        results["rails_queries"] = {}
        for env, port, src in [("development", 3241, RAILS_SRC / "storage/development.sqlite3"),
                               ("production", 3242, RAILS_SRC / "storage/development.sqlite3")]:
            app = fresh_rails_db(env, src)
            if env == "production":
                prepare_production(app)
            proc, pidfile = start_rails(port, env, app, log_level="debug")
            try:
                assert wait_up(port, proc, timeout=120)
                results["rails_queries"][f"rails-{env}"] = rails_query_counts(f"rails-{env}", port, app, env)
                log(f"queries rails-{env}: " + json.dumps({k: v['queries_completed_line'] for k, v in results['rails_queries'][f'rails-{env}'].items()}))
            finally: stop(proc, pidfile)

    OUT.write_text(json.dumps(results, indent=2))
    log(f"wrote {OUT}")


if __name__ == "__main__":
    main()

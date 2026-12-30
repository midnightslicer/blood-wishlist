#!/usr/bin/env python3
import json, re, shutil, subprocess, sys, time
from pathlib import Path
import requests
sys.path.insert(0, "/tmp/opencode/bench")
from benchmark import (BENCH, BLOOD_DIR, RAILS_SRC, ENV, EMAIL, PASSWORD, SECRET,
                       fresh_blood_db, fresh_rails_db, prepare_production,
                       start_blood, start_rails, wait_up, stop, sign_in, timed_get)

out = {}
# Blood
port = 4241
db = fresh_blood_db("sizes-blood")
proc = start_blood(port, "development", db)
try:
    assert wait_up(port, proc)
    s = sign_in(port)
    rows = {}
    for label, url in [("/", "/"), ("/wishes", "/wishes"), ("/people/2", "/people/2"),
                       ("/shopping", "/shopping"), ("/account", "/account"),
                       ("/users/sign_in/password", "/users/sign_in/password"),
                       ("/assets/application.css", "/assets/application.css")]:
        ms, r = timed_get(s if "sign_in" not in url and "assets" not in url else requests.Session(), f"http://127.0.0.1:{port}{url}")
        rows[label] = {"status": r.status_code, "bytes": len(r.content), "ms": round(ms, 3)}
    # write: create a wish via form CSRF
    _, r = timed_get(s, f"http://127.0.0.1:{port}/wishes")
    fm = re.search(r'<form[^>]*action="/wishes"[^>]*>(.*?)</form>', r.text, re.S)
    tok = re.search(r'name="authenticity_token" value="([^"]+)"', fm.group(1)).group(1)
    t0 = time.perf_counter()
    r = s.post(f"http://127.0.0.1:{port}/wishes",
               data={"wish[name]": "BENCHMARK-WISH", "wish[price]": "12.34",
                     "wish[link]": "", "wish[quantity]": "1", "authenticity_token": tok},
               allow_redirects=False, timeout=10)
    ms_post = round((time.perf_counter() - t0) * 1000, 3)
    _, r2 = timed_get(s, f"http://127.0.0.1:{port}/wishes")
    rows["POST /wishes (create)"] = {"status": r.status_code, "ms": ms_post,
                                     "visible_after": "BENCHMARK-WISH" in r2.text}
    out["blood-development"] = rows
    print("blood", json.dumps(rows))
finally:
    stop(proc)

# Rails development
port = 3241
app = fresh_rails_db("development", RAILS_SRC / "storage/development.sqlite3")
proc, pidfile = start_rails(port, "development", app)
try:
    assert wait_up(port, proc, timeout=120)
    s = sign_in(port)
    rows = {}
    for label, url in [("/", "/"), ("/wishes", "/wishes"), ("/people/2", "/people/2"),
                       ("/shopping", "/shopping"), ("/account", "/account"),
                       ("/users/sign_in/password", "/users/sign_in/password")]:
        ms, r = timed_get(s if "sign_in" not in url else requests.Session(), f"http://127.0.0.1:{port}{url}")
        rows[label] = {"status": r.status_code, "bytes": len(r.content), "ms": round(ms, 3)}
    _, r = timed_get(s, f"http://127.0.0.1:{port}/wishes")
    fm = re.search(r'<form[^>]*action="/wishes"[^>]*>(.*?)</form>', r.text, re.S)
    tok = re.search(r'name="authenticity_token" value="([^"]+)"', fm.group(1)).group(1)
    t0 = time.perf_counter()
    r = s.post(f"http://127.0.0.1:{port}/wishes",
               data={"wish[name]": "BENCHMARK-WISH", "wish[price]": "12.34",
                     "wish[link]": "", "wish[quantity]": "1", "authenticity_token": tok},
               allow_redirects=False, timeout=10)
    ms_post = round((time.perf_counter() - t0) * 1000, 3)
    _, r2 = timed_get(s, f"http://127.0.0.1:{port}/wishes")
    rows["POST /wishes (create)"] = {"status": r.status_code, "ms": ms_post,
                                     "visible_after": "BENCHMARK-WISH" in r2.text}
    out["rails-development"] = rows
    print("rails-dev", json.dumps(rows))
finally:
    stop(proc, pidfile)
Path("/tmp/opencode/bench/sizes_write.json").write_text(json.dumps(out, indent=2))

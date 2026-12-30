#!/usr/bin/env python3
"""Scale test: 500 extra wishes on Jim (id 2), then GET /people/2."""
import json, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, "/tmp/opencode/bench")
from benchmark import (BENCH, RAILS_SRC, fresh_blood_db, fresh_rails_db,
                       start_blood, start_rails, wait_up, stop, sign_in, timed_get)

def add_wishes(db_path, kind, n=500):
    c = sqlite3.connect(db_path)
    if kind == "blood":
        c.executemany(
            "INSERT INTO wishes (user_id, name, price_cents, link, quantity, changed_at, removed_at, created_at, updated_at, position) VALUES (2, ?, 1999, NULL, 1, NULL, NULL, 1798000000, 1798000000, ?)",
            [(f"Scale wish {i}", 100 + i) for i in range(n)])
    else:
        c.executemany(
            'INSERT INTO wishes (user_id, name, price_cents, link, quantity, changed_at, removed_at, created_at, updated_at, position) VALUES (2, ?, 1999, NULL, 1, NULL, NULL, ?, ?, ?)',
            [(f"Scale wish {i}", "2026-12-30 00:00:00", "2026-12-30 00:00:00", 100 + i) for i in range(n)])
    c.commit(); c.close()

def bench(label, port, sess, path, n=15):
    for _ in range(3): timed_get(sess, f"http://127.0.0.1:{port}{path}")
    ts = [timed_get(sess, f"http://127.0.0.1:{port}{path}")[0] for _ in range(n)]
    ts.sort()
    return {"median_ms": round(ts[len(ts)//2], 3), "p95_ms": round(ts[int(len(ts)*0.95)-1] if len(ts)*0.95 >= 1 else ts[-1], 3),
            "bytes": len(timed_get(sess, f"http://127.0.0.1:{port}{path}")[1].content)}

out = {}
port = 4242
db = fresh_blood_db("scale-blood"); add_wishes(db, "blood")
proc = start_blood(port, "development", db)
try:
    assert wait_up(port, proc)
    s = sign_in(port)
    out["blood-development-512-wishes"] = {
        "GET /people/2": bench("blood", port, s, "/people/2"),
        "GET /": bench("blood", port, s, "/"),
        "GET /wishes": bench("blood", port, s, "/wishes"),
    }
    print("blood", json.dumps(out["blood-development-512-wishes"]))
finally: stop(proc)

port = 3242
app = fresh_rails_db("development", RAILS_SRC / "storage/development.sqlite3")
add_wishes(app / "storage/development.sqlite3", "rails")
proc, pidfile = start_rails(port, "development", app)
try:
    assert wait_up(port, proc, timeout=120)
    s = sign_in(port)
    out["rails-development-512-wishes"] = {
        "GET /people/2": bench("rails", port, s, "/people/2"),
        "GET /": bench("rails", port, s, "/"),
        "GET /wishes": bench("rails", port, s, "/wishes"),
    }
    print("rails", json.dumps(out["rails-development-512-wishes"]))
finally: stop(proc, pidfile)
Path("/tmp/opencode/bench/scale.json").write_text(json.dumps(out, indent=2))

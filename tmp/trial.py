#!/usr/bin/env python3
"""Trial of `islandmail-node backup` on a store of about 2 GB. python3 trial.py room | build | tests | trial
Everything is made up and local. "plain": the command as it is; "wal": the same, and a write waits once for a long read."""
import argparse
import http.client
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join("crates", "islandmail-node", "src")
TESTS = ["backup_copies_a_live_wal_store_encrypted_at_rest", "a_stuck_wal_holds_up_one_call_not_each", "a_full_wal_is_emptied_while_reads_go_on",
         "busy_readers_do_not_let_the_wal_grow"]
BEFORE, AFTER, LIMIT = 120, 180, 2400  # seconds of mail without a backup, at most after it, and at most for it
results = {}


def note(key, value):
    results[key] = value
    print("RESULT %s: %s" % (key, json.dumps(value)), flush=True)
    with open("trial.json", "w") as f:
        json.dump(results, f, indent=1)


def room():
    for d in ("/usr/local/lib/android", "/usr/share/dotnet", "/opt/ghc", "/usr/local/.ghcup", "/opt/hostedtoolcache/CodeQL"):
        shutil.rmtree(d, ignore_errors=True)
    print("free: %d GB" % (shutil.disk_usage("/").free // 10**9))


def build():
    """Both release builds; meanwhile v0.1.1's own code writes the store."""
    src = os.path.join("old", SRC)
    shutil.copy(os.path.join(HERE, "fill.rs"), os.path.join(src, "fill.rs"))
    with open(os.path.join(src, "main.rs"), "a") as f:
        f.write("\n#[cfg(test)]\nmod fill;\n")
    env = dict(os.environ, FILL_N="150000", FILL_LOCAL="20", FILL_DAYS="17", FILL_BEHIND="0", FILL_WORDS="1600", FILL_OUT=os.path.abspath("stores"))
    with open("fill.log", "w") as log:
        fill = subprocess.Popen(["cargo", "test", "--release", "--locked", "-p", "islandmail-node", "fill_stores", "--", "--ignored", "--nocapture"],
                                cwd="old", env=env, stdout=log, stderr=subprocess.STDOUT)
    os.makedirs("bin", exist_ok=True)
    for name in ("plain", "wal"):
        subprocess.run(["cargo", "build", "--release", "--locked", "-p", "islandmail-node"], cwd=name, check=True)  # each in its own folder
        shutil.copy(name + "/target/release/islandmail-node", "bin/" + name)
    with open("bin/plain", "rb") as a, open("bin/wal", "rb") as b:
        if a.read() == b.read():
            sys.exit("twice the same program")
    code = fill.wait()
    with open("fill.log") as f:
        print(f.read()[-2500:])
    for host in ("east", "west"):  # only the first node takes part
        shutil.rmtree(os.path.join("stores", host), ignore_errors=True)
        os.makedirs(os.path.join("stores", host))
    print("free: %d GB" % (shutil.disk_usage(".").free // 10**9))
    sys.exit(code)


def tests():
    """The tests of the command and of the log; then the one of the stuck log beside the code without the remedy, where it must fail."""
    env = dict(os.environ, CARGO_TARGET_DIR=os.path.abspath("target"))
    cargo = lambda names: subprocess.run(["cargo", "test", "--locked", "-p", "islandmail-node", "--", *names], cwd="wal", env=env, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True)
    with_it = cargo(TESTS)
    print(with_it.stdout[-5000:])
    good = with_it.returncode == 0 and all(t + " ... ok" in with_it.stdout for t in TESTS)
    store = os.path.join("wal", SRC, "store.rs")
    with open(store) as f:
        kept = f.read()
    shutil.copy(os.path.join(HERE, "plain_store.rs"), store)
    without = cargo(TESTS[1:2])
    with open(store, "w") as f:
        f.write(kept)
    print(without.stdout[-2500:])
    fails = TESTS[1] + " ... FAILED" in without.stdout
    print("RESULT tests: pass with the remedy: %s; the one of the stuck log fails without it: %s" % (good, fails))
    sys.exit(not (good and fails))


def trial():
    sys.path.insert(0, HERE)
    import load
    import psutil
    with open("stores/seeds.json") as f:
        seeds = json.load(f)
    work = os.environ["RUNNER_TEMP"]
    bins = {n: os.path.abspath("bin/" + n) for n in ("plain", "wal")}

    def place(data, label):
        a = argparse.Namespace(data=data, client=os.path.abspath("old/clients/islandmail.py"), new_client=os.path.abspath("wal/clients/islandmail.py"), work=work)
        r = load.Run(a, "check", label, bins[label], seeds)
        r.prepare()
        return r

    def into_slow(pid):
        subprocess.run(["sudo", "sh", "-c", "echo %d > /sys/fs/cgroup/slow/cgroup.procs" % pid], check=True)

    def query(r, host, sql):
        p = subprocess.run([bins["wal"], "query", r.path(host + ".json"), sql], capture_output=True, text=True)
        if p.returncode:
            return [["error", (p.stdout + p.stderr)[-300:]]]
        return [json.loads(l) for l in p.stdout.splitlines() if l]

    def backup(r, label, dest, slow=False):
        p = subprocess.Popen(["sh", "-c", 'read go; exec "$@"', "sh", bins[label], "backup", r.path("main.json"), dest], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if slow:
            into_slow(p.pid)
        t, seen = time.monotonic(), {}
        p.stdin.write("go\n")
        p.stdin.close()
        proc = psutil.Process(p.pid)
        while p.poll() is None and time.monotonic() - t < LIMIT:
            try:
                io = proc.io_counters()
                with open("/proc/%d/status" % p.pid) as f:
                    peak = next((int(l.split()[1]) // 1000 for l in f if l.startswith("VmHWM")), None)
                seen = {"read_mb": io.read_chars // 10**6, "written_mb": io.write_chars // 10**6, "peak_memory_mb": peak or seen.get("peak_memory_mb")}
            except (psutil.Error, OSError):
                pass
            time.sleep(0.25)
        took = time.monotonic() - t
        if p.poll() is None:
            p.terminate()
        out = p.stdout.read()[-300:]
        return {"s": round(took, 1), "code": p.wait(), "said": out, **seen, "size_mb": os.path.getsize(dest) // 10**6 if os.path.exists(dest) else None}

    def restore(r, copy, name):
        """A new data folder with the copy and the key put back, and a config that differs only in folder and port."""
        os.makedirs(r.path(name, "mail.nobackup"), mode=0o700)
        shutil.move(copy, r.path(name, "mail.sqlite"))
        shutil.copy(r.path("main", "mail.nobackup", "store.key"), r.path(name, "mail.nobackup", "store.key"))
        with open(r.path("main.json")) as f:
            cfg = json.load(f)
        r.api[name] = load.free_port()
        cfg.update(data_dir=r.path(name), api_listen="127.0.0.1:%d" % r.api[name])
        with open(r.path(name + ".json"), "w") as f:
            json.dump(cfg, f)

    def same_store(r, a, b):
        """Whether two stores that nobody writes to hold the same: the definitions, and the number of rows of each table."""
        schema = "SELECT type, name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        tables = [x[1] for x in query(r, a, schema) if x[0] == "table"]
        count = "SELECT " + ", ".join('(SELECT count(*) FROM "%s")' % t for t in tables)
        ca, cb = query(r, a, count), query(r, b, count)
        return {"definitions": query(r, a, schema) == query(r, b, schema), "tables": len(tables), "rows": sum(x for x in ca[0] if isinstance(x, int)), "same_rows": ca == cb,
                "same_ids": query(r, a, "SELECT id, env_id FROM messages ORDER BY id") == query(r, b, "SELECT id, env_id FROM messages ORDER BY id"),
                "integrity": query(r, b, "PRAGMA integrity_check")[:3]}

    def post(r, host, name, body, timeout=120):
        t = time.monotonic()
        c = http.client.HTTPConnection("127.0.0.1", r.api[host], timeout=timeout)
        try:
            c.request("POST", "/api/messages", json.dumps(body), {"Authorization": "Bearer " + r.token(name), "Content-Type": "application/json"})
            answer = c.getresponse()
            text = answer.read()
            return time.monotonic() - t, answer.status in (200, 201), text[:200].decode(errors="replace")
        except (OSError, http.client.HTTPException) as e:
            return time.monotonic() - t, False, type(e).__name__
        finally:
            c.close()

    def works(r, name, label):
        """Does a node start from this folder, show mail and take mail?"""
        try:
            _, up = r.start_node(name, bins[label], 4)
        except RuntimeError as e:
            return {"starts": False, "said": str(e)[-700:]}
        took, ok, _ = load.get(r.api[name], "/api/messages?to_me=1&latest=5", r.token("lab.a20"), timeout=60)
        sent = post(r, name, "lab.a20", {"to": "lab.a06", "thread": "after", "mode": "members", "text": "written after the restore"})
        r.stop_node(name)
        return {"starts": True, "s": round(up, 1), "list": ok, "send": sent[1], "said": "" if sent[1] else sent[2]}

    def empty(folder):
        for x in ("main", "restored", "stale"):
            shutil.rmtree(folder.path(x), ignore_errors=True)

    # A store that is already up to date, for all that follows.
    r = place("stores", "plain")
    _, up = r.start_node("main", bins["plain"], 4)
    r.stop_node("main")
    note("first start after v0.1.1", {"s": round(up, 1), "store_mb": os.path.getsize(r.path("main", "mail.sqlite")) // 10**6, "folder": sorted(os.listdir(r.path("main")))})
    os.makedirs("base/east"), os.makedirs("base/west")
    shutil.move(r.path("main"), "base/main")
    shutil.rmtree("stores/main")

    # The disk at full speed: beside an idle node, then with the node stopped.
    r = place("base", "plain")
    r.start_node("main", bins["plain"], 4)
    time.sleep(5)
    note("fast disk, node running", backup(r, "plain", r.path("running.sqlite")))
    r.stop_node("main")
    note("files after the stop", sorted(os.listdir(r.path("main"))))
    note("fast disk, node stopped", backup(r, "plain", r.path("stopped.sqlite")))
    note("files after a backup of a stopped store", sorted(os.listdir(r.path("main"))))
    os.remove(r.path("running.sqlite"))
    restore(r, r.path("stopped.sqlite"), "restored")
    note("the copy of the stopped store", same_store(r, "main", "restored"))
    note("a node from it", works(r, "restored", "plain"))
    empty(r)

    # A slow disk (10 MB/s to and from it) and 500 MB of memory for the node and the backup together, while mail comes in.
    def slow_disk(label):
        r = place("base", label)
        r.main, _ = r.start_node("main", bins[label], 4)
        r.slow()
        t0, sends, lists, wal, over = time.monotonic(), [], [], [], threading.Event()
        words = load.WORDS

        def sender(k):
            rng, n = random.Random(k), 0
            while not over.is_set():
                n += 1
                mark, at = "trial-%d-%d" % (k, n), time.monotonic() - t0
                text = " ".join([mark] + [rng.choice(words) for _ in range(800)])
                took, ok, said = post(r, "main", "lab.a%02d" % (k + 6), {"to": "lab.a%02d" % (k + 11), "thread": "trial", "mode": "members", "text": text})
                sends.append((at, took, ok, mark, "" if ok else said))
                over.wait(0.1)

        def lister():
            while not over.is_set():
                at = time.monotonic() - t0
                took, ok, _ = load.get(r.api["main"], "/api/messages?to_me=1&latest=20", r.token("lab.a20"), timeout=120)
                lists.append((at, took, ok, "", ""))
                over.wait(2)

        def sizes():
            while not over.is_set():
                wal.append((time.monotonic() - t0, r.wal_mb()))
                over.wait(0.5)

        threads = [threading.Thread(target=f, args=x) for f, x in [(sender, (k,)) for k in range(4)] + [(lister, ()), (sizes, ())]]
        for t in threads:
            t.start()
        time.sleep(BEFORE)
        begun = time.monotonic() - t0
        copied = backup(r, label, r.path("slow.sqlite"), slow=True)
        ended = time.monotonic() - t0
        while time.monotonic() - t0 < ended + AFTER and (time.monotonic() - t0 < ended + 60 or r.wal_mb() > 8):
            time.sleep(1)
        over.set()
        for t in threads:
            t.join()

        def told(rows, a, b):
            took = sorted(x[1] for x in rows if a <= x[0] < b)
            if not took:
                return None
            return {"n": len(took), "median_s": round(statistics.median(took), 2), "p95_s": round(took[int(len(took) * 0.95)], 2), "longest_s": round(took[-1], 2),
                    "over_1_s": sum(x > 1 for x in took), "over_4_s": sum(x > 4 for x in took), "failed": sum(not x[2] for x in rows if a <= x[0] < b)}

        spans = {"before": (0, begun), "during": (begun, ended), "after": (ended, 1e9)}
        note("slow disk, %s" % label, {"backup": copied, "sends": {k: told(sends, *v) for k, v in spans.items()}, "lists": {k: told(lists, *v) for k, v in spans.items()},
             "log_mb": {k: max((m for t, m in wal if v[0] <= t < v[1]), default=None) for k, v in spans.items()}, "log_mb_at_the_end": wal[-1][1], "s_after_it_until_the_log_was_small": next((round(t - ended, 1) for t, m in wal if t >= ended and m < 8), None),
             "log_mb_every_30_s": [m for t, m in wal[::60]], "said": sorted({x[4] for x in sends if x[4]})[:3]})

        # The node dies, its log stays. Is every message in the copy that was confirmed before it began, and no gap?
        r.main.kill()
        r.main.wait()
        note("files after a kill, %s" % label, {x: os.path.getsize(r.path("main", x)) for x in sorted(os.listdir(r.path("main"))) if x.startswith("mail.sqlite")})
        note("fast disk, node killed, %s" % label, backup(r, label, r.path("killed.sqlite")))
        shutil.copy(r.path("slow.sqlite"), r.path("again.sqlite"))
        restore(r, r.path("slow.sqlite"), "restored")
        ids = "SELECT id, env_id FROM messages ORDER BY id"
        marks = "SELECT substr(text, 1, instr(text, ' ') - 1) FROM messages WHERE thread = 'trial'"
        live, copy = query(r, "main", ids), query(r, "restored", ids)
        have = {x[0] for x in query(r, "restored", marks)}
        note("the copy made meanwhile, %s" % label, {
            "messages": len(copy), "in the live store at the end": len(live), "the live store's first ones, without a gap": copy == live[:len(copy)],
            "confirmed before it began": sum(x[2] and x[0] + x[1] < begun for x in sends), "of these missing": sum(x[2] and x[0] + x[1] < begun and x[3] not in have for x in sends),
            "integrity": query(r, "restored", "PRAGMA integrity_check")[:3]})
        note("a node from it, %s" % label, works(r, "restored", label))
        # What if the copy is put over the old store, and the old store's log is still beside it?
        os.replace(r.path("again.sqlite"), r.path("main", "mail.sqlite"))
        note("over the old store, its log still there, %s" % label, works(r, "main", label))
        note("and its integrity, %s" % label, query(r, "main", "PRAGMA integrity_check")[:3])
        shutil.rmtree(r.work, ignore_errors=True)


    for label in ("plain", "wal"):
        try:
            slow_disk(label)
        except Exception:  # noqa: BLE001 - the other build is still worth measuring
            note("stopped, %s" % label, traceback.format_exc()[-1500:])
            for p in psutil.Process().children(recursive=True):
                p.kill()


{"room": room, "build": build, "tests": tests, "trial": trial}[sys.argv[1]]()

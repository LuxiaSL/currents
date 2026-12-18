#!/usr/bin/env python3
"""Trial: converting a large store to one row per set of readers. python3 sets_trial.py room | build | trial. Everything is made up and local."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join("crates", "islandmail-node", "src")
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
    shutil.copy(os.path.join(HERE, "fill.rs"), os.path.join("old", SRC, "fill.rs"))
    with open(os.path.join("old", SRC, "main.rs"), "a") as f:
        f.write("\n#[cfg(test)]\nmod fill;\n")
    shutil.copy(os.path.join(HERE, "sets.rs"), os.path.join("new", SRC, "sets_trial.rs"))
    with open(os.path.join("new", SRC, "store.rs"), "a") as f:
        f.write("\n#[cfg(test)]\n#[path = \"sets_trial.rs\"]\nmod sets_trial;\n")
    # The program under trial first: if it does not compile, that is known after minutes.
    p = subprocess.run(["cargo", "test", "--release", "--locked", "-p", "islandmail-node", "--lib", "--no-run"], cwd="new", stderr=subprocess.PIPE, text=True)
    found = re.search(r"\((target/release/deps/[^)]+)\)", p.stderr)
    if p.returncode or not found:
        sys.exit(p.stderr[-6000:])
    shutil.copy(os.path.join("new", found.group(1)), "sets")
    env = dict(os.environ, FILL_N=os.environ.get("FILL_N", "70000"), FILL_LOCAL="20", FILL_DAYS="17", FILL_BEHIND="0", FILL_WORDS="1600", FILL_OUT=os.path.abspath("stores"))
    p = subprocess.run(["cargo", "test", "--release", "--locked", "-p", "islandmail-node", "fill_stores", "--", "--ignored", "--nocapture"], cwd="old", env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(p.stdout[-1500:])
    sys.exit(p.returncode)


def program(what, data, slow=False, until=None, **env):
    """Runs one of the functions of sets.rs; `until(line, seconds since it)`: kills it then. Returns its lines."""
    p = subprocess.Popen(["sh", "-c", 'read go; exec "$@"', "sh", "./sets", "--ignored", "--exact", "--nocapture", "store::sets_trial::" + what], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, SETS_STORE=os.path.join(data, "mail.sqlite"), **env))
    if slow:
        slow_disk(p.pid)
    p.stdin.write("go\n")
    p.stdin.close()
    lines, seen = [], [None, 0.0]

    def read():
        for l in p.stdout:
            lines.append(l.rstrip())
            seen[0], seen[1] = l, time.monotonic()
    t = threading.Thread(target=read)
    t.start()
    killed = False
    while p.poll() is None:
        if until and seen[0] and until(seen[0], time.monotonic() - seen[1]):
            p.kill()
            killed = True
            break
        time.sleep(0.01)
    code = p.wait()
    t.join()
    said = [re.sub(r"^.*?(STEP|LOOK) ", "", l) for l in lines if "STEP " in l or "LOOK " in l]
    if killed:
        return {"killed after": said}
    if code or not any("1 passed" in l for l in lines):
        raise SystemExit("%s ended with %s: %s" % (what, code, "\n".join(lines)[-3000:]))
    return json.loads(said[0]) if what == "look" else said


def slow_disk(pid):
    """10 MB/s from and to the disk, and 500 MB of memory with the file cache."""
    dev = os.stat(".").st_dev
    block = os.path.realpath("/sys/dev/block/%d:%d" % (os.major(dev), os.minor(dev)))
    if os.path.exists(os.path.join(block, "partition")):
        block = os.path.dirname(block)
    with open(os.path.join(block, "dev")) as f:
        disk = f.read().strip()
    steps = ["cd /sys/fs/cgroup", "echo '+io +memory' > cgroup.subtree_control", "mkdir -p slow", "echo '%s rbps=10000000 wbps=10000000' > slow/io.max" % disk,
             "echo 500M > slow/memory.max", "echo %d > slow/cgroup.procs" % pid, "sync", "echo 1 > /proc/sys/vm/drop_caches", "cat slow/io.max"]
    print("slow disk:", subprocess.run(["sudo", "sh", "-ec", "\n".join(steps)], check=True, capture_output=True, text=True).stdout.strip(), flush=True)


def files(data):
    return {f: "%d MB" % (os.path.getsize(os.path.join(data, f)) // 10**6) for f in sorted(os.listdir(data)) if f.startswith("mail.sqlite")}


def fresh(source, name):
    shutil.rmtree(name, ignore_errors=True)
    shutil.copytree(source, name)
    return name


def trial():
    lists = lambda x: {k: x[k] for k in ("readers", "rooms", "threads", "rows", "lists", "messages", "held")}
    base = "stores/main"
    note("today's program converts the v0.1 store", program("today", base))
    want = program("look", base, SETS_LAYOUT="old")
    note("the lists before", want)
    note("files before", files(base))
    data = fresh(base, "work")
    note("undisturbed, fast disk", program("convert", data))
    got = program("look", data, SETS_LAYOUT="new", SETS_SOUND="1")
    note("the lists after", got)
    note("the same as before", lists(got) == lists(want))
    note("files after", files(data))
    # Back to today's program on that store, which writes 50 messages; both layouts are there then. And forward again.
    note("today's program on the converted store", program("today", data, SETS_ADD="50"))
    a, b = program("look", data, SETS_LAYOUT="old"), program("look", data, SETS_LAYOUT="new")
    note("both layouts agree after its 50 messages", [lists(a) == lists(b), a["messages"] - want["messages"], a, b])
    note("forward again", program("convert", data))
    note("still the same", lists(program("look", data, SETS_LAYOUT="new", SETS_SOUND="1")) == lists(a))
    points = {"while the new table is filled": lambda l, s: "STEP sets of the grants" in l and s > 0.3, "right after the commit": lambda l, s: "STEP commit" in l,
              "while room_vis is dropped": lambda l, s: "STEP commit" in l and s > 0.2, "between the two old tables": lambda l, s: "STEP dropped room_vis" in l}
    for name, until in points.items():
        data = fresh(base, "work")
        note("killed " + name, program("convert", data, until=until))
        note("files then", files(data))
        if name == "right after the commit":
            half = fresh(data, "half")
            note("today's program on what is left", program("today", half))
            note("its lists are right", lists(program("look", half, SETS_LAYOUT="old")) == lists(want))
            shutil.rmtree(half)
        note("the next start", program("convert", data))
        got = program("look", data, SETS_LAYOUT="new", SETS_SOUND="1")
        note("the same as before, integrity, old names left", [lists(got) == lists(want), got["integrity"], got["old_names_left"]])
    data = fresh(base, "work")
    note("undisturbed, slow disk, 500 MB of memory", program("convert", data, slow=True))
    got = program("look", data, SETS_LAYOUT="new")
    note("the same as before", lists(got) == lists(want))


{"room": room, "build": build, "trial": trial}[sys.argv[1]]()

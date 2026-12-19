"""How long a read takes while other nodes are being answered: an old build against a new one, in turn.

Node A holds a made-up store. PEERS nodes with limited trust, all of the new build, sync with it every second. The same
reads are timed twice: before the peers start, and while they ask. Only A's build differs between the runs."""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from two_nodes import Network, wait_for  # noqa: E402

PEERS = ["P%d" % i for i in range(1, 7)]
DAYS = 20
READ = "/api/messages?limit=50"


def source(path, pattern):
    with open(os.path.join(ROOT, "crates", path)) as f:
        return re.search(pattern, f.read(), re.S).group(1)


def fill(net, rows, reader):
    # A store in the clear, as the node takes it over (and encrypts it) when it first opens it.
    schema = source("islandmail-node/src/store.rs", r'const SCHEMA: &str = "(.*?)\n";')
    assert "\\" not in schema, "the schema has escapes"
    version = int(source("islandmail-core/src/versions.rs", r"pub const STORE: i64 = (\d+);"))
    folder = os.path.join(net.work, "data-A")
    os.makedirs(folder, mode=0o700)
    path = os.path.join(folder, "mail.sqlite")
    db = sqlite3.connect(path)
    db.executescript(schema)
    audience = json.dumps([reader] + [net.pub[p] for p in PEERS])
    now = time.time()
    with db:
        for i in range(rows):
            at = now - 86400 * (1 + DAYS * (rows - i) / rows)
            ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".%03dZ" % (i % 1000)
            db.execute("INSERT INTO messages (id, env_id, day, ts, sender, sender_sub, recipient, thread, mode, text,"
                       " parents, received, audience, node) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (i + 1, "%064x" % (i + 1), ts[:10], ts, "t.alice", "t.alice", "t.alice", "made-up-%d" % (i % 50),
                        "members", "made-up mail %d" % i, "[]", int(at * 1000), audience, net.pub["A"]))
            db.execute("INSERT INTO envelopes (id, env) VALUES (?,?)", (i + 1, json.dumps({"made_up": "x" * 600})))
        # A node refuses a store that holds mail but no trust list it once accepted: the one before the list A starts with.
        db.execute("INSERT INTO local_trust VALUES (1, ?, ?)", (net.pub["A"], json.dumps(
            {"v": 1, "network": net.id, "seq": 1, "members": [], "nodes": []})))
    db.execute("PRAGMA user_version = %d" % version)
    db.close()
    os.chmod(path, 0o600)


def cpu(node):
    # Seconds of processor time NODE's process has used.
    pid = next(v.pid for v in vars(node).values() if isinstance(v, subprocess.Popen))
    with open("/proc/%d/stat" % pid) as f:
        part = f.read().rsplit(")", 1)[1].split()
    return (int(part[11]) + int(part[12])) / os.sysconf("SC_CLK_TCK")


def read(net):
    # One read by alice: how long it took, and its answer. A token is good for one call; making it is not timed.
    ask = urllib.request.Request("http://127.0.0.1:%d%s" % (net.api["A"], READ),
                                 headers={"Authorization": "Bearer " + net.token("A")})
    start = time.monotonic()
    with urllib.request.urlopen(ask, timeout=120) as r:
        body = r.read()
    return time.monotonic() - start, body


def timed(net, seconds):
    # Two readers side by side for SECONDS: every read's time, the failed reads, and A's processor time a second.
    took, failed, end = [], [], time.monotonic() + seconds

    def reader():
        while time.monotonic() < end:
            try:
                took.append(read(net)[0])
            except OSError as e:
                failed.append(str(e))
            time.sleep(0.1)

    began, used = time.monotonic(), cpu(net.nodes["A"])
    threads = [threading.Thread(target=reader) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    took.sort()
    return {"reads": len(took), "failed": len(failed), "median_ms": round(1000 * took[len(took) // 2]),
            "p95_ms": round(1000 * took[int(len(took) * 0.95)]), "slowest_ms": round(1000 * took[-1]),
            "over_1s": sum(t > 1 for t in took), "cores": round((cpu(net.nodes["A"]) - used) / (time.monotonic() - began), 2)}


def run(label, build, a, number):
    work = os.path.join(a.workdir, "%d-%s" % (number, label))
    os.makedirs(work)
    hosts = ["A"] + PEERS
    net = Network(a.new, work, {"A": ["t.alice"], **{p: ["t." + p.lower()] for p in PEERS}}, 1,
                  trusts={"A": hosts, **{p: ["A", p] for p in PEERS}}, bins={"A": build})
    net.trust("A", hosts, seq=2, scoped=PEERS)
    fill(net, a.rows, net.agent("A", "t.alice")["id"])
    try:
        # The first opening encrypts the store, which may take longer than the 30 s a start waits.
        a_node = net.nodes["A"]
        if not a_node.start():
            wait_for(lambda: a_node.proc.poll() is not None or a_node._up(), timeout=180)
            if not a_node._up():
                sys.exit("node A did not open the made-up store (ended with: %s); see its log" % a_node.proc.poll())
        found = len(re.findall(rb"made-up mail \d+", read(net)[1]))
        print("%s: a read finds %d made-up mails" % (label, found), flush=True)
        assert found, "the reads would measure an empty answer"
        quiet = timed(net, 15)
        assert net.start(*PEERS), "a peer did not start"
        time.sleep(5)
        busy = timed(net, a.seconds)
    finally:
        net.stop()
    for name, r in (("quiet", quiet), ("asked", busy)):
        print(json.dumps({"run": number, "build": label, "when": name, **r}), flush=True)
    return label, quiet, busy


def main():
    ap = argparse.ArgumentParser()
    for name in ("old", "new", "workdir"):
        ap.add_argument("--" + name, required=True, type=os.path.abspath)
    ap.add_argument("--rows", type=int, default=60000)
    ap.add_argument("--seconds", type=int, default=45)
    ap.add_argument("--rounds", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.workdir)
    builds = [("old", a.old), ("new", a.new)]
    done = []
    for r in range(a.rounds):
        for label, build in builds if r % 2 == 0 else builds[::-1]:
            done.append(run(label, build, a, len(done) + 1))
    print("\nbuild  slowest quiet  slowest asked  p95 asked  over 1 s  cores quiet  cores asked")
    for label, q, b in done:
        print("%-5s  %10d ms  %10d ms  %6d ms  %8d  %11.2f  %11.2f" % (
            label, q["slowest_ms"], b["slowest_ms"], b["p95_ms"], b["over_1s"], q["cores"], b["cores"]))
    # Without this the peers asked for nothing, and the numbers say nothing about them.
    if any(b["cores"] < q["cores"] + 0.2 for _, q, b in done):
        sys.exit("VOID: in some run the peers gave node A no work")


if __name__ == "__main__":
    main()

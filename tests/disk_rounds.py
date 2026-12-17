#!/usr/bin/env python3
"""Rounds of two_machines.py on one machine, its files on the machine's own disk, on NFS, and on NFS over a slow line."""
import os
import statistics
import subprocess
import sys
import time

SLOW = ["tc qdisc add dev lo root handle 1: prio bands 4",
        "tc qdisc add dev lo parent 1:4 handle 40: netem delay 15ms",
        "tc filter add dev lo parent 1:0 protocol ip prio 1 u32 match ip dport 2049 0xffff flowid 1:4",
        "tc filter add dev lo parent 1:0 protocol ip prio 1 u32 match ip sport 2049 0xffff flowid 1:4"]


def writes(folder):
    # What one small write with fsync takes there.
    ms = []
    with open(os.path.join(folder, "probe"), "wb") as f:
        for _ in range(200):
            t = time.perf_counter()
            f.write(b"x" * 4096)
            f.flush()
            os.fsync(f.fileno())
            ms.append(1000 * (time.perf_counter() - t))
    return "median %.1f ms, slowest %.1f" % (statistics.median(ms), max(ms))


def one(kind, folder, i):
    base = os.path.join(folder, "%s-%d" % (kind, i))
    sides = {s: os.path.join(base, s) for s in ("left", "right")}
    for d in sides.values():
        os.makedirs(d, mode=0o700)
    print("==== %s %d: a small write takes %s" % (kind, i, writes(base)), flush=True)
    opts = ["--bin", "bin/islandmail-node", "--islandmail", "clients/islandmail.py"]
    keys = os.path.join(base, "keys")
    subprocess.run([sys.executable, "tests/two_machines.py", "keys", keys, *opts], check=True)
    running = {}
    for s in ("left", "right"):
        out = open(os.path.join("/tmp", "%s-%d-%s.txt" % (kind, i, s)), "w+")
        running[s] = subprocess.Popen([sys.executable, "tests/stuck.py", "run", keys, s, *opts, "--mb", "100", "--secs", "10"],
                                      env={**os.environ, "TMPDIR": sides[s]}, stdout=out, stderr=subprocess.STDOUT), out
        time.sleep(0 if s == "right" else 8)  # as on the cluster: the left node is there first
    for s, (p, out) in running.items():
        try:
            code = p.wait(400)
        except subprocess.TimeoutExpired:
            p.kill()
            code = "none within 400 s"
        out.seek(0)
        text = out.read()
        stuck = text.count("STUCK")
        print("%s %s: exit %s, %d stuck calls" % (kind, s, code, stuck), flush=True)
        print(text if stuck or code else "\n".join(x for x in text.splitlines() if x.startswith(("PASS", "FAIL"))), flush=True)
    return stuck


for i in range(2):
    one("own-disk", "/tmp", i)
for i in range(4):
    one("network-disk", "/mnt/disk", i)
for c in SLOW:
    subprocess.run(["sudo", *c.split()], check=True)
for i in range(5):
    one("slow-network-disk", "/mnt/disk", i)

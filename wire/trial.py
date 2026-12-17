#!/usr/bin/env python3
"""How long a line takes over the wire, and what a break does. Made-up lines only.

  trial.py ask WORK NAME...     the side that opens: a line to each every 0.1 s, a long one every 5 s; then the numbers
  trial.py answer WORK NAME...  the other side: sends every line back, and cuts its own network three times
  trial.py line ask|answer LOG  the program at each end (started by the two above)
"""
import json
import os
import signal
import statistics
import subprocess
import sys
import threading
import time

SECS = 210


def put(log, **what):
    log.write(json.dumps(what) + "\n")
    log.flush()


def line(role, path):
    n = 0
    if os.path.exists(path):
        with open(path) as f:
            n = max([json.loads(x).get("n", -1) for x in f] or [-1]) + 1
    log, lock = open(path, "a"), threading.Lock()
    put(log, start=time.time())
    if role == "answer":
        for text in sys.stdin:
            came = time.time()
            m = json.loads(text)
            sys.stdout.write(json.dumps({**m, "u": came, "v": time.time()}) + "\n")
            sys.stdout.flush()
        return put(log, stop=time.time())

    def listen():
        for text in sys.stdin:
            m = json.loads(text)
            with lock:
                put(log, n=m["n"], t=m["t"], u=m["u"], v=m["v"], w=time.time(), long=len(text) > 5000)
        with lock:
            put(log, stop=time.time())
        os._exit(0)
    threading.Thread(target=listen, daemon=True).start()
    while True:
        try:
            sys.stdout.write(json.dumps({"n": n, "t": time.time(), "x": "x" * (20_000 if n % 50 == 49 else 120)}) + "\n")
            sys.stdout.flush()
        except OSError:
            time.sleep(60)
        n += 1
        time.sleep(0.1)


def say(what, values):
    v = sorted(values)
    print("  %-34s middle %4.0f ms, 99 of 100 under %4.0f, worst %4.0f, of %d" % (
        what, 1000 * statistics.median(v), 1000 * v[int(0.99 * (len(v) - 1))], 1000 * v[-1], len(v)), flush=True)


def ask(work, names):
    procs = []
    for name in names:
        procs.append(subprocess.Popen([os.path.join(work, "window", "islandmail"), "live", "open", name, "--with", name, "--again", "--",
                                       sys.executable, os.path.abspath(__file__), "line", "ask", os.path.join(work, name + ".log")]))
    logs = [os.path.join(work, name + ".log") for name in names]
    end = time.time() + 600
    while not all(map(os.path.exists, logs)) and time.time() < end:
        time.sleep(0.5)
    time.sleep(SECS)
    for name, log in zip(names, logs):
        with open(log) as f:
            rows = [json.loads(x) for x in f]
        lines = [r for r in rows if "n" in r]
        best = min(lines, key=lambda r: (r["w"] - r["t"]) - (r["v"] - r["u"]))
        clock = ((best["u"] - best["t"]) + (best["v"] - best["w"])) / 2  # how far the other clock is ahead
        print("%s:" % name)
        say("window to %s" % name, [r["u"] - r["t"] - clock for r in lines if not r["long"]])
        say("%s to window" % name, [r["w"] - r["v"] + clock for r in lines if not r["long"]])
        say("20,000 characters, one way", [r["u"] - r["t"] - clock for r in lines if r["long"]])
        for a, b in zip(lines, lines[1:]):
            if b["w"] - a["w"] > 1:
                stop = next((r["stop"] for r in rows if "stop" in r and a["w"] <= r["stop"] <= b["w"]), None)
                print("  quiet for %.1f s%s" % (b["w"] - a["w"], ", the connection was lost after %.1f s" % (stop - a["w"]) if stop else
                                               ", the connection held"), flush=True)
    for p in procs:
        p.send_signal(signal.SIGINT)
    time.sleep(3)


def cut(secs, how):
    def do(*args):
        subprocess.run(["sudo", *args], check=True)
    if how == "swallowed":
        for way in ("OUTPUT", "INPUT"):
            do("iptables", "-I", way, "!", "-i" if way == "INPUT" else "-o", "lo", "-j", "DROP")
        time.sleep(secs)
        do("iptables", "-F")
    else:
        do("ip", "link", "set", "far", "down")
        time.sleep(secs)
        do("ip", "link", "set", "far", "up")
        do("ip", "route", "add", "default", "via", "10.9.9.1")


def answer(work, names):
    procs = []
    for name in names:
        log = os.path.join(work, name + ".log")
        end = time.time() + 600
        while time.time() < end:
            p = subprocess.Popen([os.path.join(work, name, "islandmail"), "live", "join", "window/" + name, "--again", "--",
                                  sys.executable, os.path.abspath(__file__), "line", "answer", log])
            while p.poll() is None and not os.path.exists(log):
                time.sleep(0.2)
            if os.path.exists(log):
                break
            time.sleep(1)
        procs.append(p)
    time.sleep(40)
    for secs, how in (10, "swallowed"), (3, "swallowed"), (10, "unplugged"):
        print("cut for %d s, %s" % (secs, how), flush=True)
        cut(secs, how)
        time.sleep(40)
    for p in procs:
        p.wait(200)


if sys.argv[1] == "line":
    line(sys.argv[2], sys.argv[3])
else:
    {"ask": ask, "answer": answer}[sys.argv[1]](os.path.abspath(sys.argv[2]), sys.argv[3:])

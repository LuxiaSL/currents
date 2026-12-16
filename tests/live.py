#!/usr/bin/env python3
"""Live connections between two hosts on loopback, every key a throwaway made here.

  python3 tests/live.py --bin target/debug/islandmail-node --islandmail clients/islandmail.py [--workdir DIR]

Hosts: "a" (alice), "b" (bob, carol), "m" (also trusted with the name bob). Checks: the other agent hears of an open connection by mail and it starts only once it
joins; 20 MB arrive unchanged and in order; both ways through a program; an agent that was not named, and one that may
only read, get nowhere, nor does another trusted node's agent that takes bob's name later; close, a killed program and a node taken off the trust file end it at both sides within
seconds, and the end says whether everything went through; mail stays quick beside a stream at full speed.
"""
import hashlib
import os
import statistics
import subprocess
import sys
import threading
import time

from two_nodes import Network, check, report, req, suite_args, wait_for


def main():
    a, work = suite_args("islandmail")
    net = Network(a.bin, work, {"a": ["alice"], "b": ["bob", "carol"], "m": ["bob"]}, 3, a.islandmail,
                  trusts={"m": ["a", "m"]})  # m does not know the real bob, or it would refuse to certify another
    procs = []

    def live(h, who, *args, **kw):
        # A client process on a live connection; its notices are collected in p.said.
        p = subprocess.Popen([sys.executable, a.islandmail, "--as", who, "live", *args], stdin=subprocess.PIPE,
                             stdout=kw.pop("stdout", subprocess.PIPE), stderr=subprocess.PIPE, env=net.env(h), cwd=work, **kw)
        p.said = []

        def listen():
            for line in p.stderr:
                p.said.append(line.decode().strip())
        p.listener = threading.Thread(target=listen, daemon=True)
        p.listener.start()
        procs.append(p)
        return p

    def says(p, text, timeout=20):
        return wait_for(lambda: any(text in s for s in list(p.said)), timeout=timeout, every=0.02)

    def ended(p, timeout=20):
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            return None
        p.listener.join(5)
        return code

    def pair(name, *way):
        # alice opens NAME to bob, and he joins.
        x = live("a", "alice", "open", name, *way)
        says(x, "waiting for bob")
        y = live("b", "bob", "join", "alice/" + name)
        check("%s: both are connected" % name, says(x, "connected with bob")[0] and says(y, "connected with alice")[0],
              "%r %r" % (x.said, y.said))
        return x, y

    try:
        net.start()
        for h, who in (("a", "alice"), ("b", "bob"), ("b", "carol")):
            net.client(h, "--as", who, "whoami")
        known = lambda h, who, name: name in str(req("GET", net.api[h], "/api/agents", net.token(h, who))[1])  # noqa: E731
        wait_for(lambda: known("a", "alice", "bob") and known("a", "alice", "carol") and known("b", "bob", "alice"), timeout=30)

        # One way, a lot of bytes, both ends through.
        data = os.urandom(20_000_000)
        x = live("a", "alice", "open", "bytes", "--to", "bob")
        check("an open connection waits", says(x, "alice/bytes is open; waiting for bob")[0], str(x.said))
        got, t = wait_for(lambda: "islandmail live join alice/bytes" in net.client("b", "--as", "bob", "read")[1], timeout=20)
        check("bob hears of it by mail, with the command", bool(got), "%.1fs" % t)
        z = live("b", "carol", "join", "alice/bytes")
        check("carol, who was not named, is refused", ended(z) == 1 and "no live connection" in str(z.said), str(z.said))
        y = live("b", "bob", "join", "alice/bytes")
        says(x, "connected")
        rc, out = net.client("a", "live")
        check("alice sees who is connected", "alice/bytes  with bob since " in out and ", you send;" in out, out)
        start = time.time()
        threading.Thread(target=lambda: (x.stdin.write(data), x.stdin.close()), daemon=True).start()
        out = y.stdout.read()
        check("20 MB arrive unchanged", hashlib.sha256(out).digest() == hashlib.sha256(data).digest(),
              "%d bytes, %.0f MB/s" % (len(out), len(out) / 1e6 / (time.time() - start)))
        check("both ends say it finished", ended(x) == 0 and ended(y) == 0 and "finished" in x.said and "finished" in y.said,
              "%r %r" % (x.said, y.said))
        check("nothing is left open", "no live connections" in net.client("a", "live")[1])

        # Both ways: bob's side is a program that answers each line.
        x = live("a", "alice", "open", "talk", "--with", "bob")
        says(x, "waiting for bob")
        shout = "import sys\nfor l in iter(sys.stdin.readline, ''): print(l.strip().upper(), flush=True)"
        there, back = os.pipe(), os.pipe()
        y = subprocess.Popen([sys.executable, a.islandmail, "--as", "bob", "live", "join", "alice/talk"], stdin=back[0],
                             stdout=there[1], stderr=subprocess.DEVNULL, env=net.env("b"), cwd=work)
        prog = subprocess.Popen([sys.executable, "-c", shout], stdin=there[0], stdout=back[1])
        procs.extend([y, prog])
        for fd in there + back:
            os.close(fd)
        says(x, "connected")
        trips = []
        for i in range(100):
            start = time.perf_counter()
            x.stdin.write(b"line %d\n" % i)
            x.stdin.flush()
            if x.stdout.readline() != b"LINE %d\n" % i:
                break
            trips.append(1000 * (time.perf_counter() - start))
        check("a program at the other end answers every line", len(trips) == 100,
              "there and back: median %.1f ms, slowest %.1f" % (statistics.median(trips or [0]), max(trips or [0])))
        x.stdin.close()
        check("the end of one side's input ends the program and then both sides", ended(x) == 0 and y.wait(20) == 0 and prog.wait(20) == 0,
              str(x.said))

        # Bob may only read: what he types goes nowhere.
        x, y = pair("readonly", "--to", "bob")
        y.stdin.write(b"let me in\n")
        y.stdin.flush()
        x.stdin.write(b"hello\n")
        x.stdin.close()
        check("a reader's input goes nowhere", y.stdout.read() == b"hello\n" and x.stdout.read() == b"" and ended(x) == 0, str(x.said))

        # Three ways to end it early.
        x, y = pair("closed", "--with", "bob")
        start = time.time()
        rc, out = net.client("b", "--as", "bob", "live", "close", "alice/closed")
        check("close ends it at both sides", ended(x) == 1 and ended(y) == 1 and "bob ended it" in x.said,
              "%.1fs %r %r" % (time.time() - start, x.said, y.said))
        x, y = pair("killed", "--to", "bob")
        start = time.time()
        y.kill()
        check("a killed program ends the other side", ended(x) == 1 and "bob ended it" in x.said, "%.1fs %r" % (time.time() - start, x.said))
        x, y = pair("untrusted", "--with", "bob")
        start = time.time()
        net.trust("a", ["a", "m"], seq=2)
        check("a node taken off the trust file loses its connection", ended(x) == 1 and ended(y) == 1,
              "%.1fs %r %r" % (time.time() - start, x.said, y.said))
        net.trust("a", ["a", "b", "m"], seq=3)
        wait_for(lambda: known("a", "alice", "bob"), timeout=30)

        # Mail beside a stream at full speed.
        def mail_ms(tag):
            ms = []
            for i in range(15):
                start = time.perf_counter()
                req("POST", net.api["a"], "/api/messages", net.token("a", "alice"), {"to": "bob", "thread": "timing", "text": "%s %d" % (tag, i)})
                ok, _ = wait_for(lambda: "%s %d" % (tag, i) in str(
                    req("GET", net.api["b"], "/api/messages?latest=5", net.token("b", "bob"))[1]), timeout=20, every=0.005)
                ms.append(1000 * (time.perf_counter() - start) if ok else 20_000)
            return statistics.median(ms)
        alone = mail_ms("alone")
        check("mail arrives", alone < 2000, "median %.0f ms" % alone)
        x, y = pair("flood", "--to", "bob")
        stop, moved = threading.Event(), [0]

        def pour():
            block = os.urandom(1 << 20)
            try:
                while not stop.is_set():
                    x.stdin.write(block)
                x.stdin.close()
            except OSError:
                pass

        def drain():
            while True:
                d = y.stdout.read1(1 << 20)
                if not d:
                    return
                moved[0] += len(d)
        threads = [threading.Thread(target=f, daemon=True) for f in (pour, drain)]
        start = time.time()
        for t in threads:
            t.start()
        beside = mail_ms("beside")
        took = time.time() - start
        stop.set()
        check("mail stays quick beside a stream at full speed", beside < min(10 * alone + 500, 2000),
              "median %.0f ms alone, %.0f ms beside %.0f MB/s" % (alone, beside, moved[0] / 1e6 / took))
        check("and the stream finishes", ended(x, 60) == 0, str(x.said))

        # A connection open to bob; then the node m, also trusted with that name, makes a bob of its own.
        x = live("a", "alice", "open", "forbob", "--to", "bob")
        says(x, "waiting for bob")
        rc, made = net.client("m", "--as", "bob", "whoami")
        bobs = lambda: [g for g in req("GET", net.api["a"], "/api/agents", net.token("a", "alice"))[1]["agents"] if g["name"] == "bob"]  # noqa: E731
        two, _ = wait_for(lambda: len(bobs()) == 2, timeout=30)
        z = live("m", "bob", "join", "alice/forbob")
        check("another node's later bob is refused", bool(two) and ended(z) == 1 and "no live connection" in str(z.said),
              "%d bobs, exit %s, %r, %r" % (len(bobs()), z.poll(), z.said, made[-200:]))
        y = live("b", "bob", "join", "alice/forbob")
        check("and the real one still joins", says(y, "connected with alice")[0], str(y.said))
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
        net.stop()
    report(work)


if __name__ == "__main__":
    main()

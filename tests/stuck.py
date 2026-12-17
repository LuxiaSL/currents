#!/usr/bin/env python3
"""two_machines.py, and when a call to this machine's node takes longer than 3 seconds: what each thread of the node is
waiting for, again after 10 and 30 seconds, and how long the call took in the end (120 seconds at most).

  stuck.py run DIR left|right --bin B --islandmail C        the same words as two_machines.py, which lies beside it

It reads only /proc of the node this very process started. Throwaway keys and made-up data only.
"""
import collections
import glob
import os
import runpy
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import two_nodes  # noqa: E402


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError as e:
        return "? " + e.__class__.__name__


def node_pid():
    for p in glob.glob("/proc/[0-9]*/stat"):
        s = read(p)
        name, rest = s[s.find("(") + 1:s.rfind(")")], s[s.rfind(")") + 1:].split()
        if name.startswith("islandmail-node") and len(rest) > 1 and rest[1] == str(os.getpid()):
            return p.split("/")[2]


def look(what, start):
    pid = node_pid()
    print("STUCK %s after %.1f s; node %s" % (what, time.time() - start, pid), flush=True)
    if not pid:
        return
    seen = collections.Counter()
    for t in glob.glob("/proc/%s/task/*" % pid):
        state = read(t + "/stat").rsplit(")", 1)[-1].split()[:1]
        seen[(read(t + "/comm"), "".join(state), read(t + "/wchan"), " ".join(read(t + "/syscall").split()[:2]))] += 1
    for (name, state, where, call), n in sorted(seen.items(), key=lambda x: -x[1]):
        print("  %3d x %-16s state %s  waits in %s  system call %s" % (n, name, state, where, call), flush=True)
    for tool in (["gdb", "-p", pid, "-batch", "-ex", "thread apply all bt 14"], ["eu-stack", "-p", pid]):
        if shutil.which(tool[0]):
            r = subprocess.run(tool, capture_output=True, text=True, timeout=60)
            print("\n".join(line[:200] for line in r.stdout.splitlines()[:900]), flush=True)
            break


def req(method, port, path, token=None, body=None, timeout=10):
    start, what = time.time(), "%s %s" % (method, path.split("?")[0])
    timers = [threading.Timer(s, look, (what, start)) for s in (3, 10, 30)]
    for t in timers:
        t.daemon = True
        t.start()
    try:
        return plain(method, port, path, token, body, 120)
    finally:
        for t in timers:
            t.cancel()
        if time.time() - start > 3:
            print("the call %s took %.1f s" % (what, time.time() - start), flush=True)


plain, two_nodes.req = two_nodes.req, req
import tempfile  # noqa: E402

work = tempfile.gettempdir()
disk = subprocess.run(["df", "-PT", work], capture_output=True, text=True).stdout.strip().splitlines()[-1:]
print("the node's files lie in %s: %s" % (work, disk), flush=True)
sys.argv[0] = os.path.join(HERE, "two_machines.py")
runpy.run_path(sys.argv[0], run_name="__main__")

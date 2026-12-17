#!/usr/bin/env python3
"""A stand-in for the film's Mac, for a trial of second.py and night.sh: three takes, each with a new song.
usage: takes.py KEY_FILE"""
import os
import re
import signal
import subprocess
import sys
import time

HERE, PATINA, PY = os.path.dirname(os.path.abspath(__file__)), os.path.abspath("patina-now"), sys.executable
bad = 0


def check(what, ok, detail=""):
    global bad
    bad += not ok
    print("%s %s %s" % ("PASS" if ok else "FAIL", what, detail), flush=True)


def until(ok, secs):
    start = time.time()
    while time.time() - start < secs:
        try:
            if ok():
                return time.time() - start
        except OSError:
            pass
        time.sleep(0.05)
    return None


def carry(what):
    start = time.time()
    r = subprocess.run([PY, HERE + "/carry.py", what, "away", "lark"], capture_output=True, text=True)
    return "%.1f s: %s" % (time.time() - start, (r.stdout + r.stderr).strip()[-400:])


def wire(*args):
    r = subprocess.run([PY, HERE + "/wire.py", *args], capture_output=True, text=True)
    print("  wire", args[0], (r.stdout + r.stderr).strip().replace("\n", "; "), flush=True)


print("Patina after %.0f s" % (until(lambda: os.path.exists(PATINA), 900) or 0))
for take in 1, 2, 3:
    wire("up", "near", "--key", sys.argv[1])
    folder = "take-%d" % take
    os.makedirs(folder)
    with open(folder + "/x.song", "w") as f:
        f.write("bpm 90\n# take %d\n# lark 0\ntrack v patch=bocuma\nA#3:4 C4:4 D4:4 F4:4\n" % take)
    mine = lambda: open(folder + "/x.hand.song").read()  # noqa: E731
    procs = [subprocess.Popen([PATINA, "join", folder + "/x.song", "--as", "hand"], stdout=open(folder + "/said.txt", "w"), stdin=subprocess.DEVNULL)]
    for name in "lark", "wren":
        procs.append(subprocess.Popen(["near/window/islandmail", "live", "open", name, "--with", name, "--again", "--", PATINA, "join", folder + "/x.song", "--pipe"],
                                      stdin=subprocess.DEVNULL, stdout=open(folder + "/wire-%s.txt" % name, "w"), stderr=subprocess.STDOUT))
    t = until(lambda: all(n + " is here" in open(folder + "/said.txt").read() or n in mine() and False for n in ("lark", "wren")), 120)
    check("take %d: lark and wren come" % take, t is not None, "%.1f s" % (t or 0))
    if t is None:
        for name in "wire-lark", "wire-wren", "said":
            print("  %s: %s" % (name, open(folder + "/%s.txt" % name).read()[-800:]), flush=True)
    t = until(lambda: "# take %d" % take in carry("look") + open("away/song").read(), 40)
    song = open("away/song").read()
    check("take %d: lark sees the new song and nothing of an old one" % take, t is not None and len(re.findall("# take", song)) == 1 and "# lark 0" in song, song[:60].replace("\n", " / "))
    with open("away/song", "w") as f:
        f.write(song.replace("# lark 0", "# lark in take %d" % take))
    said = carry("save")
    check("take %d: a save arrives" % take, "taken" in said and "not taken" not in said and until(lambda: "# lark in take %d" % take in mine(), 5) is not None, said)
    t = until(lambda: subprocess.run(["git", "--git-dir", "away/.carry", "fetch", "-q", os.environ["CARRY_REMOTE"], "lab/eyes-lark"]).returncode == 0
              and "What the columns mean" in subprocess.run(["git", "--git-dir", "away/.carry", "show", "FETCH_HEAD:heard"], capture_output=True, text=True).stdout, 12)
    check("take %d: `patina listen` only when it is wanted" % take, (t is not None) == (os.environ.get("HEARD") == "1"), "%.1f s after the answer" % (t or 0))
    check("take %d: nothing of an old song" % take, len(re.findall("# take", mine())) == 1 and mine().count("A#3") == 1, "")
    if take == 1:
        [p.send_signal(signal.SIGINT) for p in procs[1:]]  # it is closed
    elif take == 2:
        wire("down", "near")  # it is gone without a word
        time.sleep(1)
    [p.kill() for p in procs if take > 1 or p is procs[0]]
    [p.wait() for p in procs]
    if take != 2:
        time.sleep(3)
        wire("down", "near")
    time.sleep(40)
print("%d failed" % bad)
sys.exit(bool(bad))

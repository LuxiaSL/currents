#!/usr/bin/env python3
"""The node at login on Windows: `autostart` makes an entry in this user's Run key; its command, started as Windows starts it
(no console, another folder, no PATH of ours), brings the node back, once; `autostart off` ends that. (On macOS and Linux join.sh
does this.)

  python3 tests/autostart.py --bin target/debug/currents-node --currents clients/currents.py [--workdir DIR]
"""
import json
import os
import signal
import socket
import subprocess
import urllib.request

from two_nodes import check, client_env, free_port, report, run_client, suite_args, wait_for

def windows(a, work):
    import winreg
    folder, api, udp = os.path.join(work, "home of moss"), free_port(), free_port(socket.SOCK_DGRAM)
    config, pid_file = os.path.join(folder, "node", "config.json"), os.path.join(folder, "node", "node.pid")
    env = client_env(folder, api)
    cl = lambda *args, **more: run_client(a.currents, dict(env, **more), *args, timeout=150)

    def entries():
        found = {}
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                n, v, _ = winreg.EnumValue(k, i)
                found[n] = v
        return {n: v for n, v in found.items() if folder in v}

    def up():
        try:
            return bool(urllib.request.urlopen("http://127.0.0.1:%d/api/node" % api, timeout=2).read())
        except OSError:
            return False

    def pid():
        with open(pid_file) as f:
            return int(f.read())

    def stop():
        os.kill(pid(), signal.SIGTERM)
        return wait_for(lambda: not up(), timeout=20)[0]

    def login():  # the entry as Windows starts it: a new process without our console, folder or PATH
        line = next(iter(entries().values()))
        ps = "$r = Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{CommandLine = $env:LINE; CurrentDirectory = 'C:\\'}; exit $r.ReturnValue"
        return subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=dict(os.environ, LINE=line)).returncode == 0

    try:
        rc, out = cl("start", "moss", "--no-relay", "--listen", "127.0.0.1:%d" % udp, "--api", "127.0.0.1:%d" % api, "--bin", a.bin)
        check("a node in a folder of its own makes no entry by itself", rc == 0 and not entries(), out)
        rc, out = cl("autostart", "--config", config, "--bin", a.bin)
        with open(os.path.join(folder, "node", "autostart.json")) as f:
            kept = json.load(f)
        check("autostart makes one entry and keeps the node program's place", rc == 0 and len(entries()) == 1 and kept == {"bin": a.bin}, out)
        before = pid()
        check("it does nothing while the node runs", login() and not wait_for(lambda: pid() != before, timeout=6)[0] and up())
        for time_ in ("first", "second"):
            check("the node is stopped", stop())
            check("the entry starts it, the %s time" % time_, login() and wait_for(up, timeout=40)[0])
        rc, out = cl("autostart", "off", "--config", config)
        check("autostart off takes out the entry and that file", rc == 0 and not entries()
              and not os.path.exists(os.path.join(folder, "node", "autostart.json")), out)
        rc, out = cl("autostart", "off", "--config", config)
        check("and can be said twice", rc == 0, out)
    finally:
        cl("autostart", "off", "--config", config)
        try:
            os.kill(pid(), signal.SIGTERM)
        except OSError:
            pass


def main():
    a, work = suite_args("currents")
    if os.name == "nt":
        windows(a, work)
    report(work)


if __name__ == "__main__":
    main()

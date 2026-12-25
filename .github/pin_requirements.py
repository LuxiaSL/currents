#!/usr/bin/env python3
"""Writes clients/requirements.txt: the newest `cryptography` and what it needs, each file by its SHA-256.

    python3 .github/pin_requirements.py && python3 .github/embed_check.py

Needs uv, which finds the versions for every system and Python from 3.9.2 on. The hashes are PyPI's, of the files for the
systems that Currents has programs for, and of the sources (for a Python that is newer than the files).
"""
import json
import os
import re
import subprocess
import urllib.request

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
WANTED = """# Intel Macs: 48.0.1 is the last version with a ready-made package for them; a newer one would have to be compiled there.
cryptography>=48.0.1,<49; sys_platform == "darwin" and platform_machine == "x86_64"
cryptography>=49; sys_platform != "darwin" or platform_machine != "x86_64"
"""
FOR = re.compile(r"\.tar\.gz$|-any\.whl$|-cp3\d+-(abi3|cp3\d+)-(macosx_.*|(manylinux.*_(x86_64|aarch64))|win_amd64|win_arm64)\.whl$")
said = subprocess.run(["uv", "pip", "compile", "--universal", "--python-version", "3.9.2", "--no-header", "--no-annotate", "--no-python-downloads", "-"],
                      input=WANTED, stdout=subprocess.PIPE, text=True, check=True).stdout
lines = ["# Written by .github/pin_requirements.py. " + WANTED.splitlines()[0][2:]]
for line in said.splitlines():
    name, version = re.match(r"([\w.-]+)==([\w.]+)", line).groups()
    with urllib.request.urlopen("https://pypi.org/pypi/%s/%s/json" % (name, version), timeout=30) as r:
        files = json.load(r)["urls"]
    hashes = sorted({f["digests"]["sha256"] for f in files if FOR.search(f["filename"]) and not f["yanked"]})
    lines.append(" \\\n".join([line] + ["    --hash=sha256:" + h for h in hashes]))
with open("clients/requirements.txt", "w", encoding="ascii", newline="\n") as f:
    f.write("\n".join(lines) + "\n")

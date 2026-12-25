#!/usr/bin/env python3
"""Puts clients/check_release.py into install.sh and install.ps1, which carry a copy of it.

    python3 .github/embed_check.py            write the copies
    python3 .github/embed_check.py --check    only say whether they are the same (CI)
"""
import os
import sys

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
with open("clients/check_release.py", encoding="ascii") as f:   # ASCII: Windows PowerShell reads a script in an old code page
    check = f.read()
END = {"install.sh": "CHECK_RELEASE", "install.ps1": "'@"}
START = {"install.sh": "<<'CHECK_RELEASE'\n", "install.ps1": "$CheckRelease = @'\n"}
stale = []
for name, end in END.items():
    if any(line.startswith(end) for line in check.splitlines()):
        sys.exit("clients/check_release.py has a line that begins with %s, which would end the copy in %s" % (end, name))
    with open(name, encoding="utf-8", newline="") as f:
        was = f.read().replace("\r\n", "\n")
    before, rest = was.split(START[name])
    new = before + START[name] + check + "\n" * (name == "install.ps1") + end + ("\n" + rest).split("\n" + end, 1)[1]
    if new != was:
        stale.append(name)
        if "--check" not in sys.argv:
            with open(name, "w", encoding="utf-8", newline="\n") as f:
                f.write(new)
if "--check" in sys.argv and stale:
    sys.exit("not the same as clients/check_release.py: %s. Run python3 .github/embed_check.py" % ", ".join(stale))
print("%s: %s" % ("same" if not stale else "written", ", ".join(stale or END)))

#!/usr/bin/env bash
# The files of a release a second time under the names they had when Currents was called islandmail, so that installers and
# links from then find them. Run on the folder before SHA256SUMS is made.
set -euo pipefail
cd "$1"
for f in *currents*; do cp "$f" "${f//currents/islandmail}"; done

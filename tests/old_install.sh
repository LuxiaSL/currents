#!/usr/bin/env bash
# An install from the last release under the old name, then this installer over it, as somebody who upgrades: the old
# commands, paths and hooks go on, now with the new programs. And that release's own installer still finds its files.
#
#   bash tests/old_install.sh DIST      DIST: a release's files, as the build lays them out
set -euo pipefail
dist=$(cd "$1" && pwd)
repo=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
curl -fsSL --retry 3 -o "$W/old-install.sh" "https://github.com/${CURRENTS_REPO:-SauersML/currents}/releases/download/v0.4.4/install.sh"
fail() { echo "FAIL $*" >&2; exit 1; }

export HOME="$W/upgraded"
mkdir "$HOME"
bin="$HOME/.local/bin" share="$HOME/.local/share"
bash "$W/old-install.sh" --tag v0.4.4
bash "$repo/install.sh" --from "$dist"
bash "$repo/install.sh" --from "$dist"
case "$("$bin/islandmail-node" --version)" in "currents-node "*) ;; *) fail "islandmail-node is not the new program" ;; esac
"$bin/islandmail" --help >/dev/null || fail "islandmail does not run"
"$bin/currents" --help >/dev/null || fail "currents does not run"
"$share/islandmail/venv/bin/python" "$share/islandmail/islandmail.py" --help >/dev/null || fail "the path in old hooks does not run"
cmp "$share/islandmail/islandmail.py" "$dist/currents.py" || fail "the path in old hooks runs another client"
[ ! -e "$share/currents" ] || fail "a second folder was made"
bash "$repo/install.sh" --tag v0.4.4
case "$("$bin/currents-node" --version)" in "islandmail-node 0.4.4") ;; *) fail "--tag does not go back" ;; esac

export HOME="$W/old-installer"
mkdir "$HOME"
bash "$W/old-install.sh" --from "$dist"
"$HOME/.local/bin/islandmail" --help >/dev/null || fail "the old installer's client does not run"
"$HOME/.local/bin/islandmail-node" --version
echo "ok: an install under the old name upgrades in place"

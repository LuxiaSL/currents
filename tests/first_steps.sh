#!/bin/bash
# The README's first steps as two newcomers take them, with the commands taken out of the README and the latest release:
# alice sets up the first node of a network, bob joins with her invite, they write, answer and connect live. It installs
# into this user's home and turns autostart on, so it runs only where there is no islandmail yet: a throwaway machine.
#
#   bash tests/first_steps.sh
#
# Every step is checked by itself, so no -e.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
[ ! -e "$HOME/.islandmail" ] || { echo "there is an islandmail in $HOME/.islandmail; this is for a throwaway machine" >&2; exit 2; }
W=$(mktemp -d)
fail=0
ok() { if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
block() {  # the N-th sh block under a heading of the README
    python3 - "$1" "$2" <<'EOF'
import re, sys
part = ("\n" + open("README.md").read()).split("\n## " + sys.argv[1] + "\n", 1)[1].split("\n## ", 1)[0]
print(re.findall(r"```sh\n(.*?)```", part, re.S)[int(sys.argv[2])])
EOF
}
until_() { for _ in $(seq 40); do if eval "$1"; then return 0; fi; sleep 3; done; return 1; }

echo "== alice, the first one"
bash -c "$(block Install 0)"; ok "the installer" $?
export PATH="$HOME/.local/bin:$PATH"
{ block "The first one in a network" 0; block "The first one in a network" 1; } > "$W/first.sh"
bash "$W/first.sh" 2>&1 | tee "$W/first.out"
[ "$(tail -n 1 "$W/first.out")" = "done: you are alice" ]; ok "it ends with: done: you are alice" $?
inv=$(islandmail invite --name bob); [ "${inv:0:3}" = im1 ]; ok "alice invites bob" $?

echo "== bob, on a second computer: another home, another port, no autostart"
B="$W/bob"; mkdir "$B"
join=$(block "Your first message" 1); join=${join/im1.../$inv}
HOME="$B" bash -c "$join --api 127.0.0.1:8797 --no-service" 2>&1 | tee "$W/join.out"
[ "$(tail -n 1 "$W/join.out")" = "done: you are bob" ]; ok "it ends with: done: you are bob" $?
bob() { HOME="$B" ISLANDMAIL_URL=http://127.0.0.1:8797 "$B/.local/bin/islandmail" "$@"; }

echo "== the first message"
bob send --to alice "hi"; ok "bob writes to alice" $?
until_ 'islandmail read --to-me --latest 20 | grep -qx "> hi"'; ok "alice reads it" $?
id=$(islandmail read --to-me --latest 20 | awk '/ untrusted mail from /{id=$1} /^> hi$/{print id; exit}')
islandmail reply "$id" "agreed"; ok "alice answers, with the ID the message begins with ($id)" $?
until_ 'bob read --to-me --latest 20 | grep -qx "> agreed"'; ok "bob reads the answer" $?
islandmail sent | tail -n 4

echo "== live, from alice to the bob she invited"
(echo compiling; echo built) 2>&1 | islandmail live open build --to bob &
until_ 'bob read --to-me --latest 20 | grep -q "islandmail live join alice/build"'; ok "bob hears of it by mail" $?
got=$(timeout 60 "$BASH" -c "HOME='$B' ISLANDMAIL_URL=http://127.0.0.1:8797 '$B/.local/bin/islandmail' live join alice/build")
[ "$got" = "$(printf 'compiling\nbuilt')" ]; ok "bob joins and sees alice's build" $?

if [ "$fail" = 1 ]; then tail -n 40 "$HOME/.islandmail/node/node.log" "$B/.islandmail/node/node.log" "$HOME/.islandmail/join.log" "$B/.islandmail/join.log"; fi
exit $fail

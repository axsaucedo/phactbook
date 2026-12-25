#!/bin/sh
# Makes the made-up harbour that the walkthrough uses, all of it in tmp/demo of this checkout. Run it again to start over.
# Every step of the walkthrough begins with it, so that each one works alone, from any folder and in any order.
set -eu
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
demo=$root/tmp/demo
kb=$root/target/release/kb
[ -x "$kb" ] || { echo "first run: make -C $root build"; exit 1; }
rm -rf "$demo"; mkdir -p "$demo"
# kb keeps its list of bases and the last place of the browser beside this file, and not in your own ~/.config/kb.
export KB_CONFIG="$demo/config.toml"

repo() { # a folder in git with an identity of its own, so yours is not needed and not used
    git init -q -b main "$1"; git -C "$1" config user.name "Harbour crew"; git -C "$1" config user.email crew@example.invalid; git -C "$1" config commit.gpgsign false
}
cp -R "$root/docs/walkthrough/demo/harbour" "$root/docs/walkthrough/demo/boatyard" "$demo"
for name in harbour boatyard notes; do repo "$demo/$name"; done
for name in harbour boatyard; do git -C "$demo/$name" add -A; git -C "$demo/$name" commit -qm "docs: start the handbook"; done
"$kb" add "$demo/harbour" --accept --own > /dev/null
"$kb" add "$demo/notes" --accept --own --notes > /dev/null
echo "A fresh harbour is in $demo"

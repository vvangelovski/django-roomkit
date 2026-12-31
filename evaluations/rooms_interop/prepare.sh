#!/bin/sh
# Read-only, public GitHub access. Never fetch arbitrary remotes from a manifest.
set -eu
cd "$(dirname "$0")"
root=${ROOMS_SOURCES:-"$PWD/../../build/rooms-interop"}
stage() {
  while read -r repo revision; do
    case "$repo" in
      django-backroom|frontroom|engineroom|decisionroom|flowroom|ledgerroom|storeroom|mailroom|fieldroom) ;;
      *) exit 1 ;;
    esac
    printf '%s\n' "$revision" | grep -Eq '^[0-9a-f]{40}$'
    dest="$root/$1/$repo"
    if [ ! -e "$dest" ]; then
      mkdir -p "$dest"
      git init -q "$dest"
      git -C "$dest" fetch -q --no-tags --depth 1 "https://github.com/vvangelovski/$repo.git" "$revision" </dev/null
      git -C "$dest" checkout -q --detach FETCH_HEAD
    fi
    test "$(git -C "$dest" rev-parse HEAD)" = "$revision"
    test -z "$(git -C "$dest" status --porcelain)"
  done
}
stage refs <findings/revisions.txt
stage new <candidate.txt

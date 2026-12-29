#!/bin/sh
set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
rustc --edition 2021 --target wasm32-unknown-unknown --crate-type cdylib -C opt-level=s -C strip=symbols replay.rs -o "$work/replay.wasm"
export LAB_WASM="$work/replay.wasm"
sh verify-rooms.sh

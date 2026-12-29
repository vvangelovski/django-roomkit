#!/bin/sh
set -eu
root=$(cd "$1" && pwd)
test "$(git -C "$root" rev-parse HEAD)" = 531841d197fa724d8ef9b0266805d2016759fa1d
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp draft.rs replay.rs "$work"
cat >"$work/Cargo.toml" <<TOML
[package]
name="draft"
version="0.1.0"
edition="2024"
[[bin]]
name="draft"
path="draft.rs"
[dependencies]
fieldroom-core={path="$root/crates/fieldroom-core"}
serde_json="1"
TOML
export CARGO_TARGET_DIR="$work/target"
cargo build --manifest-path "$work/Cargo.toml"
for backend in plain engine simple; do
    LAB_BACKEND="$backend" DRAFT="$work/target/debug/draft" python manage.py test jobs.tests.Native
done

#!/usr/bin/env bash
# Called by `sam build` (BuildMethod: makefile). Installs Linux/arm64 wheels on any OS, no Docker needed.
set -euo pipefail
OUT="$1"
cp -r fogline "$OUT/"
rm -rf "$OUT/fogline/__pycache__" "$OUT/fogline/local_server.py"
python3 -m pip install -r requirements.txt --target "$OUT" \
  --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 \
  --only-binary=:all: --upgrade --quiet

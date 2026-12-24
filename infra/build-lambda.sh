#!/bin/sh
# Builds the Lambda package into build/lambda: our code, its dependencies for Linux on arm64
# (Graviton, Amazon Linux 2023 with glibc 2.34), the waste guide and the collection points. No AWS call, only PyPI.
set -eu
cd "$(dirname "$0")/.."

out=build/lambda
for file in data/waste-guide.csv data/collection-points.csv; do
  if [ ! -f "$file" ]; then
    echo "$file fehlt (siehe docs/etappen/4-app.md)." >&2
    exit 1
  fi
done

rm -rf "$out"
mkdir -p "$out/data"
# Only what the app needs at runtime: no dev tools, no Pulumi.
uv export --frozen --no-default-groups --no-emit-project --output-file build/requirements.txt >/dev/null
uv pip install --quiet --target "$out" --python-platform aarch64-manylinux_2_34 \
  --python-version 3.12 --only-binary :all: --require-hashes -r build/requirements.txt
cp -R src/minus_eins "$out/"
find "$out" -name __pycache__ -type d -prune -exec rm -rf {} +
cp data/waste-guide.csv data/collection-points.csv "$out/data/"
echo "Lambda-Paket: $out ($(du -sh "$out" | cut -f1))"

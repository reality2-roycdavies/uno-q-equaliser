#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
mkdir -p print
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
g++ -std=c++17 -O2 -isystem /usr/include/opencascade src/case.cpp -o "$build/case" \
  -lTKDESTEP -lTKDESTL -lTKMesh -lTKFillet -lTKOffset -lTKBool -lTKBO -lTKPrim -lTKShHealing -lTKTopAlgo -lTKGeomAlgo -lTKBRep -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel
"$build/case" > "$build/export.log" || { cat "$build/export.log"; exit 1; }
python3 src/package.py
python3 -B src/viewer.py
mkdir -p output/pdf
rsvg-convert -f pdf fit-check.svg -o output/pdf/fit-check.pdf

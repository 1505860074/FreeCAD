#!/usr/bin/env bash
# Build and package FreeCAD on Ubuntu (Linux) into a fixed output directory.
# Usage: bash package/package_ubuntu.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST_DIR="${FREECAD_DIST_DIR:-${REPO_ROOT}/dist/linux}"

if ! command -v pixi >/dev/null 2>&1; then
    echo "ERROR: pixi not found in PATH" >&2
    exit 1
fi

BUILD_TAG="${BUILD_TAG:-local-$(date +%Y%m%d-%H%M%S)}"
export BUILD_TAG
export FREECAD_DIST_DIR="${DIST_DIR}"
mkdir -p "${DIST_DIR}"

echo "============================================================"
echo "FreeCAD Ubuntu package"
echo "  BUILD_TAG: ${BUILD_TAG}"
echo "  DIST_DIR:  ${DIST_DIR}"
echo "============================================================"

cd "${REPO_ROOT}"

echo ">>> Build and install (package/bundle/build.sh)"
pixi run --locked "bash package/bundle/build.sh"

echo ">>> Create Linux bundle (package/bundle/linux/create_bundle.sh)"
(
    cd "${REPO_ROOT}/package/bundle"
    pixi run --locked bash -c "cd linux && bash create_bundle.sh"
)

echo ">>> Done. Artifacts in ${DIST_DIR}:"
ls -lh "${DIST_DIR}"

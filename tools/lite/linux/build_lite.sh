#!/usr/bin/env bash
# Build and install FreeCAD Lite, then prune the runtime prefix and apply profile.
#
# Builds are only allowed in the primary checkout on branch main.
# The build directory is fixed at <main-checkout>/build/lite (kept for incremental builds).
#
# Environment overrides:
#   FREECAD_BUILD_ENV     toolchain/build env prefix        (default /opt/freecad, else <repo>/.pixi/envs/default)
#   FREECAD_LITE_PREFIX   install/runtime prefix            (default /opt/freecad-lite)
#   JOBS                  build parallelism                 (default CPU cores)
#   MICROMAMBA            micromamba executable
#   MAMBA_ROOT_PREFIX     micromamba root
#   NINJA                 ninja executable                  (default /usr/bin/ninja)
#   NO_PROFILE=1          skip applying user profile/macros
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LITE_DIR="$(cd "$HERE/.." && pwd)"
REPO_ROOT="$(cd "$LITE_DIR/../.." && pwd)"

if ! git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "error: FreeCAD Lite must be built from a git checkout: $REPO_ROOT" >&2
    exit 1
fi
GIT_DIR_ABS="$(git -C "$REPO_ROOT" rev-parse --absolute-git-dir)"
GIT_COMMON_DIR_ABS="$(git -C "$REPO_ROOT" rev-parse --path-format=absolute --git-common-dir)"
MAIN_CHECKOUT="$(cd "$(dirname "$GIT_COMMON_DIR_ABS")" && pwd)"
if [[ "$GIT_DIR_ABS" != "$GIT_COMMON_DIR_ABS" ]]; then
    echo "error: FreeCAD Lite builds must run in the main checkout, not a linked git worktree." >&2
    echo "       main checkout: $MAIN_CHECKOUT" >&2
    echo "       merge the change into main (git-finish) and run tools/lite/linux/build_lite.sh there." >&2
    exit 1
fi
CURRENT_BRANCH="$(git -C "$REPO_ROOT" rev-parse --abbrev-ref HEAD)"
if [[ "$CURRENT_BRANCH" != "main" ]]; then
    echo "error: FreeCAD Lite builds must run on branch 'main' (current: $CURRENT_BRANCH)." >&2
    exit 1
fi

if [[ -n "${FREECAD_BUILD_ENV:-}" ]]; then
    BUILD_ENV="$FREECAD_BUILD_ENV"
elif [[ -d /opt/freecad ]]; then
    BUILD_ENV="/opt/freecad"
elif [[ -d "$REPO_ROOT/.pixi/envs/default" ]]; then
    BUILD_ENV="$REPO_ROOT/.pixi/envs/default"
else
    BUILD_ENV="/opt/freecad"
fi
if [[ ! -d "$BUILD_ENV" ]]; then
    echo "error: build environment not found: $BUILD_ENV" >&2
    echo "       run 'pixi install' in $REPO_ROOT, or set FREECAD_BUILD_ENV to a fixed toolchain prefix." >&2
    exit 1
fi

PREFIX="${FREECAD_LITE_PREFIX:-/opt/freecad-lite}"
BUILD_DIR="$REPO_ROOT/build/lite"
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 12)}"
MAMBA_ROOT_PREFIX="${MAMBA_ROOT_PREFIX:-/home/pc/.local/share/mamba}"
MICROMAMBA="${MICROMAMBA:-/home/pc/.local/bin/micromamba}"
NINJA_BIN="${NINJA:-/usr/bin/ninja}"

if [[ ! -x "$NINJA_BIN" ]]; then
    echo "error: required ninja not executable: $NINJA_BIN" >&2
    echo "       do not use pixi's newer ninja; it is incompatible with the existing v5 .ninja_log." >&2
    exit 1
fi

if [[ ! -x "$MICROMAMBA" ]]; then
    MICROMAMBA="$(command -v micromamba || true)"
fi
if [[ -z "$MICROMAMBA" || ! -x "$MICROMAMBA" ]]; then
    echo "micromamba not found" >&2
    exit 1
fi

run_env() {
    MAMBA_ROOT_PREFIX="$MAMBA_ROOT_PREFIX" "$MICROMAMBA" run -p "$BUILD_ENV" "$@"
}

echo "=== Pre-configure check ==="
python3 "$LITE_DIR/doctor.py" --platform linux --build-dir "$BUILD_DIR" --repair-only

echo "=== Snapshot build metadata ==="
python3 "$LITE_DIR/build_cache.py" backup --build-dir "$BUILD_DIR" --label "pre-configure"

echo "=== Configure FreeCAD Lite ==="
echo "source: $REPO_ROOT"
echo "build:  $BUILD_DIR"
echo "env:    $BUILD_ENV"
echo "prefix: $PREFIX"

CFLAGS_ENV="$(run_env bash -c 'printf %s "$CFLAGS"')"
CXXFLAGS_ENV="$(run_env bash -c 'printf %s "$CXXFLAGS"')"

if ! run_env cmake -S "$REPO_ROOT" -B "$BUILD_DIR" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=clang \
    -DCMAKE_CXX_COMPILER=clang++ \
    -DCMAKE_MAKE_PROGRAM="$NINJA_BIN" \
    -DCMAKE_C_FLAGS="$CFLAGS_ENV" \
    -DCMAKE_CXX_FLAGS="$CXXFLAGS_ENV" \
    -DCMAKE_C_FLAGS_RELEASE="-O3 -DNDEBUG" \
    -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG" \
    -DCMAKE_EXECUTABLE_FORMAT:INTERNAL=ELF \
    -DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold \
    -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=mold \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_PREFIX_PATH="$BUILD_ENV" \
    -DOCC_INCLUDE_DIR="$BUILD_ENV/include/opencascade" \
    -DOCC_LIBRARY_DIR="$BUILD_ENV/lib" \
    -DQT_HOST_PATH="$BUILD_ENV" \
    -DBUILD_WITH_CONDA=ON \
    -DINSTALL_TO_SITEPACKAGES=OFF \
    -DFREECAD_LIBPACK_USE=OFF \
    -DFREECAD_USE_EXTERNAL_SMESH=OFF \
    -DFREECAD_USE_EXTERNAL_JSON=ON \
    -DFREECAD_USE_PCH=OFF \
    -DFREECAD_USE_PCL=OFF \
    -DFREECAD_WARN_ERROR=OFF \
    -DENABLE_DEVELOPER_TESTS=OFF \
    -DBUILD_MATERIAL=ON \
    -DBUILD_PART=ON \
    -DBUILD_SKETCHER=ON \
    -DBUILD_PART_DESIGN=ON \
    -DBUILD_IMPORT=ON \
    -DBUILD_MEASURE=ON \
    -DBUILD_DRAFT=ON \
    -DBUILD_TECHDRAW=ON \
    -DBUILD_SPREADSHEET=ON \
    -DBUILD_ASSEMBLY=ON \
    -DBUILD_MESH=ON \
    -DBUILD_SHOW=ON; then
    echo "error: cmake configure failed; restoring latest build metadata snapshot" >&2
    python3 "$LITE_DIR/build_cache.py" restore --build-dir "$BUILD_DIR" || true
    exit 1
fi

echo "=== Verify build configuration ==="
python3 "$LITE_DIR/doctor.py" --platform linux --build-dir "$BUILD_DIR"

echo "=== Build FreeCAD Lite ==="
run_env cmake --build "$BUILD_DIR" --parallel "$JOBS"

echo "=== Check install prerequisites ==="
python3 "$LITE_DIR/doctor.py" --platform linux --build-dir "$BUILD_DIR" --preinstall

echo "=== Install FreeCAD Lite ==="
run_env cmake --install "$BUILD_DIR"

echo "=== Post-install prune and RUNPATH fix ==="
python3 "$HERE/post_install.py" --prefix "$PREFIX"

echo "=== Install OpenSCAD preview helper ==="
mkdir -p "${HOME}/.local/bin"
install -m 755 "$HERE/freecad-openscad-preview" "${HOME}/.local/bin/freecad-openscad-preview"

if [[ "${NO_PROFILE:-0}" != "1" ]]; then
    echo "=== Apply FreeCAD Lite profile ==="
    python3 "$HERE/apply_profile.py" \
        --config "${HOME}/.config/FreeCAD/v27-1/user.cfg" \
        --macro-dir "${HOME}/.local/share/FreeCAD/v27-1/Macro" \
        --module-dir "$PREFIX/Mod/LiteTools"
fi

echo "=== Done ==="
echo "Binary: $PREFIX/bin/FreeCAD"
echo "Doctor: python3 $LITE_DIR/doctor.py --platform linux"
echo "Tests:  python3 $LITE_DIR/test_runner.py SketcherTests.TestSketchAutoDeactivate"
echo "Smoke:  $HERE/smoke_test.sh"

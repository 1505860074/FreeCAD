#!/usr/bin/env bash
# Full smoke test for the FreeCAD Lite installation and profile.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TESTS="$HERE/tests"
PREFIX="${FREECAD_LITE_PREFIX:-/opt/freecad-lite}"
LOG_DIR="${LITE_SMOKE_LOG_DIR:-/tmp/opencode/lite-smoke}"
mkdir -p "$LOG_DIR"

PASS=0
FAIL=0
step() {
    local name="$1"; shift
    echo "--- $name ---"
    if "$@"; then
        echo "PASS $name"
        PASS=$((PASS + 1))
    else
        echo "FAIL $name"
        FAIL=$((FAIL + 1))
    fi
}

echo "FreeCAD Lite smoke test"
echo "prefix: $PREFIX"
echo "logs:   $LOG_DIR"

step "version" "$PREFIX/bin/FreeCADCmd" --version
step "install checks" python3 "$TESTS/check_install.py"
step "strict model validation" "$PREFIX/bin/FreeCADCmd" "$TESTS/validate_strict.py"
step "headless validation" "$PREFIX/bin/FreeCADCmd" "$TESTS/validate_headless.py"
step "GUI validation" xvfb-run -a "$PREFIX/bin/FreeCAD" "$TESTS/validate_gui.py"
step "macro validation" xvfb-run -a "$PREFIX/bin/FreeCAD" "$TESTS/validate_macros.py"
step "template validation" "$PREFIX/bin/FreeCADCmd" "$TESTS/validate_templates.py"

echo "--- OpenSCAD preview helper ---"
PREVIEW_RC=1
if [[ -x "$HOME/.local/bin/freecad-openscad-preview" && -f /tmp/opencode/lite_smoke.stl ]]; then
    rm -f "$LOG_DIR/preview.png"
    "$HOME/.local/bin/freecad-openscad-preview" /tmp/opencode/lite_smoke.stl "$LOG_DIR/preview.png" > "$LOG_DIR/preview.log" 2>&1
    if [[ -s "$LOG_DIR/preview.png" ]]; then
        PREVIEW_RC=0
    fi
fi
if [[ $PREVIEW_RC -eq 0 ]]; then
    echo "PASS openscad preview"
    PASS=$((PASS + 1))
else
    echo "FAIL openscad preview (see $LOG_DIR/preview.log)"
    FAIL=$((FAIL + 1))
fi

echo
echo "Logs:"
for f in /tmp/opencode/validate_strict.log /tmp/opencode/validate_lite_headless.log \
         /tmp/opencode/validate_lite_gui.log /tmp/opencode/test_lite_macros_gui.log \
         /tmp/opencode/validate_templates.log; do
    [[ -f "$f" ]] && echo "  $f"
done
echo "Summary: PASS=$PASS FAIL=$FAIL"
exit $((FAIL > 0 ? 1 : 0))

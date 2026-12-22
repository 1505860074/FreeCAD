#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static sanity checks for the lite installation (RUNPATH, missing libs, modules)."""

import glob
import os
import subprocess
import sys

PREFIX = os.environ.get("FREECAD_LITE_PREFIX", "/opt/freecad-lite")
ok = True


def check(cond, msg):
    global ok
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        ok = False


def is_elf(p):
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


elfs = []
for base in ("bin", "lib", "Mod"):
    for root, _d, fs in os.walk(os.path.join(PREFIX, base)):
        if "site-packages" in root:
            continue
        for fn in fs:
            p = os.path.join(root, fn)
            if os.path.isfile(p) and not os.path.islink(p) and is_elf(p):
                elfs.append(p)

old = []
for p in elfs:
    out = subprocess.run(["readelf", "-d", p], capture_output=True, text=True, check=False).stdout
    for line in out.splitlines():
        if ("RPATH" in line or "RUNPATH" in line) and (
            "/opt/freecad/bin" in line or "/opt/freecad/lib" in line
        ):
            old.append((p, line.strip()))
check(not old, "no RUNPATH pointing to old /opt/freecad (%d)" % len(old))

# missing dependencies on FreeCAD files (skip optional PySide6 modules and OCC VTK bridge)
missing = []
skip_markers = ("PySide6", "site-packages", "TKIVtk")
for p in elfs:
    if any(m in p for m in skip_markers):
        continue
    out = subprocess.run(["ldd", p], capture_output=True, text=True, check=False).stdout
    for line in out.splitlines():
        if "not found" in line:
            missing.append((os.path.basename(p), line.strip()))
check(not missing, "no missing shared libraries in FreeCAD files (%d)" % len(missing))
for m in missing[:10]:
    print("  ", m)

mods = sorted(d for d in os.listdir(os.path.join(PREFIX, "Mod")) if os.path.isdir(os.path.join(PREFIX, "Mod", d)))
expected = {"Assembly", "Draft", "Import", "LiteTools", "Material", "Measure", "Mesh", "Part", "PartDesign", "Sketcher", "Spreadsheet", "TechDraw", "Show", "pivy"}
extra = [m for m in mods if m not in expected]
missing_mods = [m for m in expected if m not in mods]
check(not extra, "no unexpected Mod directories: " + repr(extra))
check(not missing_mods, "all expected Mod directories present")
for rel in (
    "Mod/Assembly/LegacyAssemblyConverter.py",
    "Mod/Assembly/StrictAssembly.py",
    "Mod/Assembly/AssemblyTests/TestPartAssemblyModel.py",
):
    check(os.path.isfile(os.path.join(PREFIX, rel)), "installed model file: " + rel)
for rel in (
    "Ext/freecad/__init__.py",
    "Ext/freecad/module_io.py",
    "Ext/freecad/part.py",
    "Ext/freecad/partdesign.py",
    "Ext/freecad/sketcher.py",
    "Ext/freecad/gui/RemoteDebugger.py",
):
    check(os.path.isfile(os.path.join(PREFIX, rel)), "installed freecad namespace file: " + rel)
print("MODS:", mods)
total_bytes = 0
for r, _d, fs in os.walk(PREFIX):
    for f in fs:
        p = os.path.join(r, f)
        if os.path.isfile(p) and not os.path.islink(p):
            total_bytes += os.path.getsize(p)
print("SIZE_MB: %.0f" % (total_bytes / 1e6))
sys.exit(0 if ok else 1)

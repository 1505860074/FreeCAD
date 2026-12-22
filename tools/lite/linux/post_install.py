#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Post-install cleanup and packaging for FreeCAD Lite.

  * fixes RUNPATH so nothing points to the old /opt/freecad build environment
  * removes stale frontend/test resources of hidden or removed modules
  * prunes headers, static libraries, docs, VTK and broken optional bindings
  * installs the LiteTools startup module into <prefix>/Mod/LiteTools
"""

import argparse
import concurrent.futures
import glob
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_PREFIX = "/opt/freecad"
LIBCLEAN_PREFIX = "/opt/freecad-lite"

STALE_PATHS = [
    "Mod/Draft/drafttests",
    "Mod/Draft/TestDraft.py",
    "Mod/Draft/TestDraftGui.py",
    "Mod/Measure/MassPropertiesGui.py",
    "Mod/Material/MaterialEditor.py",
    "Mod/Material/TestMaterialsApp.py",
    "Mod/Material/TestMaterialsGui.py",
    "Mod/Material/materialtests",
    "Mod/TechDraw/TDTest",
    "Mod/TechDraw/TestTechDrawApp.py",
    "Mod/TechDraw/TestTechDrawGui.py",
    "Mod/Tux",
    "share/Mod/TechDraw",
    "share/examples/ArchDetail.FCStd",
    "share/examples/BIMExample.FCStd",
    "share/examples/draft_test_objects.FCStd",
    "share/examples/FEMExample.FCStd",
    "share/examples/FCPAT.pat",
    "share/examples/osifont-lgpl3fe.ttf",
    "share/examples/osifont.license",
    "share/Gui/PreferencePackTemplates/Arch_Colors.cfg",
    "share/Gui/PreferencePackTemplates/Draft_Colors.cfg",
    "share/Gui/PreferencePackTemplates/Path_Colors.cfg",
    "share/Gui/PreferencePackTemplates/TechDraw_Colors.cfg",
]

PRUNE_DIRS = [
    "include",
    "lib/cmake",
    "lib/pkgconfig",
    "share/doc",
    "share/man",
    "share/info",
    "share/gtk-doc",
    "share/gir-1.0",
    "share/vala",
    "share/vtk-9.7",
    "lib/vtk-9.7",
    "lib/python3.13/site-packages/vtkmodules",
    "lib/python3.13/site-packages/pip",
    "lib/python3.13/site-packages/shiboken6_generator",
    "shiboken6_generator",
    "lib/qt6/bin",
    "lib/qt6/qml",
    "lib/qt6/mkspecs",
    "lib/qt6/sbom",
    "lib/qt6/moc",
    "lib/qt6/uic",
    "lib/qt6/cmake_automoc_parser",
    "lib/qt6/tracegen",
    "lib/qt6/tracepointgen",
    "lib/qt6/modules",
    "lib/qt6/syncqt",
]

PRUNE_GLOBS = [
    "lib/libvtk*",
    "lib/python3.13/site-packages/vtk-*.dist-info",
    "lib/python3.13/site-packages/vtk.py",
    "lib/python3.13/site-packages/vtk-*.egg-info",
    "lib/python3.13/site-packages/pip-*.dist-info",
    "conda-meta/vtk-*.json",
    "bin/vtk*",
    "bin/shiboken6",
    "bin/x86_64-conda-linux-gnu-ld",
    "bin/qmake6",
    "bin/qdbus*",
    "bin/qml*",
    "bin/qmlls6",
    "bin/qmleasing6",
    "bin/qmlpreview6",
    "bin/qmlscene6",
    "bin/qdistancefieldgenerator6",
    "bin/qtdiag6",
    "bin/qtplugininfo6",
    "bin/designer6",
    "bin/assistant6",
    "bin/linguist6",
    "bin/lconvert6",
    "bin/lrelease*",
    "bin/lupdate*",
    "bin/ltext2id6",
    "bin/kmap2qmap6",
    "bin/pixeltool6",
    "bin/wasmdeployqt6",
    "bin/androiddeployqt6",
    "bin/qtpy2cpp*",
    "bin/shiboken_tool.py",
    "bin/requirements-android.txt",
    "bin/deploy*",
    "bin/project*",
    "bin/python3.13-config",
    "bin/python3-config",
    "bin/idle3*",
    "bin/f2py",
    "bin/pydoc*",
    "bin/numpy-config",
    "bin/*-config",
    "bin/*config",
    "lib/*.prl",
]

# PySide6 bindings used by FreeCAD / validation scripts. Everything else is
# optional Qt addons (Quick/Qml/WebEngine/Designer/Charts...) not needed here.
PYSIDE_KEEP = {
    "QtCore", "QtGui", "QtWidgets", "QtUiTools", "QtSvg", "QtSvgWidgets",
    "QtPrintSupport", "QtOpenGL", "QtOpenGLWidgets", "QtNetwork", "QtXml",
    "QtDBus", "QtTest", "QtConcurrent", "QtSql",
}


def is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def rpath_of(path):
    try:
        out = subprocess.run(
            ["readelf", "-d", path], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return ""
    for line in out.splitlines():
        if "RPATH" in line or "RUNPATH" in line:
            return line
    return ""


def fix_rpaths(prefix):
    files = []
    for base in ("bin", "lib", "Mod", "libexec", "sbin"):
        d = os.path.join(prefix, base)
        if not os.path.isdir(d):
            continue
        for root, _dirs, fs in os.walk(d):
            for fn in fs:
                p = os.path.join(root, fn)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                if is_elf(p):
                    files.append(p)

    def needs_fix(p):
        line = rpath_of(p)
        return bool(line) and (" /opt/freecad/" in line or "/opt/freecad/lib" in line or "/opt/freecad/bin" in line)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        to_fix = [p for p in ex.map(lambda p: p if needs_fix(p) else None, files) if p]
    for p in to_fix:
        if p.endswith("/libCoin.so.80.0.10"):
            rp = "$ORIGIN:%s/lib" % prefix
        elif "/Mod/pivy/" in p:
            rp = "$ORIGIN/../../lib:%s/lib" % prefix
        else:
            rp = "%s/lib" % prefix
        subprocess.run(["patchelf", "--set-rpath", rp, p], check=True)
    print("Fixed RUNPATH on %d ELF files" % len(to_fix))


def remove_path(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
        return True
    if os.path.isdir(path):
        shutil.rmtree(path)
        return True
    return False


def prune(prefix):
    removed = 0
    for rel in STALE_PATHS:
        removed += int(remove_path(os.path.join(prefix, rel)))
    for rel in PRUNE_DIRS:
        removed += int(remove_path(os.path.join(prefix, rel)))
    for pat in PRUNE_GLOBS:
        for p in glob.glob(os.path.join(prefix, pat)):
            removed += int(remove_path(p))
    # static libs
    for root, _dirs, fs in os.walk(prefix):
        for fn in fs:
            if fn.endswith(".a"):
                try:
                    os.remove(os.path.join(root, fn))
                    removed += 1
                except OSError:
                    pass
    # remove unused optional PySide6 bindings (QtQuick/Qml/WebEngine/...)
    pyside = os.path.join(prefix, "lib/python3.13/site-packages/PySide6")
    if os.path.isdir(pyside):
        for f in glob.glob(os.path.join(pyside, "Qt*.so")):
            mod = os.path.basename(f).split(".", 1)[0]
            if mod in PYSIDE_KEEP:
                continue
            out = subprocess.run(["ldd", f], capture_output=True, text=True, check=False).stdout
            if mod not in PYSIDE_KEEP or "not found" in out:
                os.remove(f)
                pyi = f[:-3] + ".pyi"
                if os.path.exists(pyi):
                    os.remove(pyi)
                removed += 1
        # optional binding stubs whose .so was never present (e.g. Qt3DCore.pyi)
        for pyi in glob.glob(os.path.join(pyside, "Qt*.pyi")):
            mod = os.path.basename(pyi).split(".", 1)[0]
            if mod not in PYSIDE_KEEP:
                os.remove(pyi)
                removed += 1
        for sub in ("QtAsyncio",):
            removed += int(remove_path(os.path.join(pyside, sub)))
    # pip console scripts
    for f in glob.glob(os.path.join(prefix, "bin/pip*")):
        if os.path.isfile(f) or os.path.islink(f):
            try:
                os.remove(f)
                removed += 1
            except OSError:
                pass
    print("Pruned/removed %d paths" % removed)


def install_module(prefix):
    src = os.path.normpath(os.path.join(HERE, "..", "Mod", "LiteTools"))
    dst = os.path.join(prefix, "Mod", "LiteTools")
    if not os.path.isdir(src):
        return
    os.makedirs(dst, exist_ok=True)
    for fn in os.listdir(src):
        p = os.path.join(src, fn)
        if os.path.isfile(p) and not fn.endswith((".pyc", ".pyo")):
            shutil.copy2(p, os.path.join(dst, fn))
    print("Installed LiteTools module to", dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default=LIBCLEAN_PREFIX)
    args = ap.parse_args()
    fix_rpaths(args.prefix)
    prune(args.prefix)
    install_module(args.prefix)


if __name__ == "__main__":
    main()

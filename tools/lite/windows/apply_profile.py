#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply the FreeCAD Lite profile on Windows.

Adapted from tools/lite/linux/apply_profile.py: the Linux version targets
~/.config/FreeCAD/v27-1/user.cfg and /opt/freecad-lite; on Windows FreeCAD
stores its user configuration in %APPDATA%\\FreeCAD\\v27-1\\user.cfg.

Settings written (idempotent; a timestamped backup is created first):
  * General: default workbench PartDesign
  * Mod/Part: display tessellation MeshDeviation=0.5, MeshAngularDeflection=30
    (screen display only, exports/geometry are not affected)
  * Document: CompressionLevel=3, SaveBinaryBrep=True, SaveThumbnail=False
    (faster saves for large assemblies; binary BRep is still a standard FCStd entry)
  * Mod/Sketcher: AutoRecompute=False
  * TreeView: SyncSelection/SyncView/PreSelection/RecomputeOnDrop/TreeActiveAutoExpand=False,
    AutoRevealSelectedSubElement=True (reveal object row + set owning Part/Body active on 3D
    sub-element or whole-object selection, restore tree state without deactivating on deselect)
  * View: EnablePreselection=False (hover preselection disabled; large load-time win),
    SelectWholeObjectOnSubElement=True (3D click on face/edge/vertex selects whole Body/Part;
    Alt+click keeps atomic sub-element selection, commands with a selection gate fall back)
  * LiteTools: AutoCollapseLargeDocs=True, LargeDocThreshold=1000, FreezeLargeDocRecompute=True

Usage:
  python tools/lite/windows/apply_profile.py
  python tools/lite/windows/apply_profile.py --cfg D:\\path\\user.cfg --module-dir D:\\FreeCAD\\FreeCAD-Lite\\Mod
"""
import argparse
import datetime
import os
import shutil
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))


def default_cfg_path():
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, "FreeCAD", "v27-1", "user.cfg")


def find_group(parent, name):
    for c in parent:
        if c.tag == "FCParamGroup" and c.get("Name") == name:
            return c
    return None


def ensure_group(parent, name):
    g = find_group(parent, name)
    if g is None:
        g = ET.SubElement(parent, "FCParamGroup", {"Name": name})
    return g


def _set_leaf(parent, tag, name, value_attr=None, text=None):
    el = parent.find("%s[@Name='%s']" % (tag, name))
    if el is None:
        el = ET.SubElement(parent, tag, {"Name": name})
    if value_attr is not None:
        el.set("Value", value_attr)
    if text is not None:
        el.text = text
    return el


def set_text(parent, name, value):
    return _set_leaf(parent, "FCText", name, text=value)


def set_bool(parent, name, value):
    return _set_leaf(parent, "FCBool", name, value_attr="1" if value else "0")


def set_int(parent, name, value):
    return _set_leaf(parent, "FCInt", name, value_attr=str(int(value)))


def set_float(parent, name, value):
    return _set_leaf(parent, "FCFloat", name, value_attr="%.12f" % float(value))


def apply_config(cfg_path, backup=True):
    cfg_path = os.path.abspath(cfg_path)
    if not os.path.exists(cfg_path):
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
    if backup and os.path.exists(cfg_path):
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bpath = cfg_path + ".bak-lite-" + ts
        shutil.copy2(cfg_path, bpath)
        print("Backup config:", bpath)

    if os.path.exists(cfg_path):
        tree = ET.parse(cfg_path)
        xml_root = tree.getroot()
    else:
        xml_root = ET.Element("FCParameters")
        tree = ET.ElementTree(xml_root)
    top = find_group(xml_root, "Root")
    if top is None:
        top = ET.SubElement(xml_root, "FCParamGroup", {"Name": "Root"})

    base = ensure_group(top, "BaseApp")
    prefs = ensure_group(base, "Preferences")

    general = ensure_group(prefs, "General")
    set_text(general, "AutoloadModule", "PartDesignWorkbench")
    set_text(general, "LastModule", "PartDesignWorkbench")

    mod = ensure_group(prefs, "Mod")
    part = ensure_group(mod, "Part")
    set_float(part, "MeshDeviation", 0.5)
    set_float(part, "MeshAngularDeflection", 30.0)
    sketcher = ensure_group(mod, "Sketcher")
    set_bool(sketcher, "AutoRecompute", False)

    document = ensure_group(prefs, "Document")
    set_int(document, "CompressionLevel", 3)
    set_bool(document, "SaveBinaryBrep", True)
    set_bool(document, "SaveThumbnail", False)

    treeview = ensure_group(prefs, "TreeView")
    for key in ("SyncSelection", "SyncView", "PreSelection",
                "RecomputeOnDrop", "TreeActiveAutoExpand"):
        set_bool(treeview, key, False)
    set_bool(treeview, "AutoRevealSelectedSubElement", True)

    view = ensure_group(prefs, "View")
    set_bool(view, "EnablePreselection", False)
    set_bool(view, "EnableSelection", True)
    set_bool(view, "SelectWholeObjectOnSubElement", True)

    lite = ensure_group(prefs, "LiteTools")
    set_bool(lite, "AutoCollapseLargeDocs", True)
    set_int(lite, "LargeDocThreshold", 1000)
    set_bool(lite, "FreezeLargeDocRecompute", True)

    if hasattr(ET, "indent"):
        ET.indent(tree, space="  ")
    tree.write(cfg_path, encoding="utf-8", xml_declaration=True)
    print("Applied Lite profile to", cfg_path)


def install_ltools(module_dir):
    src = os.path.normpath(os.path.join(HERE, "..", "Mod", "LiteTools"))
    if not os.path.isdir(src):
        raise SystemExit("LiteTools module not found: " + src)
    dst = os.path.join(os.path.abspath(module_dir), "LiteTools")
    shutil.copytree(src, dst, dirs_exist_ok=True)
    print("Installed LiteTools module to", dst)


def main():
    ap = argparse.ArgumentParser(description="Apply the FreeCAD Lite profile on Windows")
    ap.add_argument("--cfg", default=default_cfg_path(),
                    help="path to user.cfg (default: %%APPDATA%%\\FreeCAD\\v27-1\\user.cfg)")
    ap.add_argument("--module-dir", default=None,
                    help="also copy the LiteTools module into <module-dir>\\LiteTools")
    ap.add_argument("--no-backup", action="store_true", help="do not back up user.cfg")
    args = ap.parse_args()
    apply_config(args.cfg, backup=not args.no_backup)
    if args.module_dir:
        install_ltools(args.module_dir)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply the FreeCAD Lite profile.

Idempotently updates the user configuration:
  * removes preferences/toolbars of removed modules
  * applies large-assembly and export/import defaults
  * installs macros, shortcuts, and the "朱雀常用" toolbar
  * installs templates and the LiteTools startup module

A timestamped backup of user.cfg and the macro directory is created first.
"""

import argparse
import os
import shutil
import stat
import sys
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
LITE_DIR = os.path.normpath(os.path.join(HERE, ".."))
DEFAULT_CFG = os.path.expanduser("~/.config/FreeCAD/v27-1/user.cfg")
DEFAULT_MACRO_DIR = os.path.expanduser("~/.local/share/FreeCAD/v27-1/Macro")
DEFAULT_TEMPLATES_DIR = "/home/pc/github_repos/3d_printer_design/templates"
DEFAULT_MODULE_DIR = "/opt/freecad-lite/Mod/LiteTools"
DEFAULT_BACKUP_DIR = "/home/pc/backup"

MACROS = [
    ("TreeCollapseParent.FCMacro", "折叠所选项目的父层级", "Ctrl+Alt+P"),
    ("TreeCollapseAll.FCMacro", "折叠所有项目", "Ctrl+Alt+A"),
    ("CollapseSiblings.FCMacro", "折叠同级节点", "Ctrl+Alt+S"),
    ("ExpandOneLevel.FCMacro", "向下展开一层", "Ctrl+Alt+E"),
    ("ShowOnlySelected.FCMacro", "只显示选中对象", "Ctrl+Alt+O"),
    ("HideSelected.FCMacro", "隐藏选中对象", "Ctrl+Alt+H"),
    ("ShowAllObjects.FCMacro", "显示全部对象", "Ctrl+Alt+U"),
    ("FindObject.FCMacro", "查找对象", "Ctrl+Alt+F"),
    ("ToggleAutoRecompute.FCMacro", "切换自动重算", "Ctrl+Alt+R"),
    ("MeasureSelection.FCMacro", "测量选中对象", "Ctrl+Alt+M"),
    ("NewFromTemplate.FCMacro", "从模板新建", "Ctrl+Alt+N"),
    ("ExportSTL.FCMacro", "导出 STL", "Ctrl+Alt+X"),
    ("ExportSTEP.FCMacro", "导出 STEP", "Ctrl+Alt+Shift+X"),
]

TOOLBAR_NAME = "朱雀常用"
TREE_TOOLBAR_NAME = "树折叠"

STALE_PREF_GROUPS = [
    "CAM", "OpenSCAD", "Fem", "Help", "Start", "Arch", "Draft",
    "Measure", "TechDraw", "Material", "Path",
]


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


def remove_group(parent, name):
    g = find_group(parent, name)
    if g is not None:
        parent.remove(g)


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


def remove_param(parent, name):
    for tag in ("FCText", "FCBool", "FCInt", "FCUInt", "FCFloat"):
        el = parent.find("%s[@Name='%s']" % (tag, name))
        if el is not None:
            parent.remove(el)


def ensure_all_group(root, path):
    cur = root
    for name in path.split("/"):
        cur = ensure_group(cur, name)
    return cur


def backup(cfg_path, macro_dir, backup_dir):
    ts = time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(backup_dir, exist_ok=True)
    if os.path.exists(cfg_path):
        dst = os.path.join(backup_dir, "freecad-user-cfg-%s-before-lite-profile.cfg" % ts)
        shutil.copy2(cfg_path, dst)
        print("Backup config:", dst)
    if os.path.isdir(macro_dir):
        dst = os.path.join(backup_dir, "freecad-macros-%s-before-lite-profile" % ts)
        if not os.path.exists(dst):
            shutil.copytree(macro_dir, dst)
            print("Backup macros:", dst)


def install_assets(args):
    os.makedirs(args.macro_dir, exist_ok=True)
    src_macro = os.path.join(LITE_DIR, "Macro")
    for fn in sorted(os.listdir(src_macro)):
        if fn.endswith(".FCMacro"):
            shutil.copy2(os.path.join(src_macro, fn), os.path.join(args.macro_dir, fn))
    print("Installed macros to", args.macro_dir)

    src_templates = os.path.join(LITE_DIR, "templates")
    if os.path.isdir(src_templates):
        os.makedirs(args.templates_dir, exist_ok=True)
        for fn in sorted(os.listdir(src_templates)):
            if fn.endswith(".FCStd"):
                dst = os.path.join(args.templates_dir, fn)
                if not os.path.exists(dst):
                    shutil.copy2(os.path.join(src_templates, fn), dst)
                    print("Installed template:", dst)

    src_module = os.path.join(LITE_DIR, "Mod", "LiteTools")
    if os.path.isdir(src_module) and args.module_dir:
        os.makedirs(args.module_dir, exist_ok=True)
        for fn in sorted(os.listdir(src_module)):
            src = os.path.join(src_module, fn)
            if os.path.isfile(src) and not fn.endswith((".pyc", ".pyo")):
                shutil.copy2(src, os.path.join(args.module_dir, fn))
        print("Installed LiteTools module to", args.module_dir)


def apply_config(cfg_path, args):
    tree = ET.parse(cfg_path)
    xml_root = tree.getroot()
    top = find_group(xml_root, "Root")
    if top is None:
        raise SystemExit("Root parameter group not found in " + cfg_path)
    base = ensure_group(top, "BaseApp")
    prefs = ensure_group(base, "Preferences")

    # General defaults
    general = ensure_group(prefs, "General")
    set_text(general, "AutoloadModule", "PartDesignWorkbench")
    set_text(general, "LastModule", "PartDesignWorkbench")

    # Remove preferences of modules that are not shipped anymore
    mod = ensure_group(prefs, "Mod")
    for name in STALE_PREF_GROUPS:
        remove_group(mod, name)
    mesh = ensure_group(mod, "Mesh")
    remove_group(mesh, "Meshing")
    set_float(mesh, "MaxDeviationExport", 0.05)
    set_float(mesh, "ExportAngularDeflection", 15.0)
    set_int(mesh, "ExportMaxFacets", 30000)
    set_float(mesh, "ExportMinFacetArea", 0.0001)
    set_float(mesh, "ExportMinFacetEdge", 0.0001)
    set_bool(mesh, "ExportStrictQuality", True)
    set_bool(mesh, "ExportAmfCompressed", True)
    set_bool(mesh, "Export3mfModel", True)
    # clean obsolete snap path
    for tag in ("FCText", "FCBool", "FCInt", "FCUInt", "FCFloat"):
        for el in list(mesh.findall(tag)):
            if el.tag == "FCText" and el.text and "/snap/freecad" in el.text:
                mesh.remove(el)

    # Part display tessellation (screen only, does not affect exports)
    part = ensure_group(mod, "Part")
    set_float(part, "MeshDeviation", 0.5)
    set_float(part, "MeshAngularDeflection", 30.0)
    ensure_group(part, "General")
    step = ensure_group(part, "STEP")
    set_int(step, "Unit", 0)  # mm
    set_bool(step, "VisibleExportDialog", False)
    set_bool(step, "VisibleImportDialog", False)
    iges = ensure_group(part, "IGES")
    set_int(iges, "Unit", 0)  # mm
    set_bool(iges, "SkipBlankEntities", True)

    # Sketcher: no implicit auto recompute
    sketcher = ensure_group(mod, "Sketcher")
    set_bool(sketcher, "AutoRecompute", False)

    # Faster saves for large assemblies
    document = ensure_group(prefs, "Document")
    set_int(document, "CompressionLevel", 3)
    set_bool(document, "SaveBinaryBrep", True)
    set_bool(document, "SaveThumbnail", False)

    # Large assembly interaction defaults
    treeview = ensure_group(prefs, "TreeView")
    set_bool(treeview, "SyncSelection", False)
    set_bool(treeview, "SyncView", False)
    set_bool(treeview, "PreSelection", False)
    set_bool(treeview, "RecomputeOnDrop", False)
    set_bool(treeview, "TreeActiveAutoExpand", False)
    set_bool(treeview, "AutoRevealSelectedSubElement", True)

    view = ensure_group(prefs, "View")
    set_bool(view, "EnablePreselection", False)
    set_bool(view, "EnableSelection", True)
    set_bool(view, "SelectWholeObjectOnSubElement", True)

    main_window = ensure_group(prefs, "MainWindow")
    remove_param(main_window, "QuickMeasureEnabled")

    # LiteTools preferences
    lite = ensure_group(prefs, "LiteTools")
    set_bool(lite, "AutoCollapseLargeDocs", True)
    set_int(lite, "LargeDocThreshold", 1000)
    set_bool(lite, "FreezeLargeDocRecompute", True)
    set_text(lite, "TemplatesDir", args.templates_dir)

    # --- macros and shortcuts ---
    macros_grp = ensure_group(ensure_group(base, "Macro"), "Macros")
    existing_by_script = {}
    used_names = set()
    for g in macros_grp.findall("FCParamGroup"):
        name = g.get("Name")
        if name:
            used_names.add(name)
        sc = g.find("FCText[@Name='Script']")
        if sc is not None and sc.text:
            existing_by_script[sc.text] = name

    command_names = []
    for script, menu, keys in MACROS:
        name = existing_by_script.get(script)
        if not name:
            i = 0
            while "Std_Macro_%d" % i in used_names:
                i += 1
            name = "Std_Macro_%d" % i
            used_names.add(name)
        g = find_group(macros_grp, name)
        if g is None:
            g = ET.SubElement(macros_grp, "FCParamGroup", {"Name": name})
        set_text(g, "Script", script)
        set_text(g, "Menu", menu)
        set_text(g, "Tooltip", menu)
        if g.find("FCText[@Name='WhatsThis']") is None:
            set_text(g, "WhatsThis", "")
        if g.find("FCText[@Name='Statustip']") is None:
            set_text(g, "Statustip", "")
        if g.find("FCText[@Name='Pixmap']") is None:
            set_text(g, "Pixmap", "")
        if g.find("FCText[@Name='Accel']") is None:
            set_text(g, "Accel", "")
        set_bool(g, "System", False)
        command_names.append((name, keys))

    shortcut = ensure_group(prefs, "Shortcut")
    priorities = ensure_group(shortcut, "Priorities")
    # check for shortcut collisions with non-managed commands
    managed_names = {name for name, _ in command_names}
    existing_shortcuts = {}
    for el in shortcut.findall("FCText"):
        nm = el.get("Name", "")
        val = (el.text or "").strip()
        if nm and val and nm not in managed_names:
            existing_shortcuts.setdefault(val.lower(), []).append(nm)
    max_prio = 100
    for el in priorities.findall("FCInt"):
        try:
            max_prio = max(max_prio, int(el.get("Value", "0")))
        except ValueError:
            pass
    for name, keys in command_names:
        if keys and keys.lower() in existing_shortcuts:
            print(
                "WARNING: shortcut %s for %s conflicts with %s"
                % (keys, name, existing_shortcuts[keys.lower()])
            )
        set_text(shortcut, name, keys)
        old = priorities.find("FCInt[@Name='%s']" % name)
        if old is not None and old.get("Value"):
            max_prio = max(max_prio, int(old.get("Value", "0")))
        else:
            max_prio += 1
            set_int(priorities, name, max_prio)

    # --- global toolbars ---
    wb = ensure_group(base, "Workbench")
    gl = ensure_group(wb, "Global")
    tb = ensure_group(gl, "Toolbar")
    used_custom = {g.get("Name", "") for g in tb.findall("FCParamGroup")}

    # existing hidden tree toolbar
    tree_target = None
    for g in tb.findall("FCParamGroup"):
        nm = g.find("FCText[@Name='Name']")
        if nm is not None and nm.text == TREE_TOOLBAR_NAME:
            tree_target = g
    if tree_target is None:
        i = 1
        while "Custom_%d" % i in used_custom:
            i += 1
        tree_target = ET.SubElement(tb, "FCParamGroup", {"Name": "Custom_%d" % i})
        used_custom.add("Custom_%d" % i)
    set_text(tree_target, "Name", TREE_TOOLBAR_NAME)
    set_bool(tree_target, "Active", True)
    for name, _ in command_names[:2]:
        set_text(tree_target, name, "")

    # visible "朱雀常用" toolbar
    macro_by_script = {}
    for i in range(len(MACROS)):
        macro_by_script[MACROS[i][0]] = command_names[i][0]
    toolbar_items = [
        "PartDesign_Body",
        "PartDesign_NewSketch",
        "PartDesign_Pad",
        "PartDesign_Pocket",
        "PartDesign_Revolution",
        "PartDesign_CompDatums",
        "Std_Refresh",
        "ShowOnlySelected.FCMacro",
        "HideSelected.FCMacro",
        "ShowAllObjects.FCMacro",
        "MeasureSelection.FCMacro",
        "NewFromTemplate.FCMacro",
        "ExportSTL.FCMacro",
        "ExportSTEP.FCMacro",
        "ToggleAutoRecompute.FCMacro",
    ]
    main_target = None
    for g in tb.findall("FCParamGroup"):
        nm = g.find("FCText[@Name='Name']")
        if nm is not None and nm.text == TOOLBAR_NAME:
            main_target = g
    if main_target is None:
        i = 1
        while "Custom_%d" % i in used_custom:
            i += 1
        main_target = ET.SubElement(tb, "FCParamGroup", {"Name": "Custom_%d" % i})
        used_custom.add("Custom_%d" % i)
    set_text(main_target, "Name", TOOLBAR_NAME)
    set_bool(main_target, "Active", True)
    # clear previous entries and set fresh list
    for tag in ("FCText", "FCBool"):
        for el in list(main_target.findall(tag)):
            if el.get("Name") != "Name":
                main_target.remove(el)
    for item in toolbar_items:
        cmd = macro_by_script.get(item, item)
        set_text(main_target, cmd, "")

    mw = ensure_group(base, "MainWindow")
    tbs = ensure_group(mw, "Toolbars")
    set_bool(tbs, TREE_TOOLBAR_NAME, False)
    set_bool(tbs, TOOLBAR_NAME, True)

    # write atomically
    tmp = cfg_path + ".tmp-apply"
    ET.indent(tree, "  ")
    tree.write(tmp, encoding="UTF-8", xml_declaration=True)
    try:
        os.chmod(tmp, stat.S_IMODE(os.stat(cfg_path).st_mode))
    except OSError:
        pass
    os.replace(tmp, cfg_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=DEFAULT_CFG)
    ap.add_argument("--macro-dir", default=DEFAULT_MACRO_DIR)
    ap.add_argument("--templates-dir", default=DEFAULT_TEMPLATES_DIR)
    ap.add_argument("--module-dir", default=DEFAULT_MODULE_DIR)
    ap.add_argument("--backup-dir", default=DEFAULT_BACKUP_DIR)
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--no-assets", action="store_true")
    args = ap.parse_args()
    if not args.no_backup:
        backup(args.config, args.macro_dir, args.backup_dir)
    if not args.no_assets:
        install_assets(args)
    apply_config(args.config, args)
    print("Applied lite profile to", args.config)


if __name__ == "__main__":
    main()

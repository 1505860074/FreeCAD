#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble a pruned "FreeCAD Lite" runtime directory from a LibPack build tree.

Mirrors the pruning intent of tools/lite/linux/post_install.py (Linux, conda prefix),
adapted to the Windows LibPack build layout (bin/, Mod/, data/, Ext/, doc/):

  * keeps FreeCAD's own binaries and the DLL import closure they actually need
  * drops the LibPack toolchain payload that FREECAD_COPY_LIBPACK_BIN_TO_BUILD
    copies into build/lite/bin (LLVM/Clang, lldb, qmake/moc/uic, gmsh, swig, VTK,
    MED/Netgen, unused Qt modules ...)
  * prunes Python site-packages to what the Lite modules import (numpy, Pillow,
    PyYAML, shiboken6, PySide6 with only the Qt modules FreeCAD uses)

Usage:
  python tools/lite/windows/make_lite_install.py
  python tools/lite/windows/make_lite_install.py --src build/lite --dst D:\\FreeCAD\\FreeCAD-Lite --profile --shortcut

With --profile the LiteTools module (tools/lite/Mod/LiteTools) is installed into
<dst>/Mod/LiteTools and the FreeCAD Lite profile is written to the Windows
user.cfg (%APPDATA%\\FreeCAD\\v27-1\\user.cfg) via apply_profile.py.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

PYSIDE_KEEP = {
    'QtCore', 'QtGui', 'QtWidgets', 'QtUiTools', 'QtSvg', 'QtSvgWidgets',
    'QtPrintSupport', 'QtOpenGL', 'QtOpenGLWidgets', 'QtNetwork', 'QtXml',
    'QtDBus', 'QtTest', 'QtConcurrent', 'QtSql',
}

# site-packages packages that stay complete (imported by FreeCAD Python code or PySide6)
SITE_KEEP = ['numpy', 'numpy.libs', 'PIL', 'yaml', 'shiboken6',
             'packaging', 'pyparsing', 'dateutil', 'six']
# Qt plugin dirs copied from bin root
PLUGIN_DIRS = ['platforms', 'imageformats', 'styles', 'sqldrivers', 'tls', 'iconengines']

SRC = DST = SRC_BIN = DST_BIN = SITE = DST_SITE = None


def pe_imports(path):
    """Return the (lower-case) names of the import + delay-import DLLs of a PE file."""
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except Exception:
        return []
    if len(data) < 0x100 or data[:2] != b'MZ':
        return []
    e = struct.unpack_from('<I', data, 0x3c)[0]
    if data[e:e + 4] != b'PE\0\0':
        return []
    coff = e + 4
    _machine, nsec, _ts, _symptr, _nsym, optsize, _chars = struct.unpack_from('<HHIIIHH', data, coff)
    opt = coff + 20
    magic = struct.unpack_from('<H', data, opt)[0]
    if magic == 0x20b:
        dd = opt + 112
    elif magic == 0x10b:
        dd = opt + 96
    else:
        return []
    secs = []
    so = opt + optsize
    for i in range(nsec):
        s = so + i * 40
        vsz, va, rsz, rptr = struct.unpack_from('<IIII', data, s + 8)
        secs.append((va, vsz, rptr, rsz))

    def rva2off(rva):
        for va, vsz, rptr, rsz in secs:
            if va <= rva < va + max(vsz, rsz):
                return rva - va + rptr
        return None

    def cstr(rva):
        o = rva2off(rva)
        if o is None:
            return None
        end = data.find(b'\0', o)
        if end < 0:
            return None
        return data[o:end].decode('ascii', 'replace')

    names = []
    imp_rva, _imp_sz = struct.unpack_from('<II', data, dd + 8)
    if imp_rva:
        o = rva2off(imp_rva)
        while o is not None and o + 20 <= len(data):
            ilt, _ts2, _fc, name_rva, iat = struct.unpack_from('<IIIII', data, o)
            if ilt == 0 and name_rva == 0 and iat == 0:
                break
            n = cstr(name_rva)
            if n:
                names.append(n.lower())
            o += 20
    # delay import directory (data directory index 13)
    if len(data) >= dd + 14 * 8:
        d_rva, _d_sz = struct.unpack_from('<II', data, dd + 13 * 8)
        if d_rva:
            o = rva2off(d_rva)
            while o is not None and o + 32 <= len(data):
                _attrs, name_rva, hmod = struct.unpack_from('<III', data, o)
                if name_rva == 0 and hmod == 0:
                    break
                n = cstr(name_rva)
                if n:
                    names.append(n.lower())
                o += 32
    return names


def copy_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def dir_size(p):
    return sum(os.path.getsize(os.path.join(dp, x)) for dp, dn, fn in os.walk(p) for x in fn)


def copy_pyside():
    src = os.path.join(SITE, 'PySide6')
    dst = os.path.join(DST_SITE, 'PySide6')
    os.makedirs(dst, exist_ok=True)
    roots = []
    for f in os.listdir(src):
        p = os.path.join(src, f)
        if os.path.isfile(p) and f.endswith('.py') and os.path.getsize(p) < 262144:
            copy_file(p, os.path.join(dst, f))
    for mod in sorted(PYSIDE_KEEP):
        p = os.path.join(src, mod + '.pyd')
        if os.path.isfile(p):
            copy_file(p, os.path.join(dst, mod + '.pyd'))
            roots.append(p)
    sp = os.path.join(src, 'plugins')
    if os.path.isdir(sp):
        shutil.copytree(sp, os.path.join(dst, 'plugins'), dirs_exist_ok=True)
        for dp, dn, fn in os.walk(os.path.join(sp, 'platforms')):
            for f in fn:
                roots.append(os.path.join(dp, f))
    search = [src, os.path.join(SITE, 'shiboken6'), os.path.join(SITE, 'numpy.libs'), SRC_BIN]

    def dst_for(p):
        return p.replace(src, dst) if p.startswith(src) else p.replace(SRC_BIN, DST_BIN)

    seen = set(x.lower() for x in roots)
    stack = list(roots)
    while stack:
        cur = stack.pop()
        for name in pe_imports(cur):
            if name in seen:
                continue
            found = None
            for d in [os.path.dirname(cur)] + search:
                cand = os.path.join(d, name)
                if os.path.isfile(cand):
                    found = cand
                    break
            if not found:
                continue  # OS system dll
            seen.add(name)
            copy_file(found, dst_for(found))
            stack.append(found)
    return roots


def make_shortcut(dst, name):
    target = os.path.join(dst, 'bin', 'FreeCAD.exe')
    lnk = os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs', name + '.lnk')
    ps = ("$ws = New-Object -ComObject WScript.Shell; "
          "$sc = $ws.CreateShortcut('{lnk}'); "
          "$sc.TargetPath = '{target}'; "
          "$sc.WorkingDirectory = '{wd}'; "
          "$sc.IconLocation = '{target},0'; "
          "$sc.Description = 'FreeCAD Lite'; "
          "$sc.Save()").format(lnk=lnk, target=target, wd=os.path.dirname(target))
    subprocess.run(['powershell', '-NoProfile', '-Command', ps], check=True)
    print('shortcut:', lnk)


def assemble():
    if os.path.exists(DST):
        print('removing old', DST)
        shutil.rmtree(DST)
    os.makedirs(DST_BIN, exist_ok=True)
    os.makedirs(DST_SITE, exist_ok=True)

    # --- static runtime trees ---
    for d in ('Mod', 'data', 'Ext', 'doc'):
        s = os.path.join(SRC, d)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(DST, d), dirs_exist_ok=True)
        elif os.path.isfile(s):
            copy_file(s, os.path.join(DST, d))

    # --- bin root: FreeCAD own files + Qt plugins + python bits ---
    roots = []
    for f in os.listdir(SRC_BIN):
        p = os.path.join(SRC_BIN, f)
        if os.path.isfile(p):
            lf = f.lower()
            if f.startswith('FreeCAD') or lf in ('python.exe', 'pythonw.exe', 'qt.conf'):
                copy_file(p, os.path.join(DST_BIN, f))
                if lf.endswith(('.exe', '.dll', '.pyd')):
                    roots.append(p)
    for d in PLUGIN_DIRS:
        s = os.path.join(SRC_BIN, d)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(DST_BIN, d), dirs_exist_ok=True)
            for dp, dn, fn in os.walk(s):
                for f in fn:
                    if f.lower().endswith(('.dll', '.exe', '.pyd')):
                        roots.append(os.path.join(dp, f))

    # python extension dirs
    for d in ('DLLs', 'share'):
        s = os.path.join(SRC_BIN, d)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(DST_BIN, d), dirs_exist_ok=True)
    dlls_dir = os.path.join(DST_BIN, 'DLLs')
    for dp, dn, fn in os.walk(dlls_dir):
        for f in fn:
            if f.lower().endswith(('.dll', '.pyd')):
                rel = os.path.relpath(dp, dlls_dir)
                roots.append(os.path.join(SRC_BIN, 'DLLs', '' if rel == '.' else rel, f))

    # --- Python stdlib (all) + pruned site-packages ---
    src_lib = os.path.join(SRC_BIN, 'Lib')
    dst_lib = os.path.join(DST_BIN, 'Lib')
    for f in os.listdir(src_lib):
        if f == 'site-packages':
            continue
        s = os.path.join(src_lib, f)
        t = os.path.join(dst_lib, f)
        if os.path.isdir(s):
            shutil.copytree(s, t, dirs_exist_ok=True)
        else:
            copy_file(s, t)

    kept = []
    for f in os.listdir(SITE):
        s = os.path.join(SITE, f)
        t = os.path.join(DST_SITE, f)
        if f == 'PySide6':
            continue
        sz = os.path.getsize(s) if os.path.isfile(s) else dir_size(s)
        if f in SITE_KEEP or sz <= 2 * 1048576:
            if os.path.isdir(s):
                shutil.copytree(s, t, dirs_exist_ok=True)
            else:
                copy_file(s, t)
            kept.append(f)
    copy_pyside()
    print('site-packages kept:', len(kept), '+ PySide6 (pruned to %d Qt modules)' % len(PYSIDE_KEEP))

    # --- DLL import closure from all runtime binaries ---
    search = [SRC_BIN, os.path.join(SITE, 'PySide6'), os.path.join(SITE, 'shiboken6'),
              os.path.join(SITE, 'numpy.libs'), os.path.join(SITE, 'PIL')]
    all_roots = list(roots)
    for base in (os.path.join(DST, 'Mod'), os.path.join(DST_BIN, 'Lib', 'site-packages')):
        for dp, dn, fn in os.walk(base):
            for f in fn:
                if f.lower().endswith(('.pyd', '.dll', '.exe')):
                    all_roots.append(os.path.join(dp, f).replace(DST, SRC, 1))
    all_roots = [p for p in all_roots if os.path.isfile(p)]

    # Each (dll name, importer directory) pair is resolved once: a copy found in
    # PySide6/ does not satisfy a bin-root importer (and vice versa).
    seen_pairs = set()
    stack = []
    copied = 0

    def push_imports(path):
        for n in pe_imports(path):
            key = (n, os.path.dirname(path).lower())
            if key not in seen_pairs:
                seen_pairs.add(key)
                stack.append((n, path))

    for r in all_roots:
        push_imports(r)
    while stack:
        name, importer = stack.pop()
        imp_dir = os.path.dirname(importer)
        if os.path.normcase(imp_dir).startswith(os.path.normcase(DST)):
            src_dir = imp_dir.replace(DST, SRC, 1)
            src_dir = src_dir if os.path.isdir(src_dir) else None
        else:
            src_dir = imp_dir
        # importer's own directory first, then the bin root, then other site-packages
        order = []
        if src_dir:
            order.append(src_dir)
        order.append(SRC_BIN)
        order.extend(search[1:])
        found = None
        for d in order:
            c = os.path.join(d, name)
            if os.path.isfile(c):
                found = c
                break
        if not found:
            continue  # OS system DLL
        dst_target = found.replace(SRC, DST, 1)
        if os.path.isfile(dst_target):
            push_imports(found)
            continue
        copy_file(found, dst_target)
        copied += 1
        push_imports(found)
    print('closure dll copies:', copied, 'resolved pairs:', len(seen_pairs))

    total = dir_size(DST)
    print('INSTALL DIR: %s  total %.1f MB' % (DST, total / 1048576))
    for d in sorted(os.listdir(DST)):
        p = os.path.join(DST, d)
        if os.path.isdir(p):
            print('  %-8s %8.1f MB' % (d, dir_size(p) / 1048576))


def main():
    global SRC, DST, SRC_BIN, DST_BIN, SITE, DST_SITE
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.abspath(os.path.join(here, '..', '..', '..'))
    ap = argparse.ArgumentParser(description='Assemble a pruned FreeCAD Lite runtime from build/lite')
    ap.add_argument('--src', default=os.path.join(repo, 'build', 'lite'),
                    help='build tree produced by build_lite.ps1 (default: <repo>/build/lite)')
    ap.add_argument('--dst', default=os.path.join(repo, 'dist', 'windows', 'FreeCAD-Lite'),
                    help='install/runtime output directory (default: <repo>/dist/windows/FreeCAD-Lite)')
    ap.add_argument('--profile', action='store_true',
                    help='install LiteTools into <dst>/Mod and apply the Lite profile to user.cfg')
    ap.add_argument('--profile-cfg', default=None,
                    help='user.cfg to modify with --profile (default: %%APPDATA%%\\FreeCAD\\v27-1\\user.cfg)')
    ap.add_argument('--shortcut', nargs='?', const='FreeCAD Lite', default=None, metavar='NAME',
                    help='also create a Start Menu shortcut (default name: FreeCAD Lite)')
    args = ap.parse_args()
    SRC = os.path.abspath(args.src)
    DST = os.path.abspath(args.dst)
    if not os.path.isdir(os.path.join(SRC, 'bin')) or not os.path.isdir(os.path.join(SRC, 'Mod')):
        sys.exit('build tree not found: %s (run build_lite.ps1 first)' % SRC)
    SRC_BIN = os.path.join(SRC, 'bin')
    DST_BIN = os.path.join(DST, 'bin')
    SITE = os.path.join(SRC_BIN, 'Lib', 'site-packages')
    DST_SITE = os.path.join(DST_BIN, 'Lib', 'site-packages')
    assemble()
    if args.profile:
        sys.path.insert(0, here)
        import apply_profile
        apply_profile.install_ltools(os.path.join(DST, 'Mod'))
        cfg = args.profile_cfg or apply_profile.default_cfg_path()
        apply_profile.apply_config(cfg)
    if args.shortcut:
        make_shortcut(DST, args.shortcut)


if __name__ == '__main__':
    main()

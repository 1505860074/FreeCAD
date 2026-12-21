#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Snapshot and restore build metadata for FreeCAD Lite.

The build directory contains metadata that is not tracked by Git but is
required for incremental builds (CMakeCache.txt, build.ninja, .ninja_log,
CMake compiler detection files, ...).  A failed CMake configure can overwrite
part of that state.  This tool snapshots the metadata before configure and
can restore the latest snapshot if configure fails.

Shared by the Linux and (once wired) Windows Lite entry scripts.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

SNAPSHOT_DIR_NAME = ".build-cache-backups"
MANIFEST_NAME = "manifest.json"

DEFAULT_RELATIVE_FILES = [
    "CMakeCache.txt",
    "build.ninja",
    ".ninja_log",
    "CMakeFiles/rules.ninja",
    "CMakeFiles/cmake.verify_globs",
]

COMPILER_SCAN_PATTERNS = [
    "*/CMakeSystem.cmake",
    "*/CMakeCCompiler.cmake",
    "*/CMakeCXXCompiler.cmake",
]


def snapshot_root(build_dir: Path) -> Path:
    return build_dir / SNAPSHOT_DIR_NAME


def discover_files(build_dir: Path, extra_files: list[str] | None = None) -> list[str]:
    found: list[str] = []

    def add(rel: str) -> None:
        rel = Path(rel).as_posix()
        if rel not in found:
            found.append(rel)

    for rel in DEFAULT_RELATIVE_FILES:
        if (build_dir / rel).is_file():
            add(rel)

    cmake_files = build_dir / "CMakeFiles"
    if cmake_files.is_dir():
        for pattern in COMPILER_SCAN_PATTERNS:
            for path in sorted(cmake_files.glob(pattern)):
                if path.is_file():
                    add(path.relative_to(build_dir).as_posix())

    for rel in extra_files or []:
        path = Path(rel)
        if path.is_absolute():
            try:
                rel = path.resolve().relative_to(build_dir.resolve()).as_posix()
            except ValueError:
                print(f"warning: skipping file outside build dir: {path}", file=sys.stderr)
                continue
        else:
            rel = path.as_posix()
        if (build_dir / rel).is_file():
            add(rel)
        else:
            print(f"warning: snapshot file not found, skipped: {rel}", file=sys.stderr)

    return found


def list_snapshots(build_dir: Path) -> list[Path]:
    root = snapshot_root(build_dir)
    if not root.is_dir():
        return []
    snaps = [p for p in root.iterdir() if p.is_dir() and (p / MANIFEST_NAME).is_file()]
    return sorted(snaps, key=lambda p: p.name, reverse=True)


def next_snapshot_dir(build_dir: Path) -> Path:
    root = snapshot_root(build_dir)
    root.mkdir(parents=True, exist_ok=True)
    base = time.strftime("%Y%m%d-%H%M%S")
    candidate = root / base
    suffix = 1
    while candidate.exists():
        candidate = root / f"{base}-{suffix}"
        suffix += 1
    return candidate


def prune_snapshots(build_dir: Path, retain: int) -> None:
    if retain <= 0:
        return
    snaps = list_snapshots(build_dir)
    for old in snaps[retain:]:
        shutil.rmtree(old, ignore_errors=True)


def cmd_backup(args: argparse.Namespace) -> int:
    build_dir = Path(args.build_dir).resolve()
    if not build_dir.is_dir():
        print(f"build dir does not exist, skip snapshot: {build_dir}")
        return 0

    files = discover_files(build_dir, args.files)
    if not files:
        print("no build metadata found, skip snapshot")
        return 0

    snap_dir = next_snapshot_dir(build_dir)
    payload_dir = snap_dir / "files"
    copied: list[str] = []
    try:
        for rel in files:
            src = build_dir / rel
            dst = payload_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(rel)
        manifest = {
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "label": args.label or "",
            "build_dir": str(build_dir),
            "files": copied,
        }
        (snap_dir / MANIFEST_NAME).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except Exception as exc:
        shutil.rmtree(snap_dir, ignore_errors=True)
        print(f"error: snapshot failed: {exc}", file=sys.stderr)
        return 1

    prune_snapshots(build_dir, args.retain)
    print(f"build metadata snapshot: {snap_dir.name} ({len(copied)} files)")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    build_dir = Path(args.build_dir).resolve()
    snaps = list_snapshots(build_dir)
    if not snaps:
        print("no build metadata snapshot available", file=sys.stderr)
        return 1

    if args.snapshot:
        matches = [p for p in snaps if p.name == args.snapshot]
        if not matches:
            print(f"snapshot not found: {args.snapshot}", file=sys.stderr)
            return 1
        snap = matches[0]
    else:
        snap = snaps[0]

    manifest_path = snap / MANIFEST_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"error: invalid snapshot manifest {manifest_path}: {exc}", file=sys.stderr)
        return 1

    restored = []
    for rel in manifest.get("files", []):
        src = snap / "files" / rel
        dst = build_dir / rel
        if not src.is_file():
            print(f"error: snapshot file missing: {src}", file=sys.stderr)
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        restored.append(rel)

    print(f"restored build metadata snapshot {snap.name}: {len(restored)} files")
    for rel in restored:
        print(f"  {rel}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    build_dir = Path(args.build_dir).resolve()
    snaps = list_snapshots(build_dir)
    if not snaps:
        print("no build metadata snapshot")
        return 0
    for snap in snaps:
        try:
            manifest = json.loads((snap / MANIFEST_NAME).read_text(encoding="utf-8"))
            created = manifest.get("created", "")
            label = manifest.get("label", "")
            count = len(manifest.get("files", []))
        except Exception:
            created, label, count = "", "", 0
        extra = f" [{label}]" if label else ""
        print(f"{snap.name}  files={count}  created={created}{extra}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FreeCAD Lite build metadata snapshots")
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="snapshot build metadata")
    p_backup.add_argument("--build-dir", required=True)
    p_backup.add_argument("--retain", type=int, default=5, help="number of snapshots to keep (default: 5)")
    p_backup.add_argument("--label", default="", help="optional snapshot label")
    p_backup.add_argument("files", nargs="*", help="extra build-relative files to include")
    p_backup.set_defaults(func=cmd_backup)

    p_restore = sub.add_parser("restore", help="restore build metadata from a snapshot")
    p_restore.add_argument("--build-dir", required=True)
    p_restore.add_argument("--snapshot", default="", help="snapshot name (default: latest)")
    p_restore.set_defaults(func=cmd_restore)

    p_list = sub.add_parser("list", help="list available snapshots")
    p_list.add_argument("--build-dir", required=True)
    p_list.set_defaults(func=cmd_list)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

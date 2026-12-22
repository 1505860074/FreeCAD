#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FreeCAD Lite build health checks.

Shared tool placed directly in tools/lite.  Linux checks are implemented;
Windows checks are tracked as TODO in tools/lite/windows/README.md and will
be added on the Windows machine.

Usage:
  python3 tools/lite/doctor.py --platform linux
  python3 tools/lite/doctor.py --platform linux --repair
  python3 tools/lite/doctor.py --platform linux --preinstall
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

LITE_DIR = Path(__file__).resolve().parent
REPO_ROOT = LITE_DIR.parent.parent
DEFAULT_BUILD_DIR = REPO_ROOT / "build" / "lite"
DEFAULT_INSTALL_PREFIX = "/opt/freecad-lite"

CMAKE_CACHE_FIX_ELF = re.compile(r"^(CMAKE_EXECUTABLE_FORMAT:INTERNAL=)(\S*)$", re.M)


@dataclass
class Result:
    level: str  # PASS / WARN / FAIL
    message: str


class Report:
    def __init__(self) -> None:
        self.results: list[Result] = []

    def add(self, level: str, message: str) -> None:
        self.results.append(Result(level, message))
        print(f"[{level}] {message}")

    def ok(self, message: str) -> None:
        self.add("PASS", message)

    def warn(self, message: str) -> None:
        self.add("WARN", message)

    def fail(self, message: str) -> None:
        self.add("FAIL", message)

    @property
    def failed(self) -> bool:
        return any(r.level == "FAIL" for r in self.results)


def pick_build_env() -> Path:
    override = os.environ.get("FREECAD_BUILD_ENV")
    if override:
        return Path(override).expanduser()
    old = Path("/opt/freecad")
    if old.is_dir():
        return old
    pixi = REPO_ROOT / ".pixi" / "envs" / "default"
    if pixi.is_dir():
        return pixi
    return old


def pick_ninja() -> str:
    return os.environ.get("NINJA", "/usr/bin/ninja")


def pick_prefix() -> str:
    return os.environ.get("FREECAD_LITE_PREFIX", DEFAULT_INSTALL_PREFIX)


def micromamba_path() -> str | None:
    candidate = os.environ.get("MICROMAMBA", "/home/pc/.local/bin/micromamba")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    return shutil.which("micromamba")


def read_env_flags(env_path: Path) -> dict[str, str] | None:
    mamba = micromamba_path()
    if not mamba:
        return None
    env = os.environ.copy()
    env.setdefault("MAMBA_ROOT_PREFIX", "/home/pc/.local/share/mamba")
    cmd = [
        mamba,
        "run",
        "-p",
        str(env_path),
        "bash",
        "-c",
        'printf "%s\\n%s\\n" "$CFLAGS" "$CXXFLAGS"',
    ]
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    lines = proc.stdout.splitlines()
    if len(lines) < 2:
        return None
    return {"CFLAGS": lines[-2].strip(), "CXXFLAGS": lines[-1].strip()}


def parse_cmake_cache(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith(("#", "//")):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        name = key.split(":", 1)[0]
        values[name] = value
    return values


def normalize_flags(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def ninja_log_version_for(binary: str) -> int | None:
    if not (os.path.isfile(binary) and os.access(binary, os.X_OK)):
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="lite_ninja_probe_") as tmp:
            root = Path(tmp)
            (root / "build.ninja").write_text(
                "rule probe\n  command = /bin/true\nbuild out: probe\n", encoding="utf-8"
            )
            proc = subprocess.run(
                [binary], cwd=tmp, capture_output=True, text=True, check=False
            )
            if proc.returncode != 0:
                return None
            log = root / ".ninja_log"
            if not log.is_file():
                return None
            first = log.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            match = re.match(r"# ninja log v(\d+)$", first)
            return int(match.group(1)) if match else None
    except OSError:
        return None


def ninja_binary_version(binary: str) -> str | None:
    try:
        proc = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def repair_cmake_cache(build_dir: Path) -> bool:
    cache = build_dir / "CMakeCache.txt"
    if not cache.is_file():
        return False
    text = cache.read_text(encoding="utf-8", errors="replace")
    match = CMAKE_CACHE_FIX_ELF.search(text)
    if not match or match.group(2) == "ELF":
        return False
    new_text = CMAKE_CACHE_FIX_ELF.sub(r"\g<1>ELF", text, count=1)
    cache.write_text(new_text, encoding="utf-8")
    print(f"[REPAIR] CMakeCache.txt: CMAKE_EXECUTABLE_FORMAT {match.group(2) or '<empty>'} -> ELF")
    return True


def check_linux(args: argparse.Namespace) -> int:
    build_dir = Path(args.build_dir).resolve()
    env_path = pick_build_env()
    prefix = pick_prefix()
    ninja_bin = pick_ninja()
    report = Report()

    print(f"FreeCAD Lite doctor (linux)")
    print(f"repo:    {REPO_ROOT}")
    print(f"build:   {build_dir}")
    print(f"env:     {env_path}")
    print(f"prefix:  {prefix}")
    print(f"ninja:   {ninja_bin}")

    if args.preinstall:
        return check_preinstall(build_dir, report)

    if args.repair_only:
        repaired = repair_cmake_cache(build_dir)
        if not repaired:
            print("no repair needed")
        return 0

    if args.repair:
        repair_cmake_cache(build_dir)

    # Build environment and compiler.
    if env_path.is_dir():
        report.ok(f"build environment exists: {env_path}")
    else:
        report.fail(f"build environment missing: {env_path} (run pixi install or set FREECAD_BUILD_ENV)")
    for name in ("clang", "clang++"):
        tool = env_path / "bin" / name
        if tool.is_file() and os.access(tool, os.X_OK):
            report.ok(f"compiler found: {tool}")
        else:
            report.fail(f"compiler missing or not executable: {tool}")

    if os.path.isfile(ninja_bin) and os.access(ninja_bin, os.X_OK):
        version = ninja_binary_version(ninja_bin) or "unknown"
        expected_log = ninja_log_version_for(ninja_bin)
        report.ok(f"ninja binary: {ninja_bin} (version {version}, log v{expected_log})")
    else:
        expected_log = None
        report.fail(f"required ninja not executable: {ninja_bin} (do not use pixi's newer ninja)")

    env_flags = read_env_flags(env_path) if env_path.is_dir() else None
    if env_flags is None:
        report.warn("cannot read CFLAGS/CXXFLAGS from pixi environment (micromamba/bashenv)")
    elif not env_flags["CFLAGS"].strip() or not env_flags["CXXFLAGS"].strip():
        report.warn("CFLAGS/CXXFLAGS in build environment are empty")
    else:
        report.ok("read CFLAGS/CXXFLAGS from build environment")

    cache_path = build_dir / "CMakeCache.txt"
    if not cache_path.is_file():
        report.warn(f"CMakeCache.txt not present yet: {cache_path}")
    else:
        cache = parse_cmake_cache(cache_path)
        build_type = cache.get("CMAKE_BUILD_TYPE", "")
        if build_type == "Release":
            report.ok("CMAKE_BUILD_TYPE=Release")
        else:
            report.fail(f"CMAKE_BUILD_TYPE should be Release, got {build_type!r}")

        cache_prefix = cache.get("CMAKE_INSTALL_PREFIX", "")
        if cache_prefix == prefix:
            report.ok(f"CMAKE_INSTALL_PREFIX={prefix}")
        else:
            report.fail(f"CMAKE_INSTALL_PREFIX should be {prefix}, got {cache_prefix!r}")

        cache_home = cache.get("CMAKE_HOME_DIRECTORY", "")
        if Path(cache_home).resolve() == REPO_ROOT:
            report.ok(f"CMAKE_HOME_DIRECTORY={REPO_ROOT}")
        else:
            report.fail(
                f"CMAKE_HOME_DIRECTORY should be {REPO_ROOT}, got {cache_home!r}; "
                "the checkout was moved, rebuild this CMake cache before building"
            )

        install_to_site = cache.get("INSTALL_TO_SITEPACKAGES", "")
        if install_to_site == "OFF":
            report.ok("INSTALL_TO_SITEPACKAGES=OFF")
        else:
            report.fail(
                f"INSTALL_TO_SITEPACKAGES should be OFF, got {install_to_site!r}; "
                "reconfigure via tools/lite/linux/build_lite.sh so the freecad "
                "Python package installs into the runtime prefix"
            )

        make_program = cache.get("CMAKE_MAKE_PROGRAM", "")
        if make_program == ninja_bin:
            report.ok(f"CMAKE_MAKE_PROGRAM={ninja_bin}")
        else:
            report.fail(f"CMAKE_MAKE_PROGRAM should be {ninja_bin}, got {make_program!r}")

        exe_format = cache.get("CMAKE_EXECUTABLE_FORMAT", "")
        if exe_format == "ELF":
            report.ok("CMAKE_EXECUTABLE_FORMAT=ELF")
        else:
            report.fail(
                f"CMAKE_EXECUTABLE_FORMAT should be ELF, got {exe_format!r} "
                "(run doctor.py --platform linux --repair)"
            )

        for key in ("CMAKE_CXX_COMPILER", "CMAKE_C_COMPILER"):
            compiler = cache.get(key, "")
            candidate = Path(compiler)
            if not candidate.is_absolute():
                candidate = env_path / "bin" / compiler
            if compiler and candidate.is_file():
                report.ok(f"{key} exists: {candidate}")
            else:
                report.fail(f"{key} not found: {compiler!r}")

        for key, env_key in (("CMAKE_C_FLAGS", "CFLAGS"), ("CMAKE_CXX_FLAGS", "CXXFLAGS")):
            cached = normalize_flags(cache.get(key, ""))
            expected = normalize_flags(env_flags[env_key] if env_flags else "")
            if env_flags is None:
                report.warn(f"{key} not compared: environment flags unavailable")
            elif cached == expected:
                report.ok(f"{key} matches build environment")
            else:
                report.fail(
                    f"{key} differs from build environment; reconfigure with "
                    "tools/lite/linux/build_lite.sh to restore explicit flags"
                )

        for key in ("CMAKE_C_FLAGS_RELEASE", "CMAKE_CXX_FLAGS_RELEASE"):
            value = cache.get(key, "")
            tokens = set(value.split())
            if "-O3" in tokens and "-DNDEBUG" in tokens:
                report.ok(f"{key}={value}")
            else:
                report.fail(f"{key} should contain -O3 -DNDEBUG, got {value!r}")

    log_path = build_dir / ".ninja_log"
    if log_path.is_file():
        first = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
        match = re.match(r"# ninja log v(\d+)$", first)
        if not match:
            report.warn(f"unrecognized .ninja_log header: {first!r}")
        else:
            log_version = int(match.group(1))
            if expected_log is not None and log_version != expected_log:
                report.fail(
                    f".ninja_log is v{log_version}, but {ninja_bin} expects v{expected_log}; "
                    "a different ninja version touched this build dir. Restore a snapshot with "
                    "tools/lite/build_cache.py restore --build-dir build/lite"
                )
            else:
                report.ok(f".ninja_log version v{log_version} matches {ninja_bin}")
    elif (build_dir / ".ninja_deps").is_file():
        report.warn(
            ".ninja_log is missing while .ninja_deps exists; next build will rebuild many targets"
        )
    else:
        report.ok("no .ninja_log yet (fresh build dir)")

    passed = sum(1 for r in report.results if r.level == "PASS")
    warned = sum(1 for r in report.results if r.level == "WARN")
    failed = sum(1 for r in report.results if r.level == "FAIL")
    print(f"Summary: {passed} passed, {warned} warnings, {failed} failed")
    return 1 if report.failed else 0


def collect_active_install_scripts(build_dir: Path) -> list[Path]:
    top = build_dir / "cmake_install.cmake"
    if not top.is_file():
        return []
    scripts: list[Path] = []
    seen: set[Path] = set()

    def walk(path: Path) -> None:
        resolved = path.resolve()
        if resolved in seen or not resolved.is_file():
            return
        seen.add(resolved)
        scripts.append(resolved)
        text = resolved.read_text(encoding="utf-8", errors="replace")
        for inc in re.findall(r'^\s*include\("([^"]+cmake_install\.cmake)"\)', text, re.M):
            inc_path = Path(inc)
            if not inc_path.is_absolute():
                inc_path = resolved.parent / inc_path
            walk(inc_path)

    walk(top)
    return scripts


def check_preinstall(build_dir: Path, report: Report) -> int:
    scripts = collect_active_install_scripts(build_dir)
    if not scripts:
        report.fail(f"no cmake_install.cmake found under build dir: {build_dir}")
        return 1

    build_prefix = str(build_dir.resolve()) + "/"
    missing: list[str] = []
    seen_missing: set[str] = set()
    for script in scripts:
        text = script.read_text(encoding="utf-8", errors="replace")
        for token in re.findall(r'"([^"]+)"', text):
            if not token.startswith(build_prefix):
                continue
            if "$" in token or ":" in token:
                continue
            if token.endswith("install_local_manifest.txt") or "install-cxx-module-bmi" in token:
                continue
            if not Path(token).exists() and token not in seen_missing:
                seen_missing.add(token)
                missing.append(token)

    if missing:
        report.fail(
            f"install prerequisites missing ({len(missing)} files); run a full build first:"
        )
        for path in missing[:30]:
            print(f"  missing: {path}")
        if len(missing) > 30:
            print(f"  ... and {len(missing) - 30} more")
        return 1

    report.ok(f"install prerequisites complete ({len(scripts)} install scripts scanned)")
    return 0


def check_windows(_args: argparse.Namespace) -> int:
    print(
        "Windows 体检尚未实现（见 tools/lite/windows/README.md 的“未做说明”，完成后删除）"
    )
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FreeCAD Lite build health checks")
    parser.add_argument("--platform", choices=("auto", "linux", "windows"), default="auto")
    parser.add_argument("--build-dir", default=str(DEFAULT_BUILD_DIR))
    parser.add_argument("--repair", action="store_true", help="apply safe repairs, then check")
    parser.add_argument("--repair-only", action="store_true", help="apply safe repairs and exit")
    parser.add_argument(
        "--preinstall", action="store_true", help="only check install prerequisites in build dir"
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    platform = args.platform
    if platform == "auto":
        if sys.platform.startswith("linux"):
            platform = "linux"
        elif sys.platform == "win32":
            platform = "windows"
        else:
            print(f"unsupported platform: {sys.platform}", file=sys.stderr)
            return 2
    if platform == "windows":
        return check_windows(args)
    return check_linux(args)


if __name__ == "__main__":
    sys.exit(main())

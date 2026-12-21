# FreeCAD Lite 工具总览

本目录保存 FreeCAD Lite 的共享工具和平台入口。Ubuntu 与 Windows 的工具链、安装布局不同，因此**构建入口按平台分开**，平台无关的工具直接放在本目录共享。

## 平台入口

| 系统 | 唯一构建入口 | 详细说明 |
| --- | --- | --- |
| Ubuntu | `tools/lite/linux/build_lite.sh` | `tools/lite/linux/README.md` |
| Windows | `tools/lite/windows/build_lite.ps1` | `tools/lite/windows/README.md` |

> 旧的 `tools/lite/build_lite.sh` 入口已删除，不要依赖旧路径；Linux 构建请使用 `tools/lite/linux/build_lite.sh`。
>
> 根 `README.md` 里的 `pixi run configure/build/install` 是通用上游构建任务，**不是** FreeCAD Lite 的 `/opt/freecad-lite` 构建部署流程。

## 目录结构

- `doctor.py`：共享体检工具。Linux 侧已实现编译环境、CMake 配置、Ninja 日志版本、安装前产物完整性检查；Windows 侧尚未接入（见 `windows/README.md` 未做说明）。
- `build_cache.py`：共享构建元数据快照工具，备份/恢复 `CMakeCache.txt`、`build.ninja`、`.ninja_log` 和 CMake 编译器检测文件；配置失败时可恢复最近快照。
- `test_runner.py`：共享测试入口，通过 `FreeCADCmd` 运行 unittest，绕过 Lite 缺少 `TestApp` 的 `tools/lite/... -t` 入口。
- `Mod/LiteTools/`、`Macro/`、`templates/`：Linux 与 Windows 共用的 LiteTools 模块、宏和模板资源。
- `make_templates.py`：重新生成 Lite 模板（使用 `FreeCADCmd tools/lite/make_templates.py`）。
- `linux/`：Ubuntu/Linux 专属入口、安装后处理、profile、冒烟测试和测试脚本。
- `windows/`：Windows 专属入口（VS 2022 + LibPack/MSBuild）、运行时组装与 profile。

## 共享约定

- 构建目录固定为仓库根下的 `build/lite`，保留用于增量构建。
- 构建前先体检；构建后安装前检查生成文件是否齐全。
- 不使用非项目指定的 Ninja/构建工具混跑同一个构建目录。
- 测试统一通过 `tools/lite/test_runner.py` 执行；平台专属的构建和部署细节见各自 README。
- 公共工具由平台脚本调用，平台脚本仍保留各自原生参数习惯，不强行统一 shell 语法。

## 常用共享命令

```bash
# 体检（默认自动识别系统；Linux 已完整实现）
python3 tools/lite/doctor.py --platform linux

# 查看 / 恢复构建元数据快照
python3 tools/lite/build_cache.py list --build-dir build/lite
python3 tools/lite/build_cache.py restore --build-dir build/lite --snapshot <名称>

# 通过 FreeCADCmd 运行单元测试（测试名使用 unittest 的点分路径）
python3 tools/lite/test_runner.py --freecad-cmd /opt/freecad-lite/bin/FreeCADCmd \
    SketcherTests.TestSketchAutoDeactivate
```

Windows 侧的公共防护工具接入尚未完成；查看 `windows/README.md` 中的“未做说明”。该说明将在 Windows 本机实现并验证后删除。

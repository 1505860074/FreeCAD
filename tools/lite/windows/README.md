# Windows：LibPack + VS 2022 编译与 Lite 运行时裁剪

本目录脚本用于在没有 pixi/conda 环境的 Windows 本机编译 FreeCAD Lite 源码并组装精简后的运行时目录。

## 脚本

- `build_lite.ps1`：调用 CMake（`--preset release`，VS 2022 生成器）和 MSBuild 编译，构建目录固定为 `<仓库根>/build/lite`（保留增量编译）。
- `make_lite_install.py`：从 `build/lite` 组装裁剪后的 Lite 运行时（参照 Linux 的 `tools/lite/post_install.py`）：
  - 保留 FreeCAD 自身二进制和 DLL 导入闭包
  - 去掉 `FREECAD_COPY_LIBPACK_BIN_TO_BUILD=ON` 拷进来的 LibPack 工具链（LLVM/Clang、lldb、qmake/moc/uic、gmsh、swig、VTK、MED/Netgen 等）
  - site-packages 只保留 Lite 模块用到的包（numpy、Pillow、PyYAML、shiboken6，PySide6 只留 15 个 Qt 模块）

## 前置条件

- VS 2022 Build Tools（`VCTools` 工作负载：MSVC v143、Windows SDK、MSBuild）
- CMake >= 3.22（PATH 中或通过 `-CMake` 指定）
- 已初始化的子模块（`git submodule update --init --recursive`）
- 解压好的官方 LibPack 3.5.7（目录内需有 `FREECAD_LIBPACK_VERSION`），下载地址见根 `README.md` 的「Windows 手动编译（LibPack + VS 2022）」

## 用法

```powershell
# 配置 + 编译（首次；CMakeLists / 编译参数变化时加 -Reconfigure）
powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack

# 日常增量编译
powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack

# 裁剪并安装运行时（默认输出到 dist\windows\FreeCAD-Lite，可用 --dst 指定）
python tools\lite\windows\make_lite_install.py --src build/lite --dst D:\FreeCAD\FreeCAD-Lite --shortcut
```

`--shortcut` 会在开始菜单「程序」目录创建 `FreeCAD Lite.lnk`，指向 `<dst>\bin\FreeCAD.exe`。

## 说明

- 本机（Windows 11 + VS 2022 14.44 + LibPack 3.5.7）实测：裁剪后运行时约 456 MB（未裁剪时 `build/lite/bin` 约 2.38 GB）。
- `tools/lite/post_install.py`、`apply_profile.py`、`LiteTools` 模块与宏/模板仍为 Linux 路径硬编码，本目录脚本不包含它们。

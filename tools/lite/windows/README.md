# Windows：LibPack + VS 2022 编译与 Lite 运行时裁剪

本目录脚本用于在没有 pixi/conda 环境的 Windows 本机编译 FreeCAD Lite 源码并组装精简后的运行时目录。

## 脚本

- `build_lite.ps1`：调用 CMake（`--preset release`，VS 2022 生成器）和 MSBuild 编译，构建目录固定为 `<仓库根>/build/lite`（保留增量编译）。
- `make_lite_install.py`：从 `build/lite` 组装裁剪后的 Lite 运行时（参照 Linux 的 `tools/lite/linux/post_install.py`）：
  - 保留 FreeCAD 自身二进制和 DLL 导入闭包
  - 去掉 `FREECAD_COPY_LIBPACK_BIN_TO_BUILD=ON` 拷进来的 LibPack 工具链（LLVM/Clang、lldb、qmake/moc/uic、gmsh、swig、VTK、MED/Netgen 等）
  - site-packages 只保留 Lite 模块用到的包（numpy、Pillow、PyYAML、shiboken6，PySide6 只留 15 个 Qt 模块）
  - `--profile`：安装后把 `tools/lite/Mod/LiteTools` 复制到 `<dst>/Mod/LiteTools` 并应用 Lite 用户配置
- `apply_profile.py`：Windows 版 Lite profile（对应 Linux 的 `tools/lite/linux/apply_profile.py`），写入 `%APPDATA%\FreeCAD\v27-1\user.cfg`（写前备份）：默认工作台 PartDesign、`Document` 保存优化（`CompressionLevel=3`、`SaveBinaryBrep=True`、`SaveThumbnail=False`）、`Mod/Part` 显示精度 `MeshDeviation=0.5` / `MeshAngularDeflection=30`、`View` 关闭 `EnablePreselection`、`TreeView` 关闭同步选择/同步视图/树预选/自动展开并开启 `AutoRevealSelectedSubElement`、`Mod/Sketcher` 关闭 `AutoRecompute`、`LiteTools` 大文档阈值/冻结/折叠开关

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

# 自定义进度输出间隔（秒；0 关闭）
powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack -ProgressInterval 5

# 裁剪并安装运行时（默认输出到 dist\windows\FreeCAD-Lite，可用 --dst 指定）
# --profile 同时安装 LiteTools 模块并应用 Lite 用户配置
python tools\lite\windows\make_lite_install.py --src build/lite --dst D:\FreeCAD\FreeCAD-Lite --profile --shortcut

# 只重新应用 Lite profile（自动备份 user.cfg；可用 --cfg 指定配置文件）
python tools\lite\windows\apply_profile.py
```

`--shortcut` 会在开始菜单「程序」目录创建 `FreeCAD Lite.lnk`，指向 `<dst>\bin\FreeCAD.exe`。`--profile-cfg` 可指定要修改的 `user.cfg` 路径（默认 `%APPDATA%\FreeCAD\v27-1\user.cfg`）。

`build_lite.ps1` 的 MSBuild 调用**不传** `/p:TrackFileAccess=false`（该参数会关闭 `.tlog` 编译跟踪，每次调用都全量重编）。首次构建或缺少 `.tlog` 的一次构建会全量编译并生成跟踪日志，之后只重编改动的源文件与受影响的链接目标。

`build_lite.ps1` 在 MSBuild 编译期间默认每 10 秒输出一次进度（已完成/总编译目标数、已耗时、最近完成的目标），可用 `-ProgressInterval <秒>` 调整，设为 `0` 关闭；编译结束时输出最终完成数与总耗时。编译目标按 `ALL_BUILD.vcxproj` 依赖图中包含 C/C++ 编译项（`ClCompile`）的工程统计。

## 精简编译（可选，默认未启用）

为节省编译时间，可在 CMake 配置命令末尾追加以下 `-D` 开关（都需要重新配置后生效；详见根 `README.md` 的「节省编译时间的精简开关」一节）：

| 开关 | 作用 |
| --- | --- |
| `-DENABLE_DEVELOPER_TESTS=OFF` | 跳过 `tests/` 下 13 个测试程序（约 218 个 `.obj`） |
| `-DBUILD_TECHDRAW=OFF` | 跳过 TechDraw 后端（约 98 个 `.obj`；GUI 本就不编译） |
| `-DBUILD_MATERIAL=OFF` | 跳过 `Materials`/`MatGui`（约 62 个 `.obj`） |
| `-DBUILD_MEASURE=OFF` | 配合关闭 TechDraw 使用（约 20 个 `.obj`；`MeasureSelection` 宏只依赖 `Part`） |
| `-DFREECAD_VERSION_INCLUDE_GIT=OFF` | 避免每次 git 提交后因版本号变化触发增量重编 |

前四项合计约少编 400 个 `.obj`（约 13%），全量编译时间估计省 10–15%。`Mesh`、`Import`、`Spreadsheet`、`Assembly`、`Part`、`PartDesign`、`Sketcher`、`Show` 必须保留。`build_lite.ps1` 默认不传这些开关；以上尚未实际重新配置和编译验证。

## 大文档打开优化

- **profile（`apply_profile.py`）**：`Mod/Part` 的 `MeshDeviation=0.5`、`MeshAngularDeflection=30` 放宽显示三角化精度（只影响屏幕显示，不影响导出）；`View.EnablePreselection=False` 关闭悬停预选。实测大文件（6049 对象 / 106,703 面）GUI `openDocument` 从 36–38 s 降到约 9.5 s（仅关预选）或约 19.6 s（仅放宽网格）。
- **LiteTools（`--profile` 自动安装到 `<dst>/Mod/LiteTools`）**：GUI 启动后 500 ms 轮询，文档稳定 ≥1000 对象时冻结自动重算（`doc.RecomputesFrozen = True`）并折叠模型树，改善打开后的交互卡顿。阈值与开关在 `User parameter:BaseApp/Preferences/LiteTools`。
- **延迟预选（源码 `src/Gui/Selection/SoFCUnifiedSelection.cpp`）**：文档处于 `Restoring` / `Importing` 状态时跳过鼠标移动触发的预选拾取与高亮，恢复完成后下一次鼠标移动自动恢复悬停预选。这样即使开启 `EnablePreselection`，加载大文档时也不会被恢复期间反复的鼠标事件拖慢。
- **三维选择自动定位模型树并设置活动实体（源码 `src/Gui/Tree.cpp`，开关 `TreeView/AutoRevealSelectedSubElement`，默认开启）**：在三维视图选中子元素（面/边/顶点）或整对象（包括默认点击实体后选中的完整 `PartDesign::Body`/`Part::Feature`）时，模型树展开到所属对象所在行并滚动定位，同时把其所属的 PartDesign Body / App::Part / Assembly 容器设为活动实体（不自动切换工作台）；取消选择时恢复选择前的展开状态，选择期间手动展开/折叠的分支保持手动结果，且不会取消已设置的活动实体。仅在 100 ms 选择定时器里处理单对象的子元素或整对象选择（选择数 ≤ 50，整对象选择仅响应来自三维视口的点击），不参与文档加载与鼠标预选，隐藏对象、`NoAutoExpand` 分支、加载/导入期间自动跳过。

## 大文档保存优化

- **profile**：`Document/CompressionLevel=3`、`SaveBinaryBrep=True`、`SaveThumbnail=False`，减少单线程压缩耗时并跳过大场景的缩略图离屏渲染。
- **未修改形状复用旧条目（源码 `PropertyTopoShape.cpp` + `Base/Writer.cpp` + bundled zipios）**：打开并保存到同一路径时，未修改的 `PropertyPartShape` 形状直接从旧 FCStd 复制原始压缩条目，不再重新执行 OCC BRep 序列化或重新压缩；修改形状/格式变化时自动走完整保存。
- **默认外观裁剪（源码 `PropertyStandard.cpp`）**：单个默认材质的 `ShapeAppearance` 不再写独立的 JSON/二进制小文件，降低 zip 条目数；自定义外观不受影响。
- **保存体验（源码 `Document.cpp` + `Gui/Document.cpp` + `Gui/AutoSaver.cpp`）**：保存显示阶段/文件数进度对话框并屏蔽输入与重入；自动保存遇到手动保存延后重试；写失败清理未完成临时文件，重命名失败保留完整临时文件。

## 未做说明（完成后删除）

以下公共防护尚未在 Windows 侧接入，等我在 Windows 本机实现并验证后删除本节：

- 尚未接入 `tools/lite/doctor.py` 的 Windows 体检：CMake/MSBuild/VS 2022/LibPack/CMakeCache/`.tlog` 关键项校验。
- 尚未接入 `tools/lite/build_cache.py` 的构建元数据快照与 configure 失败恢复。
- 尚未接入 `tools/lite/test_runner.py` 的 Windows 测试入口。
- `make_lite_install.py` 之前尚未增加构建产物完整性预检。

平台总览与 Linux 入口见 `tools/lite/README.md` 和 `tools/lite/linux/README.md`。

## 说明

- 本机（Windows 11 + VS 2022 14.44 + LibPack 3.5.7）实测：裁剪后运行时约 456 MB（未裁剪时 `build/lite/bin` 约 2.38 GB）。
- Linux 版的 `post_install.py`、宏、快捷键/工具栏、模板安装未移植到本目录（仍为 Linux 路径硬编码）；`LiteTools` 模块与用户配置已可通过 `apply_profile.py` / `make_lite_install.py --profile` 在 Windows 上启用。

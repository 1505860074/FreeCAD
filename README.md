# FreeCAD 本地使用说明

<!-- pm:begin -->
> **项目状态**：进度、功能台账与目录说明统一维护在 `.pm/`（由 pm 管理）。速查 `pm show` · 结构 `pm tree`
<!-- pm:end -->


本项目是本地维护的 FreeCAD 27.1.0dev 源码树，文档只保留使用方式：构建、运行和打包。
项目状态、任务、功能台账和目录说明统一由 `.pm/`（pm 工具）管理。

## 环境与初始化

- Ubuntu：Git、pixi、CMake、Ninja、Qt6、OpenCASCADE、Python（需要系统依赖时运行 `package/ubuntu/install-apt-packages.sh`）。
- Windows：Git for Windows（Git Bash）、pixi、Python；制作安装包时需要 NSIS。

首次使用同步子模块并配置环境：

```bash
pixi run initialize
```

查看项目状态和目录：

```bash
pm show
pm tree
pm task list
```

## FreeCAD Lite 构建入口（按系统分开）

精简版 FreeCAD Lite 在 Ubuntu 与 Windows 上使用不同工具链和运行时布局，构建入口分开维护，不保留跨平台混合脚本或旧入口：

| 系统 | 唯一入口 | 详细说明 |
| --- | --- | --- |
| Ubuntu | `tools/lite/linux/build_lite.sh` | `tools/lite/linux/README.md` |
| Windows | `powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack <路径>` | `tools/lite/windows/README.md` |

- 旧的 `tools/lite/build_lite.sh` 已删除，不要依赖旧路径。
- 共享体检、构建元数据快照和测试工具直接放在 `tools/lite/`，总览见 `tools/lite/README.md`。
- 下方 `pixi run configure/build/install` 是通用上游构建任务，**不是** FreeCAD Lite 的构建部署流程。

## Ubuntu 编译与运行（pixi 通用构建）

在仓库根目录执行：

```bash
pixi run configure
pixi run build
pixi run install
pixi run freecad
```

运行测试：

```bash
pixi run test
```

需要构建并部署 Lite 精简版（`/opt/freecad-lite`）时，请使用上表的 `tools/lite/linux/build_lite.sh`。

## 零件 / 装配模型

本地 FreeCAD 始终使用同一套零件/装配模型规则，不再提供严格/普通模式切换（原 `StrictAssembly` 参数已移除）：

- **零件**（普通 `App::Part`）：只能直接包含实体对象（`Part::Feature`、导入 STEP 实体、`PartDesign::Body`），允许一个零件多个实体；禁止嵌套零件、装配体、Link、普通 Group 或 datum。独立零件（全副本建模的常态）和装配体内的零件副本 `Placement` 可编辑；只有仍被旧 `App::Link` 引用的根层零件定义保持 Identity 固定原点兼容语义。
- **实体局部位置**：实体相对所属零件原点的 Placement 可编辑；整个零件的移动通过零件副本（或旧模型里的零件实例 `App::Link`）的 `Placement` 完成，不单独移动零件里的实体。
- **装配体**（`Assembly::AssemblyObject`）：允许嵌套子装配体，允许直接包含独立的普通 `App::Part` 副本（无 Link 的全副本装配），也兼容旧的 `App::Link` 零件实例；保存局部 `Placement` 和 `Joints`，不保存裸露几何；根装配体和嵌套子装配体都有可编辑的 Placement，根装配体 Placement 表示整机世界位姿，零件副本、嵌套子装配体和旧实例保存相对父级的局部 Placement。
- **装配体多选移动**：在装配体中选中多个组件（零件副本、旧 `App::Link` 实例或子装配体）后，拖动任意已选组件或变换拖拽器会一起平移/旋转所有选中组件并保持相对位置；点击零件内部几何也会解析到所属装配组件整体，不会单独移动零件里的实体。
- **实时变换面板**：选中一个或多个完整的零件、实体或装配体（不含面/边/顶点）时自动打开简化变换面板，支持多选整体变换；每次手势以当前几何中心作为临时枢轴，拖拽期间实时预览变换并在输入框显示当前增量，松开后一次性写入位置并重算，输入框在每次移动后归零，每次手势各自形成一个撤销步骤；取消选择或按 Esc 会关闭面板并保留结果，没有确定/取消按钮；草图/特征编辑或其他任务面板打开时自动暂停。根装配体同样支持整体移动。
- **模型约束**：普通零件只能包含实体；装配体不能直接包含裸几何；旧 `App::Link` 只能指向普通 `App::Part` 且不能是 LinkArray/LinkGroup；`AssemblyLink` 只能指向装配体。交互式加入非法对象会被过滤并抛出 `RuntimeError`；旧模型打开时会标记 Error 并提示运行转换工具，不会静默删除非法子对象。
- **复制 / 剪切 / 粘贴**：复制实体（`PartDesign::Body` 或非 datum 的 `Part::Feature`）粘贴到活动 Part 的末端；复制独立零件或旧 `App::Link` 零件实例时，粘贴为独立的 `App::Part` 副本（包含内部实体）追加到活动 Assembly 的末端，不再创建 `App::Link`；粘贴会根据目标容器重算局部 `Placement`，保持复制前后的世界位姿一致。没有活动容器时回退到文档根层级并提示；普通对象的旧粘贴行为仍保留。剪切先写入剪贴板，再触发标准删除。
- **旧模型转换**：`Assembly.LegacyAssemblyConverter` 模块（保留 `Assembly.StrictAssembly` 兼容导入别名）提供 `convert_document` / `convert_assembly_file`（支持多 solid 拆实体、零件原点归一化、世界位姿转局部 Placement、刚体容器提升子装配体、关节重建与几何/求解校验）。`3d_printer_design` 项目的 `scripts/assemblies/convert_to_strict.py` 是调用示例。

## Ubuntu 打包

固定输出目录：`dist/linux/`。执行：

```bash
bash package/package_ubuntu.sh
```

脚本会调用 `package/bundle/build.sh` 编译安装，再调用 `package/bundle/linux/create_bundle.sh` 生成 AppImage，并把最终产物放入 `dist/linux/`：

- `FreeCAD_<BUILD_TAG>-Linux-<架构>.AppImage`
- 对应的 `.zsync` 文件（如果生成）

可用环境变量：

- `BUILD_TAG`：产物版本标签，默认 `local-<日期>-<时间>`。
- `FREECAD_DIST_DIR`：覆盖输出目录，默认 `<仓库根>/dist/linux`。
- `UPLOAD_RELEASE=true`：需要已登录 `gh`，将产物上传到 GitHub Release，默认不上传。

说明：上游 Ubuntu 目录只提供依赖安装脚本 `package/ubuntu/install-apt-packages.sh`，没有 `.deb` 打包脚本；本地打包使用 AppImage。

## Windows 打包

在 Windows 本机的仓库根目录用 PowerShell 执行：

```powershell
# 生成便携版 7z
.\package\package_windows.ps1

# 同时生成 NSIS 安装包
.\package\package_windows.ps1 -MakeInstaller

# 指定版本标签
.\package\package_windows.ps1 -BuildTag local-20261218 -MakeInstaller
```

固定输出目录：`dist\windows\`，产物为：

- `FreeCAD_<BUILD_TAG>-Windows-<架构>.7z`
- `FreeCAD_<BUILD_TAG>-Windows-<架构>-installer.exe`（使用 `-MakeInstaller` 时）

可选参数/环境变量：

- `-DistDir <路径>` 或 `FREECAD_DIST_DIR`：覆盖输出目录，默认 `<仓库根>\dist\windows`。
- `-UploadRelease`：需要 `gh` 登录，默认不上传。
- 需要签名的环境和上游一致：`WINDOWS_SIGN_RELEASE=1` 及 Azure 签名相关变量。

Windows 安装包的手动编译说明见 `package/WindowsInstaller/README.md`。

## Windows 手动编译（LibPack + VS 2022）

除上面的 pixi 一键打包外，也可以在本机用 Visual Studio 2022 Build Tools（MSVC）搭配官方 LibPack 直接编译；适合网络受限或需要自定义 CMake 参数的场景。

**LibPack 是什么**

LibPack 是 FreeCAD 官方为 Windows 预编译好的第三方依赖包（Qt6、OpenCASCADE、Python、Boost、Coin3D、SWIG、Xerces-C、yaml-cpp、zlib 等），不含 FreeCAD 自身源码。CMake 在 LibPack 目录中查找头文件、导入库和运行时 DLL，不需要自行编译这些依赖。LibPack 版本需与源码匹配，当前源码对应的版本为 `3.5.7`（`LibPack-26.3.0-v3.5.7-x64-Release.7z`）：

- 下载地址：https://github.com/FreeCAD/FreeCAD-LibPack/releases/download/3.5.7/LibPack-26.3.0-v3.5.7-x64-Release.7z
- 解压后把 `LibPack-26.3.0-v3.5.7-x64-Release` 目录里的内容直接作为 LibPack 根目录（根目录下应有 `FREECAD_LIBPACK_VERSION` 文件，例如 `D:\FreeCAD\libpack`）

**所需工具**

- Visual Studio 2022 Build Tools，工作负载 `Microsoft.VisualStudio.Workload.VCTools`（MSVC v143、Windows SDK、MSBuild）
- CMake 4.x（`cmake --preset` 需要 CMake >= 3.22）
- Git，且已初始化子模块：`git submodule update --init --recursive`

**1. 配置（首次，或 CMakeLists / 编译参数变化后）**

在仓库根目录的 PowerShell 执行（LibPack 路径按实际位置替换；`cmake` 不在 PATH 时用完整路径）：

```powershell
cmake -B build/lite --preset release `
  -DCMAKE_VS_NO_COMPILE_BATCHING=ON `
  -DCMAKE_BUILD_TYPE=Release `
  -DFREECAD_USE_PCH=OFF `
  -DFREECAD_RELEASE_PDB=OFF `
  -DFREECAD_LIBPACK_DIR="D:/FreeCAD/libpack" `
  -DFREECAD_COPY_DEPEND_DIRS_TO_BUILD=ON `
  -DFREECAD_COPY_LIBPACK_BIN_TO_BUILD=ON `
  -DFREECAD_COPY_PLUGINS_BIN_TO_BUILD=ON `
  -DCMAKE_CXX_FLAGS="/DWIN32 /D_WINDOWS /GR /EHsc /utf-8" `
  -DCMAKE_C_FLAGS="/DWIN32 /D_WINDOWS /utf-8"
```

- 构建目录固定为 `build/lite`（已被 `.gitignore` 忽略），保留即可增量编译，不要每次删除。
- `-DCMAKE_CXX_FLAGS` / `-DCMAKE_C_FLAGS` 需要带上 MSVC 默认值并在末尾追加 `/utf-8`：源码是无 BOM 的 UTF-8（如 `src/Base/UnitsSchemasData.h` 中的 `° ′ ″`），中文 Windows（GBK 代码页）下不加 `/utf-8` 会报 `C2001 常量中有换行符`；若只写 `-DCMAKE_CXX_FLAGS="/utf-8"` 会覆盖默认 flags、丢掉 `/EHsc /GR`，使 `Clipper2Z` 等启用 `/WX` 的目标报 `C4530`。
- `FREECAD_COPY_*_TO_BUILD=ON` 会把 LibPack 的运行时 DLL 和 Qt 插件复制到构建目录，`build/lite/bin/FreeCAD.exe` 可直接运行。

**2. 编译（日常只需这一步）**

```powershell
msbuild build\lite\ALL_BUILD.vcxproj /m:8 /p:Configuration=Release /nologo /v:m
```

- 增量编译只重编改动的源文件及受影响的链接目标；`/m:8` 为并行度（16 GB 内存建议不超过 8）。
- **不要**加 `/p:TrackFileAccess=false`：那是上游 CI 配合 ccache 时用的，会在本地关闭 MSBuild 的 `.tlog` 编译跟踪，导致每次调用都退化为全量重编。
- `git pull` 修改了 `CMakeLists.txt` 时，MSBuild 的 `ZERO_CHECK` 会自动重新运行 CMake。
- `msbuild` 不在 PATH 时使用完整路径，如 `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\MSBuild\Current\Bin\amd64\MSBuild.exe`。
- 彻底重建：删除 `build/lite` 后重新执行第 1、2 步。

**3. 运行**

```powershell
.\build\lite\bin\FreeCAD.exe      # 图形界面
.\build\lite\bin\FreeCADCmd.exe   # 命令行
```

说明：LibPack 方式只产出可运行的构建目录，不生成便携包或安装包；需要产物打包时使用上面的 pixi 脚本（`package/bundle/windows/create_bundle.sh`），或参考 CI 的 `package/libpack-windows/create_bundle.sh`。

**4. 脚本（推荐）**

上面的步骤已固化为 `tools/lite/windows/` 下的脚本，细节与当前未接入的公共防护说明见 `tools/lite/windows/README.md`（平台总览见 `tools/lite/README.md`）：

```powershell
# 配置 + 编译（构建目录 build/lite；CMakeLists / 参数变化时加 -Reconfigure）
powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack

# 从 build/lite 组装裁剪后的 Lite 运行时（去掉 LibPack 工具链与无用 Python 包）；
# --profile 安装 LiteTools 并应用 Lite profile，--shortcut 创建开始菜单快捷方式
python tools/lite/windows/make_lite_install.py --src build/lite --dst D:\FreeCAD\FreeCAD-Lite --profile --shortcut

# 只重新应用 Lite profile（写 %APPDATA%\FreeCAD\v27-1\user.cfg，自动备份）
python tools/lite/windows/apply_profile.py
```

**5. 节省编译时间的精简开关（可选，默认未启用）**

配置阶段（第 1 步）追加下面的 `-D` 参数，可以跳过 Lite 用不到的目标。开关都需要重新配置（`-Reconfigure` 或重新执行第 1 步）后生效；已经编过的旧 `.obj` 不会自动删除，要彻底瘦身需删除 `build/lite` 后重新配置并编译：

| 开关 | 省下的 `.obj` | 说明 |
| --- | ---: | --- |
| `-DENABLE_DEVELOPER_TESTS=OFF` | 218（约 197 MB） | 不编译 `tests\` 下的 13 个 `*_tests_run.exe`，构建目录约省 213 MB |
| `-DBUILD_TECHDRAW=OFF` | 98（约 114 MB） | TechDraw 当前只编后端 App（GUI 在 Lite 源码中已移除），没有其他模块链接它 |
| `-DBUILD_MATERIAL=OFF` | 62（约 64 MB） | `Materials`/`MatGui`，无其他模块依赖；Lite 中前端本身是隐藏的 |
| `-DBUILD_MEASURE=OFF` | 20（约 16 MB） | 关闭 TechDraw 后才没有其他依赖者（`MeasureSelection` 宏只用 `Part`） |
| `-DBUILD_DRAFT=OFF`（可选，有风险） | 3（约 1 MB，安装目录约省 5 MB） | 编译耗时几乎为 0，但 `Part`/`PartDesign` 的 Python 代码有 `import Draft`，关闭后需实测是否走懒加载 |
| `-DFREECAD_VERSION_INCLUDE_GIT=OFF` | — | 不把 git 版本写进构建，减少每次提交后的增量重编 |

前四项同时启用约少编 400 个 `.obj`（约 13%），全量编译时间估计省 10–15%，裁剪后运行时约省 10 MB。**不要**关闭 `Part`、`PartDesign`、`Sketcher`、`Assembly`、`Spreadsheet`、`Mesh`、`Import`、`Show`：`3d_printer_design` 的 `scripts/common.py` 用 `Mesh.export` 导 STL、用 `Import` 导 STEP，`Assembly` 依赖 `Part`/`PartDesign`/`Spreadsheet`，`PartDesignGui` 依赖 `SketcherGui`/`PartGui`。

配置命令末尾追加的写法示例（其余参数同第 1 步）：

```powershell
  -DENABLE_DEVELOPER_TESTS=OFF `
  -DBUILD_TECHDRAW=OFF `
  -DBUILD_MATERIAL=OFF `
  -DBUILD_MEASURE=OFF `
  -DFREECAD_VERSION_INCLUDE_GIT=OFF
```

说明：以上开关只在本节记录，`tools/lite/windows/build_lite.ps1` 默认没有启用；数据来自当前 `build/lite` 中已生成 `.obj` 的统计，尚未实际用这些开关重新配置和编译验证。

**6. 大文档打开优化**

以 `3d_printer_design` 的 `朱雀V1.0_严格装配体.FCStd`（6049 对象、106,703 面）为例：无界面 `openDocument` 约 2.5 s，而 GUI 打开在默认参数下需 36–38 s，瓶颈在加载期间的反复鼠标预选拾取/高亮（`View.EnablePreselection`）与默认显示三角化精度（`Mod/Part.MeshDeviation=0.2`）。Lite 的对应优化：

- **profile（`tools/lite/windows/apply_profile.py`）**：写入 Windows `%APPDATA%\FreeCAD\v27-1\user.cfg`（写前备份）——`Mod/Part` 的 `MeshDeviation=0.5`、`MeshAngularDeflection=30`（只放宽屏幕显示，不影响导出）；`View.EnablePreselection=False`；`TreeView` 关闭 `SyncSelection/SyncView/PreSelection/RecomputeOnDrop/TreeActiveAutoExpand`；`Mod/Sketcher` 关闭 `AutoRecompute`；`General` 默认工作台 `PartDesignWorkbench`；`LiteTools` 的 `AutoCollapseLargeDocs=True`、`LargeDocThreshold=1000`、`FreezeLargeDocRecompute=True`。实测仅关预选 36–38 s → 约 9.5 s，仅放宽网格 → 约 19.6 s。
- **LiteTools 模块**（`make_lite_install.py --profile` 会复制到 `<dst>\Mod\LiteTools`）：GUI 启动后轮询，文档 ≥1000 对象且稳定时自动冻结重算并折叠模型树，改善打开后交互卡顿。
- **延迟预选（源码 `src/Gui/Selection/SoFCUnifiedSelection.cpp`）**：文档处于 `Restoring`/`Importing` 状态时跳过鼠标移动的预选拾取与高亮，恢复完成后下一次鼠标移动自动恢复悬停预选，因此即使保留 `EnablePreselection` 也不会在加载大文档时被反复拾取拖慢。
- **三维选择自动定位模型树并设置活动实体（源码 `src/Gui/Tree.cpp`，开关 `TreeView/AutoRevealSelectedSubElement=True`）**：在三维视图选中子元素（面/边/顶点）或整对象（包括默认点击实体后选中的完整 `PartDesign::Body`/`Part::Feature`）时，模型树展开到所属对象行并滚动定位，同时把所属 PartDesign Body / `App::Part` / Assembly 容器设为活动实体（直接调用视图 `setActiveObject`，不自动切换工作台）；取消选择时恢复选择前的展开状态，选择期间手动展开/折叠的分支保持手动结果，且不会取消已设置的活动实体。只处理单对象的子元素或整对象选择（选择数 ≤ 50，整对象选择仅响应来自三维视口的点击），在现有 100 ms 选择定时器内完成，不影响文档加载与预选；隐藏对象、`NoAutoExpand` 分支以及 `Restoring`/`Importing` 期间会跳过。
- **选择草图自动设为所属活动实体（源码 `src/Gui/Tree.cpp`）**：在模型树、三维视图或选择菜单中选中单个 `Sketcher::SketchObject`（含同一草图的子元素选择）时，自动把其所属的 `PartDesign::Body` / `App::Part` / Assembly 容器设为活动实体（已处于活动状态的对象不重复设置）；多选或非草图选择不处理，`Restoring`/`Importing` 期间跳过。
- **点击子元素默认选中完整 Body/零件（源码 `src/Gui/Selection/SoFCUnifiedSelection.cpp`，开关 `View/SelectWholeObjectOnSubElement=True`）**：在三维视图点击实体的面/边/顶点时，默认改为选中其所属的完整 `PartDesign::Body` 或普通 `Part::Feature` 零件对象，而不是单个子元素；`App::Part`/Assembly 仅作为容器不会向上选中，Link 选择外层链接对象，datum/草图的子元素保持原有原子选择。选中后会由上面的自动定位流程把所属 PartDesign Body / `App::Part` / Assembly 设为活动实体。按住 `Alt` 点击可临时恢复面/边/点选择，`Ctrl` 保持多选/加选语义；当倒角、圆角、草图选面等命令设置了选择 gate 时自动回退为原子子元素选择。只影响 3D 视口点击，不影响模型树点击及脚本/程序化选择；关闭时将 `User parameter:BaseApp/Preferences/View/SelectWholeObjectOnSubElement` 设为 `False`。

**7. 大文档保存优化**

- **Lite profile（`Document` 组）**：`CompressionLevel=3`（默认 7；226 MB 数据参考基准约 2.7 s → 1.8 s）、`SaveBinaryBrep=True`（用 OCCT 二进制 BRep 代替 ASCII `.brp`，仍是标准 FCStd 条目）、`SaveThumbnail=False`（跳过大装配体保存时的 4x MSAA 离屏缩略图渲染）。
- **未修改几何增量复用（源码 `src/Mod/Part/App/PropertyTopoShape.cpp` + `src/Base/Writer.cpp` + `src/3rdParty/zipios++`）**：恢复文档后记录每个形状的 `PropertyPartShape` 文件条目与形状身份；保存到同一路径且形状格式未变（`.brp` 仍为 `.brp` 或 `.bin` 仍为 `.bin`）时，直接从旧 FCStd 复制已压缩的原始条目到新包，不再调用 OCC 重新序列化该形状。修改该形状、粘贴/变换、撤销重做或切换保存格式会自动回退为正常序列化。自动恢复快照（`src/App/RecoverySnapshot.cpp`）同样复用上一份恢复快照：先写临时文件再替换 `fc_recovery_file.fcstd`，写入失败时保留旧快照。
- **默认外观小文件裁剪（源码 `src/App/PropertyStandard.cpp`）**：`ShapeAppearance` 只有一个材质且与当前默认外观一致时，不再为每个对象写一个约 76 字节的独立 zip 条目，由视图提供器构造时恢复默认外观；非默认/多面材质照常保存。
- **保存进度与防重入（源码 `src/App/Document.cpp` + `src/Gui/Document.cpp` + `src/Gui/AutoSaver.cpp`）**：保存时显示模态进度对话框（阶段 + 已写文件数），期间屏蔽用户输入并阻止重入；自动保存遇到手动保存会延后 1 秒重试；写入失败会清理未完成的临时文件，写入完成后若备份/重命名失败则保留完整临时文件以便恢复。

## 现有构建/打包脚本

| 脚本 | 作用 | 产物位置 |
| --- | --- | --- |
| `package/bundle/build.sh` | 使用 pixi/conda 环境配置、编译并安装 FreeCAD | 当前 conda/pixi 环境 |
| `package/bundle/linux/create_bundle.sh` | 生成 Linux AppImage 与 zsync | `dist/linux/` |
| `package/bundle/windows/create_bundle.sh` | 生成 Windows 便携版 7z，可选 NSIS 安装包 | `dist/windows/` |
| `package/libpack-windows/create_bundle.sh` | 从 LibPack 安装前缀生成 Windows 实验包 | `dist/windows/` |
| `package/WindowsInstaller/` | NSIS 安装包脚本与资源 | 安装包输出到 `dist/windows/` |
| `package/ubuntu/install-apt-packages.sh` | 安装 Ubuntu 编译依赖 | 无产物 |
| `package/package_ubuntu.sh` | Ubuntu 一键编译+打包入口 | `dist/linux/` |
| `package/package_windows.ps1` | Windows 一键编译+打包入口 | `dist/windows/` |

`dist/` 是本地打包产物目录，不纳入 Git 版本管理。

## 项目文档与工作区

- 项目状态、任务和目录说明由 pm 维护在 `.pm/` 中，请使用 `pm show`、`pm tree`、`pm task list` 查看，不要手改 `.pm/` 下的 JSON。
- 本地多代理开发的源码修改必须使用独立 git 工作树；编译构建只在 `main` 主工作区进行，构建目录固定为 `build/lite`（Lite），构建产物不纳入 Git。具体规则见 `AGENTS.md` 和 `.claude/CLAUDE.md`。
- 本地代码索引使用 codegraph 管理（项目根 `.codegraph/`，不纳入 Git）。

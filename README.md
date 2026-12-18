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

## Ubuntu 编译与运行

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

## 严格零件 / 装配模型

本地 FreeCAD 默认启用严格零件/装配模型（参数 `User parameter:BaseApp/Preferences/Mod/Part` 下的布尔开关 `StrictAssembly`，默认 `true`）：

- **零件定义**（普通 `App::Part`）：局部原点固定为 Identity（Placement 只读且强制回到 Identity），只能直接包含实体对象（`Part::Feature`、导入 STEP 实体、`PartDesign::Body`），允许一个零件多个实体；禁止嵌套零件、装配体、Link、普通 Group 或 datum。
- **实体局部位置**：实体相对零件原点的 Placement 可编辑；进入装配体后只能移动整个零件实例（`App::Link`），不能单独移动零件定义里的实体。
- **装配体**（`Assembly::AssemblyObject`）：允许嵌套子装配体；只保存实例引用（`App::Link` / 子装配体）、局部 `Placement` 和 `Joints`，不保存零件几何；根装配体 Placement 固定为 Identity，嵌套子装配体和实例保存相对父级的局部 Placement。
- **严格约束**：装配中的 `App::Link` 只能指向普通 `App::Part` 且不能是 LinkArray/LinkGroup；`AssemblyLink` 只能指向装配体。交互式加入非法对象会被过滤并抛出 `RuntimeError`；旧模型在严格模式下打开会标记 Error 并提示运行转换工具，不会静默删除非法子对象。
- **旧模型转换**：`Assembly.StrictAssembly` 模块提供 `convert_document` / `convert_assembly_file`（支持多 solid 拆实体、零件原点归一化、世界位姿转局部 Placement、刚体容器提升子装配体、关节重建与几何/求解校验）。`3d_printer_design` 项目的 `scripts/assemblies/convert_to_strict.py` 是调用示例。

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

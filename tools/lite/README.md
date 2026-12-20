# FreeCAD Lite 维护说明

本目录保存 FreeCAD 精简版的构建、裁剪、配置和测试脚本。

## 目录内容

- `build_lite.sh`：配置、编译、安装精简版 FreeCAD，随后修正 RUNPATH、裁剪运行时环境并应用配置
- `post_install.py`：修正 `RUNPATH`、清理隐藏/删除模块的前端和测试资源、裁剪头文件/静态库/文档/VTK/无用绑定、安装 `LiteTools`
- `apply_profile.py`：备份并更新 `~/.config/FreeCAD/v27-1/user.cfg`，安装宏、快捷键、工具栏、模板和 `LiteTools`
- `smoke_test.sh`：完整冒烟测试（安装检查、无界面、GUI、宏、模板、OpenSCAD 预览）
- `tests/`：冒烟测试脚本
- `Mod/LiteTools/`：启动辅助模块，大文档自动冻结重算并折叠模型树
- `Macro/`：精简版宏
- `templates/`：朱雀零件/参数化/装配体模板
- `make_templates.py`：重新生成模板
- `runtime-packages.txt`：最小 conda 运行环境包清单
- `freecad-openscad-preview`：调用 `/usr/local/bin/openscad` 把 STL 渲染为 PNG

## 构建规则

- 只在 `main` 主工作区 `/home/pc/github_repos_public/FreeCAD` 且处于 `main` 分支时构建；`build_lite.sh` 会拒绝在链接工作树或非 `main` 分支运行。
- 源码修改仍在独立工作树完成，用 `git-finish --merge --push` 合回 `main` 后再在主工作区构建。
- 构建目录固定为 `/home/pc/github_repos_public/FreeCAD/build/lite`，保留该目录用于增量编译，不要每次重建时删除。
- 并行度 `JOBS` 默认等于 CPU 核数（当前 12）；需要降低内存压力时可用 `JOBS=8 tools/lite/build_lite.sh` 覆盖。
- 构建产物由 `.gitignore` 的 `/build/` 忽略，不进入 Git 提交。
- 构建环境优先使用 `/opt/freecad`，不存在时自动使用主工作区 `.pixi/envs/default`；首次使用可在主工作区运行 `pixi install`，或用 `FREECAD_BUILD_ENV` 指定固定的工具链环境。

## 常用命令

在 `main` 主工作区仓库根目录执行：

```bash
# 一键重新构建、安装、裁剪并应用配置
tools/lite/build_lite.sh

# 不修改用户配置，只构建安装
NO_PROFILE=1 tools/lite/build_lite.sh

# 只重新应用用户配置（会自动备份）
python3 tools/lite/apply_profile.py

# 完整冒烟测试
tools/lite/smoke_test.sh
```

## 精简版安装位置

- 运行环境：`/opt/freecad-lite`
- 命令入口：`/usr/local/bin/FreeCAD`、`/usr/local/bin/FreeCADCmd` 等（指向精简版）
- 旧完整环境 `/opt/freecad` 与旧构建目录已删除，不再保留旧版本回滚
- 配置备份：`/home/pc/backup/`

> 注意：旧构建工具链 `/opt/freecad` 已随旧版本一并删除。以后需要重新编译时，先在 `main` 主工作区
> 恢复固定构建环境（例如运行 `pixi install` 生成 `.pixi/envs/default`，或通过 `FREECAD_BUILD_ENV`
> 指定新的固定环境前缀），再运行 `tools/lite/build_lite.sh`。日常运行和 `smoke_test.sh` 不依赖构建环境。

## 默认优化项

- 默认工作台：`PartDesign`
- 工作台：只显示 `PartDesign / Part / Sketcher / Assembly / Spreadsheet / Mesh`
- 隐藏前端：`Draft / TechDraw / Measure / Material` 仅保留后端
- 树视图：关闭同步选择、同步视图、树预选和自动展开
- 3D 视图：关闭预选高亮；显示曲面精度放宽为 `MeshDeviation=0.5`、`MeshAngularDeflection=30`（不影响导出）
- 大文档（默认 ≥1000 对象）：打开后自动冻结自动重算并折叠模型树
  - 阈值和开关：`BaseApp/Preferences/LiteTools`
- 保存：压缩级别 3、二进制 BRep、关闭缩略图；同一路径再次保存时未修改的 `PropertyPartShape` 形状复用旧 FCStd 压缩条目，默认外观不再写独立小文件，保存期间显示进度并阻止重入
- 导出：STL 默认 tolerance `0.05 mm`；STEP/IGES 默认单位 mm 且关闭选项对话框
- 测量：使用 `MeasureSelection` 宏，不启用 Measure 工作台前端

## 宏和快捷键

| 快捷键 | 宏 | 功能 |
|---|---|---|
| `Ctrl+Alt+P` | TreeCollapseParent | 折叠所选项目的父层级 |
| `Ctrl+Alt+A` | TreeCollapseAll | 折叠所有项目 |
| `Ctrl+Alt+S` | CollapseSiblings | 折叠同级节点 |
| `Ctrl+Alt+E` | ExpandOneLevel | 向下展开一层 |
| `Ctrl+Alt+O` | ShowOnlySelected | 只显示选中对象 |
| `Ctrl+Alt+H` | HideSelected | 隐藏选中对象 |
| `Ctrl+Alt+U` | ShowAllObjects | 显示全部对象 |
| `Ctrl+Alt+F` | FindObject | 按名称查找并选中对象 |
| `Ctrl+Alt+R` | ToggleAutoRecompute | 切换自动重算（冻结/恢复） |
| `Ctrl+Alt+M` | MeasureSelection | 测量选中对象的尺寸/体积/面积/距离 |
| `Ctrl+Alt+N` | NewFromTemplate | 从模板新建文档 |
| `Ctrl+Alt+X` | ExportSTL | 导出选中/可见对象为 STL |
| `Ctrl+Alt+Shift+X` | ExportSTEP | 导出选中/可见对象为 STEP |

全局工具栏“朱雀常用”包含建模、测量、模板、导出和重算切换按钮。

## 模板位置

`/home/pc/github_repos_private/3d_printer_design/templates/`

- `朱雀_零件模板.FCStd`：顶层 `App::Part` 零件定义 + 内部 `PartDesign::Body`，参数表放顶层
- `朱雀_参数化模板.FCStd`：同上，草图宽度/长度关联参数表
- `朱雀_装配体模板.FCStd`：根 `Assembly::AssemblyObject`（Identity）+ `App::Link` 引用顶层 `App::Part` 定义

三个模板均遵循当前零件/装配模型；`make_templates.py` 和 `tools/lite/templates/` 保持一致。独立零件模板的 `PartDef` Placement 可编辑；装配体模板仍使用旧 `App::Link` 实例，其引用的顶层 `PartDef` 保持 Identity 只读兼容锁定。运行环境安装 `Mod/Assembly/LegacyAssemblyConverter.py`，并保留 `Mod/Assembly/StrictAssembly.py` 作为旧脚本的兼容别名。

## 回滚

旧完整环境与旧构建目录已经按用户要求删除。如需恢复旧配置，可使用
`/home/pc/backup/freecad-user-cfg-*-before-lite-profile.cfg` 覆盖回
`~/.config/FreeCAD/v27-1/user.cfg`。

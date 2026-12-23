# FreeCAD 本地使用说明（Claude / Agent）

本项目只保留使用方式文档；上游开源贡献、行为准则和修改规范文档已移除。项目状态与任务由 `.pm/`（pm 工具）管理，详细命令见 `README.md`。

## 工作区与构建

- 主工作区：`/home/pc/github_repos/FreeCAD`（`main` 分支）。禁止直接在主工作区改源码或切分支。
- 改动源码前先建独立工作树：`~/.local/bin/git-begin "<理由>" --branch <前缀>/<主题>`；只在返回的工作树路径里改源码，不覆盖主工作区或其他工作树的改动。
- **修改完成后不要自动构建**：源码、脚本或配置修改完成后不要自行运行配置、编译、安装或打包；先提交、合并、推送，然后询问用户是否需要构建，只有用户明确要求时才执行构建。
- **编译构建只在 `main` 主工作区进行，禁止在工作树分支里运行构建**：先用 `git-finish --merge --push` 合回 `main`，询问用户是否构建，用户明确要求后再在主工作区运行配置、编译、安装或打包命令。
- **构建目录固定**：FreeCAD Lite 固定使用 `/home/pc/github_repos/FreeCAD/build/lite`，不要按工作树另设目录，也不要删除该目录（保留增量编译和缓存）。构建环境固定在主工作区 `.pixi/envs/default`（或 `FREECAD_BUILD_ENV` 指定的固定环境）。
- **构建产物不进 Git**：`build/`、`.pixi/`、`dist/` 等保持被 `.gitignore` 忽略，不要加入暂存区或提交。
- 修改完成后默认使用 `~/.local/bin/git-finish ...` 自动提交、合并并推送；构建需先询问用户。无法创建工作树时先告知用户。

## 提交与推送（强制）

- 每次修改完成后都必须自动用 `~/.local/bin/git-finish ... --merge --push` 收尾：提交到当前工作树分支、合并回 `main`，并推送到当前分支远端（本项目远程名为 `freecad-lite`，即 `freecad-lite/main`；`upstream` 指向 `FreeCAD/FreeCAD`，不推送）。
- 不要只停留在工作树未提交状态，也不需要再询问用户是否合并/推送；推送失败时必须明确报告卡在哪一步。
- 自动收尾只包含提交、合并和推送，不包含构建；构建/安装/打包必须先询问用户并等待同意。

## 联动项目：3d 打印机项目（3d_printer_design）

- 姊妹项目：`/home/pc/github_repos/3d_printer_design`（别名 3d 打印机 / 3d打印机 / 朱雀打印机 / 朱雀 V1.0；远端 `origin` = `git@github.com:1505860074/3d_printer_design.git`，基准分支 `main`）。
- 两个项目配套使用：FreeCAD Lite 为 3d 打印机的参数化建模、脚本与模型提供运行环境，3d 打印机项目是 FreeCAD Lite 的主要使用方与模型/脚本示例。
- **联动合并与推送（强制）**：每次在本项目完成修改并合并、推送后，必须同时检查 3d 打印机项目的 `main` 分支——有未提交改动或未推送提交时，一并提交、合并并推送到它的 `origin/main`；没有改动时也要 `git fetch origin` 确认 `main` 与 `origin/main` 一致。两个项目都完成后再报告推送结果；任一项目推送失败都要明确说明卡在哪一步，不得当作成功。

## 项目状态

- 用 `pm show`、`pm tree`、`pm task list` 查看 `.pm/` 管理的项目状态；不要手改 `.pm/*.json`。
- 代码检索/影响分析使用 codegraph：`codegraph status --json <项目根>`，必要时 `codegraph init -y` / `codegraph sync`。

## 构建与打包

```bash
pixi run initialize
pixi run configure
pixi run build
pixi run install
pixi run freecad
```

- Ubuntu 一键打包：`bash package/package_ubuntu.sh` → 固定输出 `dist/linux/`（AppImage 等）。
- Windows 本机 PowerShell 打包：`.\package\package_windows.ps1`（加 `-MakeInstaller` 生成 NSIS 安装包）→ 固定输出 `dist/windows/`。
- 其他脚本：`package/bundle/build.sh`、`package/bundle/linux/create_bundle.sh`、`package/bundle/windows/create_bundle.sh`、`package/libpack-windows/create_bundle.sh`。
- 不新增开源贡献/修改规范文档；新增说明只写使用方式。

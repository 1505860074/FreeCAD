# FreeCAD 本地使用说明（Claude / Agent）

本项目只保留使用方式文档；上游开源贡献、行为准则和修改规范文档已移除。项目状态与任务由 `.pm/`（pm 工具）管理，详细命令见 `README.md`。

## 工作区与构建

- 主工作区：`/home/pc/github_repos_public/FreeCAD`（`main` 分支）。禁止直接在主工作区改源码或切分支。
- 改动源码前先建独立工作树：`~/.local/bin/git-begin "<理由>" --branch <前缀>/<主题>`；只在返回的工作树路径里改源码，不覆盖主工作区或其他工作树的改动。
- **修改完成后不要自动构建**：源码、脚本或配置修改完成后不要自行运行配置、编译、安装或打包；先提交、合并、推送，然后询问用户是否需要构建，只有用户明确要求时才执行构建。
- **编译构建只在 `main` 主工作区进行，禁止在工作树分支里运行构建**：先用 `git-finish --merge --push` 合回 `main`，询问用户是否构建，用户明确要求后再在主工作区运行配置、编译、安装或打包命令。
- **构建目录固定**：FreeCAD Lite 固定使用 `/home/pc/github_repos_public/FreeCAD/build/lite`，不要按工作树另设目录，也不要删除该目录（保留增量编译和缓存）。构建环境固定在主工作区 `.pixi/envs/default`（或 `FREECAD_BUILD_ENV` 指定的固定环境）。
- **构建产物不进 Git**：`build/`、`.pixi/`、`dist/` 等保持被 `.gitignore` 忽略，不要加入暂存区或提交。
- 修改完成后默认使用 `~/.local/bin/git-finish ...` 自动提交、合并并推送；构建需先询问用户。无法创建工作树时先告知用户。

## 提交与推送（强制）

- 每次修改完成后都必须自动用 `~/.local/bin/git-finish ... --merge --push` 收尾：提交到当前工作树分支、合并回 `main`，并推送到远程 `origin/main`。
- 不要只停留在工作树未提交状态，也不需要再询问用户是否合并/推送；推送失败时必须明确报告卡在哪一步。
- 自动收尾只包含提交、合并和推送，不包含构建；构建/安装/打包必须先询问用户并等待同意。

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

# FreeCAD 本地 Agent 使用说明

本文件只记录本地使用与协作方式；项目状态和任务由 `.pm/` 管理，人用说明见 `README.md`。

## 工作区隔离与构建（强制）

本机可能同时有多个 Agent 使用 FreeCAD 仓库。禁止在主工作区
`/home/pc/github_repos_public/FreeCAD` 直接修改源码、切分支、reset/clean/stash。

- 修改源码前，先创建并使用独立 git 工作树：
  `~/.local/bin/git-begin "<一句话理由>" --branch <前缀>/<主题>`（或 `git worktree add`）。
- 只在自己的工作树里修改源码，不要移动、还原或覆盖主工作区和其他工作树的改动。
- 无法创建工作树时，先停止并告知用户。
- **修改完成后不要自动构建**：源码、脚本或配置修改完成后不要自行运行配置、编译、安装或打包；先按提交规则完成提交、合并、推送，然后询问用户是否需要构建（例如“需要我重新构建并安装吗？”）。只有用户明确要求构建时才执行构建。
- **编译构建只在 `main` 主工作区进行**：必须在 `/home/pc/github_repos_public/FreeCAD` 且处于 `main` 分支时运行配置、编译、安装或打包；禁止在任何工作树分支里运行构建。流程为：工作树修改源码 → `git-finish --merge --push` 合回 `main` → 询问用户是否构建 → 用户明确要求后再在 `main` 主工作区构建。
- **构建目录固定**：FreeCAD Lite 构建固定使用 `/home/pc/github_repos_public/FreeCAD/build/lite`，不要按分支或工作树另建构建目录，也不要每次重建时删除它（保留增量编译和缓存）。构建环境固定在主工作区的 `.pixi/envs/default`（或 `FREECAD_BUILD_ENV` 指定的固定环境）。
- **构建产物不入 Git**：`build/`、`.pixi/`、`dist/` 等构建和打包产物必须保持被 `.gitignore` 忽略，禁止 `git add` 或提交这些目录。
- 修改完成后默认使用 `~/.local/bin/git-finish ...` 收尾提交、合并并推送；是否构建按上面的规则先询问用户。

## 提交与推送（强制）

- 每次修改完成后都必须自动用 `~/.local/bin/git-finish ... --merge --push` 收尾：提交到当前工作树分支、合并回 `main`，并推送到远程 `origin/main`。
- 不要只停留在工作树未提交状态，也不需要再询问用户是否合并/推送；推送失败时必须明确报告卡在哪一步。
- 自动收尾只包含提交、合并和推送，不包含构建；构建/安装/打包必须先询问用户并等待同意。

## 项目状态与文档

- `.pm/`（pm 工具）是项目状态、任务、功能台账和目录说明的唯一来源；不手写新的项目规范文档。
- 查看当前状态：
  ```bash
  pm show
  pm tree
  pm task list
  ```
- 不要手改 `.pm/*.json`；进度用 `pm milestone` 管理，合并冲突后用 `pm repair`。
- 本地代码索引：没有 `.codegraph/` 时在项目根运行 `codegraph init -y`；需要更新时 `codegraph sync`。

## 构建与打包

- Ubuntu 编译/运行：`pixi run configure`、`pixi run build`、`pixi run install`、`pixi run freecad`。
- Ubuntu 一键打包：`bash package/package_ubuntu.sh`，产物固定输出到 `dist/linux/`。
- Windows 一键打包（Windows 本机 PowerShell）：`.\package\package_windows.ps1`，产物固定输出到 `dist/windows/`。
- Windows 需要安装包时加 `-MakeInstaller`；不要直接在 Linux 上交叉构建 Windows 安装包。
- 使用 `git-finish` 收尾时会自动更新 `.pm/` 并提交；构建/打包前确认 `BUILD_TAG` 和输出目录。

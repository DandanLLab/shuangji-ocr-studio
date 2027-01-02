# Gitee 镜像与上游同步说明

> 原则：**GitHub 是唯一主上游**。本地代码只推 GitHub `origin`；Gitee 是只读镜像，由 Gitee 仓库的「仓库镜像管理」自动 Pull 同步 GitHub，不向 Gitee 反向推送。

## 1. 地址约定

| 项 | 目标值 |
|---|---|
| 主上游 GitHub | `https://github.com/DandanLLab/shuangji-ocr-studio` |
| Gitee 镜像目标 | `https://gitee.com/DandanLLab/shuangji-ocr-studio` |
| Gitee 个人空间后缀 | 与 GitHub 同名 `DandanLLab`（Gitee 如强制小写会显示为 `dandanllab`，路径等价） |
| 本地默认推送 | `origin`（GitHub） |
| Gitee 同步方式 | Gitee 仓库「管理 → 仓库镜像管理」Pull 方向 + 自动同步 |

机器可读配置在根目录 `config.json` 的 `repository` 段：

```json
"repository": {
  "primary": "github",
  "github": "https://github.com/DandanLLab/shuangji-ocr-studio",
  "githubGit": "https://github.com/DandanLLab/shuangji-ocr-studio.git",
  "gitee": "https://gitee.com/DandanLLab/shuangji-ocr-studio",
  "giteeGit": "https://gitee.com/DandanLLab/shuangji-ocr-studio.git",
  "giteeAccountSuffix": "DandanLLab",
  "giteeMode": "pull_mirror",
  "giteeAutoSyncFromGithub": true,
  "localPushDefault": "origin"
}
```

## 2. 本地 Git 侧（已完成/可重复执行）

```bash
python3 tools/setup_gitee_mirror.py --status   # 查看当前 remote 与默认推送
python3 tools/setup_gitee_mirror.py --apply    # 写入/校正 origin、gitee、pushDefault=origin
git remote -v                                  # origin=GitHub，gitee=Gitee 镜像地址
git config --get remote.pushDefault            # origin
```

脚本会：

- 保证 `origin` 指向 GitHub 主上游；
- 添加/校正只读镜像 remote `gitee`（仅用于查看/手动对照，不设默认推送）；
- 设置 `remote.pushDefault=origin`、`branch.master.remote=origin`，并给 `gitee` 打上 `skipDefaultUpdate=true`，避免日常误推 Gitee。

日常只用：

```bash
git push origin master
```

不要 `git push gitee ...`；不要把 `gitee` 设为默认 push remote，否则镜像会被分叉。

## 3. Gitee 网页一次性配置（需要账号本人登录）

### 3.1 把 Gitee 个人空间后缀改为与 GitHub 同名

1. 登录 Gitee，右上角头像 → **设置** → **账号设置 / 个人空间地址**；
2. 将个人空间地址（个性后缀）改为 `DandanLLab`（如果 Gitee 只接受小写，会保存为 `dandanllab`，网址大小写等价）；
3. 保存后确认 `https://gitee.com/DandanLLab` 能打开个人的空间；
4. 若提示后缀已被占用或修改次数受限，改用个人设置里允许的变更入口（或联系 Gitee 支持），不要另起一个不一致的小号。

### 3.2 创建 Gitee 仓库（若尚未存在）

在个人空间下新建公开仓库 `shuangji-ocr-studio`，**不要初始化 README / .gitignore / License**（避免和 GitHub 历史冲突）；仓库地址目标为：

```text
https://gitee.com/DandanLLab/shuangji-ocr-studio
```

### 3.3 绑定 GitHub → Gitee 自动 Pull 镜像

1. 打开 Gitee 仓库 → **管理** → **仓库镜像管理** → **添加镜像**；
2. 镜像方向选择 **Pull（拉取）**；
3. 镜像仓库选择 GitHub 仓库 `DandanLLab/shuangji-ocr-studio`；
4. 填写 GitHub 私人令牌（Personal Access Token），需要勾选权限：`repo` 与 `admin:repo_hook`；
5. 勾选 **自动从 GitHub 同步仓库**（webhook 触发自动同步）；
6. 保存后可在镜像管理页查看同步状态，必要时点一次「同步」。

说明：Gitee 官方镜像说明参考 Gitee 博客《GitHub 与 Gitee 镜像同步：一次提交，两个仓库》（https://blog.gitee.com/2026/01/23/github-gitee-mirror-sync-one-commit-two-repos/ ）。该页面步骤会随 Gitee 后台改版略有差异，以 Gitee 当前「仓库镜像管理」界面为准。

## 4. 验收清单

- [ ] `git remote -v`：`origin` 指向 GitHub；`gitee` 指向 Gitee 目标仓库；
- [ ] `git config --get remote.pushDefault` 输出 `origin`；
- [ ] Gitee 个人空间后缀已改为 `DandanLLab`（或平台允许的等价小写）；
- [ ] Gitee 仓库已建立且镜像管理显示 Pull + 自动同步；
- [ ] 在 GitHub 推送一次提交后，Gitee 仓库自动出现同一提交；
- [ ] 仓库 README / 安装文档国内镜像入口指向 Gitee 目标地址。

## 5. 排查

| 现象 | 处理 |
|---|---|
| Gitee 镜像未同步 | 看 Gitee 镜像管理同步日志；确认 GitHub PAT 具备 `repo` + `admin:repo_hook` 且未过期；确认 Gitee 仓库非空冲突（初始不要勾选初始化仓库） |
| GitHub webhook 未投递 | GitHub 仓库 Settings → Webhooks 检查 Gitee 添加的 hook 与最近投递状态 |
| 本地误推到 Gitee | 立即以 GitHub 为准在 Gitee 重新同步/重建镜像；确认 `remote.pushDefault=origin` |
| Gitee 账号改后缀提示占用 | 只能用账号本人有权限的后缀；不要为此改动 GitHub 主仓库地址。若确实无法改，把 `config.json[repository].giteeGit` 改成实际 Gitee 地址并重跑 `setup_gitee_mirror.py --apply` |

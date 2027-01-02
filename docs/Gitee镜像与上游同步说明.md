# Gitee 镜像与上游同步说明

GitHub 是唯一主上游；Gitee 只做只读 Pull 镜像，不向 Gitee 推送。

## 1. 地址与配置

| 项 | 值 |
|---|---|
| GitHub 主上游 | `https://github.com/DandanLLab/shuangji-ocr-studio` |
| Gitee 国内镜像 | `https://gitee.com/DandanLLab/shuangji-ocr-studio` |
| 本地默认推送 | `origin`（GitHub） |
| Gitee 同步方式 | Gitee 仓库镜像 Pull 自动同步 |

`config.json` 的 `repository` 段记录同一份配置：

```json
"repository": {
  "primary": "github",
  "github": "https://github.com/DandanLLab/shuangji-ocr-studio",
  "githubGit": "https://github.com/DandanLLab/shuangji-ocr-studio.git",
  "gitee": "https://gitee.com/DandanLLab/shuangji-ocr-studio",
  "giteeGit": "https://gitee.com/DandanLLab/shuangji-ocr-studio.git",
  "giteeMode": "pull_mirror",
  "giteeAutoSyncFromGithub": true,
  "localPushDefault": "origin"
}
```

## 2. 本地 Git

```bash
python3 tools/setup_gitee_mirror.py --status   # 查看 remote 与默认推送
python3 tools/setup_gitee_mirror.py --apply    # 校正 origin、gitee 与 pushDefault=origin
git push origin master
```

`gitee` 仅作只读对照 remote（`skipDefaultUpdate=true`），不要向它推送。

## 3. 同步排查

- 推送 GitHub 后，Gitee 通过仓库镜像自动 Pull 同步；同步结果见 Gitee「管理 → 仓库镜像管理」。
- 未同步时，检查 Gitee 镜像管理记录，以及 GitHub 仓库 Settings → Webhooks 中 `https://gitee.com/DandanLLab/shuangji-ocr-studio/sync_tasks/callback` 的投递状态。

# grafana-ops-panel（占位目录）

本目录的**源码由教程 09 步骤 1** 用 `npx @grafana/create-plugin@latest` 现场脚手架生成，环境侧不预建源码（避免与学员路径冲突）。仓库只保留本占位与 `dist/` 空目录，目的：

- 保证 `platform-lgtm/compose.plugin-dev.yaml` 中 `../extensions/grafana-ops-panel/dist` 挂载源存在且归当前用户所有——若由 Docker 代为创建，目录归属 root，学员的 `npm run build` 会写入失败；
- 开发叠加层见 `platform-lgtm/compose.plugin-dev.yaml`：未签名插件开关（`GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS`）只允许存在于该叠加层，绝不进入默认 `compose.yaml`。

在完成教程 09 步骤 1 之前不要往本目录提交源码；步骤 10 完成后按教程的签名/发布清单整理提交。

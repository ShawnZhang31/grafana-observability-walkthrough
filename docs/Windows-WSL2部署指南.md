# Windows WSL2 部署指南

> 适用：在 Windows 上部署本仓库两套演练环境（`platform-lgtm/` 与 `platform/`）。两套环境的容器都是 Linux 镜像、脚本都是 bash，因此 Windows 上统一走 **WSL2 + Docker Desktop**。macOS / Linux 用户直接按 [根 README](../README.md) 启动即可，无需本指南。

## 0. 前置条件

- Windows 10 版本 2004 及以上，或 Windows 11。
- BIOS 已开启虚拟化（Intel VT-x / AMD-V）。
- 具备管理员权限。
- 建议给 Docker 预留 ≥ 8 GB 内存、8 GB 可用磁盘。

## 1. 安装并启用 WSL2

以管理员身份打开 PowerShell，执行：

```powershell
wsl --install
```

这会安装 WSL2 与默认发行版（通常是 Ubuntu）。执行后**重启系统**。

重启后校验并确保默认版本是 2：

```powershell
wsl --set-default-version 2
wsl --version
```

**预期结果**：能看到 `WSL version`、内核版本与发行版列表；`default version` 为 2。

## 2. 安装 Docker Desktop 并启用 WSL2 后端

1. 下载安装 [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/)。
2. 打开 Docker Desktop → **Settings → General** → 勾选 **Use the WSL 2 based engine**。
3. **Settings → Resources → WSL Integration** → 打开你刚装的发行版（如 Ubuntu）的开关。
4. 应用设置并重启 Docker Desktop。

**校验**：进入 WSL 执行

```bash
docker --version && docker info
```

**预期结果**：能看到 Docker 客户端版本，且 `docker info` 的 `Server` 段正常、无连接报错。

## 3. 在 WSL2 发行版内 clone 仓库（关键）

这一步决定性能与正确性：**仓库必须放在 WSL2 发行版自己的文件系统里，不能放在 `/mnt/c`（Windows 盘）**。

进入 WSL（PowerShell 里执行 `wsl`，或直接开 Windows Terminal 的 Ubuntu 标签），然后：

```bash
cd ~
git clone git@github.com:ShawnZhang31/grafana-observability-walkthrough.git
cd grafana-observability-walkthrough
```

> 若走 HTTPS 而非 SSH，把地址换成 `https://github.com/ShawnZhang31/grafana-observability-walkthrough.git`。

**为什么不能放 `/mnt/c`**：`platform-lgtm/data/` 是宿主盘绑定挂载（Loki / Prometheus / Tempo / Alloy 的 TSDB 与运行数据），落在 Windows 盘上跨文件系统读写会显著变慢；且 Docker 在 Linux 侧创建目录时属主会变成 root，可能导致写入失败。放在 `~`（发行版 ext4 文件系统）下则无此问题。

## 4. 行尾设置（避免脚本 `^M` 报错）

脚本是 LF 行尾。若你用 **Git for Windows**（而非 WSL 里的 Linux git）clone，其默认 `core.autocrlf=true` 会把 LF 转成 CRLF，bash 会报 `bad interpreter: /usr/bin/env bash^M`。

在仓库目录里执行（或加 `--global` 全局设置）：

```bash
git config core.autocrlf input
```

若文件已检出成 CRLF，重新 clone，或在 WSL 里去掉 `\r`：

```bash
find . -type f \( -name '*.sh' -o -name 'scenario' \) -exec sed -i 's/\r$//' {} +
```

**校验**：

```bash
file platform-lgtm/scripts/start.sh
```

**预期结果**：输出含 `ASCII text` 且**不含** `CRLF`。

## 5. 启动环境

脚本自带 `cd` 到所在目录，从仓库根目录执行即可（两套**不要同时启动**）：

```bash
# LGTM 核心课程
./platform-lgtm/scripts/start.sh
./platform-lgtm/scripts/verify-live-data.sh

# OpenSearch 选修课程（与上面互斥）
./platform/scripts/start.sh
./platform/scripts/verify-live-data.sh
```

**预期结果**：`start.sh` 逐个等待服务就绪；`verify-live-data.sh` 七项全部通过。

若报 `permission denied`，补执行位（正常 git clone 会保留执行位，除非手动拷贝丢失）：

```bash
chmod +x platform-lgtm/scripts/*.sh platform-lgtm/scripts/scenario \
         platform/scripts/*.sh      platform/scripts/scenario
```

首次启动会拉取较大镜像，建议培训前提前完成。

## 6. 从 Windows 浏览器访问

WSL2 默认开启 `localhostForwarding`，Docker Desktop 也做端口转发，因此直接在 **Windows 浏览器** 打开即可：

| 入口 | 地址 |
|---|---|
| Grafana | <http://localhost:3001> |
| Prometheus | <http://localhost:9090> |
| OpenSearch Dashboards（OpenSearch 环境） | <http://localhost:5601> |

访问不到时，依次检查：环境是否真的起来了（`verify-live-data.sh` 是否通过）、Docker Desktop 的 WSL Integration 是否勾选了当前发行版、两套环境是否误同时启动导致端口冲突。

## 7. 资源建议（可选）

WSL2 默认分到的内存可能偏小，跑这套栈建议在 `C:\Users\<你的用户名>\.wslconfig` 里给足资源：

```ini
[wsl2]
memory=8GB
processors=4
swap=2GB
```

改完在 PowerShell 执行 `wsl --shutdown` 后重新进入才生效。

## 8. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `bad interpreter: /usr/bin/env bash^M` | CRLF 行尾 | 见步骤 4 |
| `permission denied: ./scripts/start.sh` | 丢失执行位 | `chmod +x`（见步骤 5） |
| WSL 里 `docker` 找不到 | 未启用 WSL Integration | 见步骤 2.3 |
| 数据目录属主变 root / 写入慢 | 仓库放在 `/mnt/c` | 见步骤 3，移到 `~` 下 |
| 端口起不来 | 两套环境同时启动 | 互斥运行，先停一套 |
| 内存不足 / 容器被杀 | WSL2 内存上限过低 | 见步骤 7 |

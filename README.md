# Grafana 可观测体系全中文实战课程

这是一套可直接用于团队培训的中文课程包。它不使用静态截图或预制数据，而是启动有调用关系的业务服务，由 k6 持续产生实时流量。每个请求都会形成指标、日志和 Trace，供学员查询、可视化、告警、故障定位和扩展开发。

课程包由两门**完全独立、互不依赖**的课程组成，各自使用一套环境与讲义：

| 课程 | 技术栈 | 环境 | 讲义 |
|---|---|---|---|
| **LGTM 核心课程**（10 天必修 + 2 天插件进阶） | Prometheus 原生指标 + Alloy + Loki + Tempo + Grafana（含插件开发、权限与 Keycloak OIDC） | `platform-lgtm/` | [docs/lgtm/](docs/lgtm/README.md) |
| **OpenSearch 选修课程**（3 天） | OpenTelemetry + Collector + Data Prepper + OpenSearch 日志/Trace 检索 | `platform/` | [docs/opensearch/](docs/opensearch/README.md) |

两门课互不包含、互不依赖，课堂机器**不要同时启动**两套环境（内存不足）。选课与对比说明见 [OpenSearch 选修课程](docs/opensearch/README.md)。

## 课程导航

### LGTM 核心课程

- [课程规划与实施规范](docs/lgtm/课程规划.md) —— 10 天必修 + 2 天插件进阶的总体设计与 `platform-lgtm/` 实施契约
- [教程集目录与使用方法](docs/lgtm/README.md) —— 第 1—12 课自学教程 + 附录速查

### OpenSearch 选修课程

- [OpenSearch 选修课程](docs/opensearch/README.md) —— 定位、适合谁、课程表与选课建议
- 第 1—3 课 + 附录，见该课程 README 的课程表

## 环境启动

两套环境分别启动，**不要同时运行**。

```bash
# LGTM 核心课程
cd platform-lgtm && ./scripts/start.sh && ./scripts/verify-live-data.sh

# OpenSearch 选修课程
cd platform && ./scripts/start.sh && ./scripts/verify-live-data.sh
```

首次启动会下载数个较大的镜像，建议培训前提前完成。两套环境都有统一的 `scenario` 控制器做故障注入（每次切换在 Grafana 写 Annotation），`stop.sh` 停止环境但**保留数据卷**。

### 运行平台

- 演练环境适配 **macOS 与 Linux**（x86_64 / arm64）。
- **Windows** 请通过 **WSL2** 运行：容器是 Linux 镜像、脚本是 bash，需要 Docker Desktop 的 WSL2 后端，且发行版内要有 `bash`、`curl`、`python3`。
- **宿主绑定挂载注意**：把仓库 clone 到 WSL2 发行版自己的文件系统里（例如 `/home/<用户>/...`），**不要**放在 `/mnt/c`（Windows 盘）。`platform-lgtm/data/` 等写密集的宿主盘挂载若落到 Windows 盘，Loki / Prometheus / Tempo 的 TSDB 写入会明显变慢，文件属主也可能不正确。
- Windows 上的完整分步操作见 [Windows WSL2 部署指南](docs/Windows-WSL2部署指南.md)。

## 数据路径

LGTM 核心课程：

```text
指标：应用/Exporter /metrics ──Prometheus 拉取──> Grafana 发 PromQL 查询
日志：应用 OTel Logs ──OTLP──> Alloy ──> Loki ──> Grafana 查询
Trace：应用 OTel Traces ──OTLP──> Alloy ──> Tempo ──> Grafana 查询
```

OpenSearch 选修课程：

```text
指标：应用 /metrics ──Prometheus 拉取──> Grafana 发 PromQL 查询
日志：应用 OTel Logs ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch ──> Grafana / Dashboards 查询
Trace：应用 OTel Traces ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch ──> Trace Analytics / 服务地图
```

两条主线的关键区别：LGTM 用 Loki/Tempo 的 Stream/Tag 模型，OpenSearch 用倒排索引/映射/分片模型。完整端口契约、架构边界见各自课程规划与 README。

## 版本基线

两门课都固定到明确的 patch 版本、**禁止使用 `latest`**，用于保证实验一致性。

- **LGTM 核心课程**（2026-08-31 锁定，写入 `platform-lgtm/.env`）：Grafana 13.2.0、Prometheus 3.13.2 LTS、Loki 3.7.6、Tempo 3.0.2、Alloy 1.19.2、k6 2.0.0、Keycloak 26.2.0、Mailpit 1.31.0。锁定流程与 API 差异见[课程规划 §4.5](docs/lgtm/课程规划.md)。
- **OpenSearch 选修课程**（2026-08-06 固定，写入 `platform/compose.yaml`）：Prometheus 3.13.0、Grafana 13.1.1、OpenTelemetry Collector Contrib 0.157.0、OpenSearch/OpenSearch Dashboards 3.6.0、Data Prepper 2.16.0、k6 2.0.0。

升级任何组件前必须重跑对应环境的 `verify-live-data.sh`。

## 安全边界

- 两套环境均使用弱口令、禁用部分安全能力（如 OpenSearch Security）并直接暴露端口，**仅限本机隔离学习，不得对公网开放**，不得直接当作生产配置。
- 不把真实 Token、密码、Cookie 或用户数据写进仓库和截图。
- 不把 `request_id`、用户 ID 等高基数字段设计成指标标签或滥用索引字段。
- 未签名 Grafana 插件只在 `platform-lgtm` 的插件开发叠加层（`compose.plugin-dev.yaml`）允许加载，绝不进入默认 `compose.yaml`。

## 维护原则

- 两套环境互斥运行，不要在同一台课堂机器上同时启动。
- 每次升级先修改一个组件，运行对应环境的 `verify-live-data.sh` 通过后再升级下一个。
- 组件有配套关系的（如 OpenSearch 与 OpenSearch Dashboards 的主/次/补丁版本）必须匹配；Collector 的 Contrib 组件升级前阅读 Breaking Changes。
- 脚本、文档与 Compose 是同一份契约：改了端口、索引名或场景，同步更新讲义与速查。
- `platform-lgtm/data/` 与未纳入版本库的运行数据不入库；环境命名卷不得删除。

详细维护与验收规范见 [LGTM 课程规划](docs/lgtm/课程规划.md) 与 [OpenSearch 选修课程 README](docs/opensearch/README.md)。

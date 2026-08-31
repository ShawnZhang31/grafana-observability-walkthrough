# AGENTS.md

本文件写给维护者与 AI 协作（`CLAUDE.md` 是它的软链接，二者内容相同）。修改本仓库前先读这里。

## 项目结构

```
可观测培训/
├── README.md                      # 单入口：两门课导航 + 环境启动 + 数据路径 + 版本/安全/维护
├── docs/
│   ├── lgtm/                      # LGTM 核心课程讲义（12 课 + 2 附录 + README + 课程规划）
│   └── opensearch/                # OpenSearch 选修课程讲义（3 课 + 附录 + README）
├── platform-lgtm/                 # LGTM 核心课程环境（Prometheus + Alloy + Loki + Tempo + Grafana + Keycloak）
│   └── scripts/  start.sh / stop.sh / scenario / verify-live-data.sh
├── platform/                      # OpenSearch 选修课程环境（OTel Collector + Data Prepper + OpenSearch）
│   └── scripts/  start.sh / stop.sh / scenario / verify-live-data.sh
└── extensions/
    ├── grafana-ops-panel/         # LGTM 插件工程空目录占位（教程 09/12 现场脚手架）
    └── prometheus-health-exporter/ # OpenSearch 环境 health-exporter 服务的 build 上下文，勿删
```

## 两套环境互斥运行

- `platform-lgtm/` 与 `platform/` 是两套独立环境、两套独立讲义，**不要在同一台机器同时启动**（内存不足）。
- 两门课互不依赖。改其中一套不要顺手改另一套；如果确实需要联动，先确认是否破坏「互斥」契约。

## 安全边界（必须遵守）

- 弱口令（`admin/admin` 等）仅本机、仅教学；不泄露真实凭据、Token、Cookie 或用户数据进仓库/截图。
- 不把订单号、用户 ID、`request_id`、Trace ID 等**高基数/敏感字段**设计成指标标签或滥用索引字段。
- 未签名 Grafana 插件只在 `platform-lgtm/compose.plugin-dev.yaml` 叠加层允许加载，绝不写进默认 `compose.yaml`。
- OpenSearch 环境禁用了 Security 插件并直接暴露端口，不得对公网开放。

## 脚本与文档是同一份契约

- 端口、索引名、场景名、字段路径一旦改动，同步更新：Compose/YAML 配置、`scripts/`、讲义（docs）、速查附录、根 README。
- 索引名以 Data Prepper 实际产出的为准（`logs-otel-v1-*`、`otel-v1-apm-span-*`、`otel-v2-apm-service-map`），改 pipeline 前先对着运行环境核对。
- 改脚本后用 `bash -n` 校验语法；改链接后遍历校验 `docs/` 内相对 markdown 链接指向存在的文件。

## 数据与运行产物

- `platform-lgtm/data/`（宿主绑定挂载）不入库，`.gitignore` 已覆盖。
- `platform/` 用 Docker 命名卷，`stop.sh` 用 `docker compose stop`（不是 `down`）保留数据卷；**卷与镜像不得删除**。

## 版本管理

- 全部固定到明确 patch 版本，禁止 `latest`。升级任何组件前重跑对应环境 `verify-live-data.sh`。
- 有配套关系的组件（OpenSearch 与 Dashboards 主/次/补丁）必须匹配；Collector Contrib 升级前阅读 Breaking Changes。

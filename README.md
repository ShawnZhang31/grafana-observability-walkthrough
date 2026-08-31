# Grafana 可观测体系全中文实战课程

这是一套可直接用于团队培训的中文课程包。它不使用静态截图或预制数据，而是启动两个有调用关系的业务服务，由 k6 持续产生实时流量。每个请求都会形成指标、日志和 Trace，供学员查询、可视化、告警、故障定位和扩展开发。

课程包由两门**完全独立**的课程组成：

| 课程 | 技术栈 | 环境 | 状态 |
|---|---|---|---|
| **LGTM 核心课程**（10 天必修 + 2 天插件进阶） | Prometheus 原生指标 + Alloy + Loki + Tempo + Grafana（含插件开发、权限与 Keycloak OIDC） | `platform-lgtm/` | 规划与讲义已完成，环境待实施 |
| **OpenSearch 独立选修课程**（3 天） | OpenTelemetry + Data Prepper + OpenSearch 日志/Trace 检索 | `platform/` | **今天即可运行** |

两门课互不包含、互不依赖，课堂机器**不要同时启动**两套环境（内存不足）。选课与对比说明见 [OpenSearch 独立选修课程](docs/15-OpenSearch独立选修课程.md)。

## 最快上手（OpenSearch 选修课程，当前可运行）

前置条件：Docker Desktop，建议分配至少 6 GB 内存、8 GB 可用磁盘。

```bash
cd platform
./scripts/start.sh
```

首次启动会下载数个较大的镜像，耗时取决于网络；建议培训前提前完成。启动后运行：

```bash
./scripts/check.sh
```

| 入口 | 地址 | 说明 |
|---|---|---|
| Grafana | <http://localhost:3001> | `admin/admin`，已预置中文仪表板 |
| Prometheus | <http://localhost:9090> | PromQL、Targets、Rules、Alerts |
| OpenSearch Dashboards | <http://localhost:5601> | 日志、Trace、APM 和服务地图 |
| OpenSearch API | <http://localhost:9200> | REST API、Query DSL、索引与分片实验 |
| 订单前台 | <http://localhost:8080/docs> | 业务 API 与实时 `/metrics` |
| 库存服务 | <http://localhost:8081/docs> | 业务 API 与故障注入接口 |

一键注入故障：

```bash
./scripts/chaos-on.sh
# 观察 3-5 分钟后恢复
./scripts/chaos-off.sh
```

停止环境（保留数据）：

```bash
./scripts/stop.sh
```

## 课程导航

### LGTM 核心课程（规划完成，环境待实施）

1. [Grafana 可观测全栈培训课程规划](docs/14-Grafana可观测全栈培训课程规划.md) —— 10 天必修 + 2 天插件进阶的总体设计与 `platform-lgtm/` 实施契约
2. [教程集目录与使用方法](docs/教程/README.md) —— 第 1—12 课自学教程 + 附录速查

### OpenSearch 独立选修课程（当前可运行）

1. [OpenSearch 独立选修课程说明](docs/15-OpenSearch独立选修课程.md) —— 定位、选课建议与文档映射
2. [课程总览与学习路线](docs/00-课程总览与学习路线.md)
3. [实验环境与数据流](docs/01-实验环境与数据流.md)
4. [Prometheus 从入门到生产](docs/02-Prometheus从入门到生产.md)
5. [Grafana 从可视化到扩展平台](docs/03-Grafana从可视化到扩展平台.md)
6. [OpenTelemetry 从埋点到 Collector](docs/04-OpenTelemetry从埋点到Collector.md)
7. [OpenSearch 日志链路与搜索](docs/05-OpenSearch日志链路与搜索.md)
8. [端到端排障与故障演练](docs/06-端到端排障与故障演练.md)
9. [四套扩展与插件开发](docs/07-四套扩展与插件开发.md)
10. [生产架构治理与容量规划](docs/08-生产架构治理与容量规划.md)
11. [讲师手册](docs/09-讲师手册.md)
12. [学员考核题](docs/10-学员考核题.md)
13. [参考答案与评分标准](docs/11-参考答案与评分标准.md)
14. [两天四场景培训演练方案](docs/12-两天四场景培训演练方案.md)
15. [学员逐步操作手册（零基础版）](docs/13-学员逐步操作手册.md)

## 两套环境的数据路径

OpenSearch 选修课程（当前可运行）：

```mermaid
flowchart LR
    K["k6 持续实时流量"] --> F["订单前台"]
    F --> I["库存服务"]
    F -->|"/metrics 拉取"| P["Prometheus"]
    I -->|"/metrics 拉取"| P
    F -->|"OTLP: 指标/日志/Trace"| C["OpenTelemetry Collector"]
    I -->|"OTLP: 指标/日志/Trace"| C
    C -->|"OTLP 指标"| P
    C -->|"OTLP 日志与 Trace"| D["Data Prepper"]
    D --> O["OpenSearch"]
    P --> G["Grafana"]
    O --> G
    O --> OD["OpenSearch Dashboards"]
```

LGTM 核心课程（规划图，环境待实施）：

```mermaid
flowchart LR
    K["k6 持续实时流量"] --> F["订单前台"]
    F --> I["库存服务"]
    F -->|"/metrics 拉取"| P["Prometheus"]
    I -->|"/metrics 拉取"| P
    F -->|"OTLP 日志与 Trace"| A["Grafana Alloy"]
    I -->|"OTLP 日志与 Trace"| A
    A -->|"OTLP"| L["Loki"]
    A -->|"OTLP"| T["Tempo"]
    P --> G["Grafana"]
    L --> G
    T --> G
```

LGTM 核心课程的指标链路是 Prometheus 原生拉取，OTel 管道只承载日志与 Trace；完整架构、端口契约与实施边界见[课程规划](docs/14-Grafana可观测全栈培训课程规划.md)。

## 版本基线

OpenSearch 选修课程在 2026-08-06 固定如下学习版本，用于保证实验一致性：Prometheus 3.13.0、Grafana 13.1.1、OpenTelemetry Collector Contrib 0.157.0、OpenSearch/OpenSearch Dashboards 3.6.0、Data Prepper 2.16.0。不建议在开课当天直接改为 `latest`。

LGTM 核心课程的候选版本基线（Grafana 13.2.0、Prometheus 3.13.2 LTS、Loki 3.7.6、Tempo 3.0.2、Alloy 1.19.0）与锁定流程见[课程规划 §4.5](docs/14-Grafana可观测全栈培训课程规划.md)，须在环境实施时最终锁定。

两套学习环境均禁用部分安全能力、使用弱口令，且端口直接暴露在本机。这只适用于本地隔离实验，不得对公网开放，不得直接当作生产配置。

## 维护原则

OpenSearch 选修课程（`platform/`）：

- 每次升级先修改一个组件，运行 `platform/scripts/check.sh` 后再升级下一个。
- OpenSearch 与 OpenSearch Dashboards 的主、次、补丁版本必须匹配。
- OpenTelemetry Collector 的 Contrib 组件可以包含 alpha/beta 能力，升级前必须阅读 Breaking Changes。
- Grafana 插件版本固定，避免开课时同步升级造成数据源不可用。

LGTM 核心课程（`platform-lgtm/`）的验收与升级规范见[课程规划](docs/14-Grafana可观测全栈培训课程规划.md)；实施前不执行任何仅属于该环境的命令。

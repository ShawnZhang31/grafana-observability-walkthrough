# Grafana 可观测全栈培训课程规划

> 课程主线：Prometheus 原生指标采集 + OpenTelemetry 日志/Trace 采集 + Loki/Tempo 存储 + Grafana 展示、分析、告警、插件与身份治理
> 适用对象：对可观测技术栈不熟悉的开发、测试、运维、SRE 与平台研发人员
> 推荐学制：10 天必修（60 小时）+ 2 天 Grafana 插件深化选修（12 小时）
> 文档状态：课程总体设计与下一版实验环境实施规范；当前仓库的 Loki、Tempo、Alloy、Keycloak 和插件工程仍需按本文建设
> 课程边界：本课程为纯 Grafana LGTM 核心课程，不含 OpenSearch。OpenSearch/Data Prepper 相关内容已拆分为独立的 [OpenSearch 选修课程](15-OpenSearch独立选修课程.md)，使用仓库现有 `platform/` 环境，与本课程规划中的 `platform-lgtm/` 环境完全分离

## 一、先把采集边界说清楚

本课程不会为了“使用 OpenTelemetry”而把所有数据强行塞进同一条管道。不同信号采用最适合它的主链路：

| 信号 | 课程主链路 | OpenTelemetry 的位置 | Grafana 的位置 |
|---|---|---|---|
| 指标 | 应用/Exporter 暴露 `/metrics` → Prometheus 定时拉取和存储 → Grafana 查询 Prometheus | 非必经；只在对比实验中演示 OTLP Metrics | 查询、展示、关联和告警，不存储 Prometheus 指标 |
| 应用日志 | OTel SDK/日志桥接 → Grafana Alloy → Loki 原生 OTLP 接口 → Grafana 查询 Loki | 主采集规范 | 查询、聚合、关联和告警，不存储日志 |
| Trace | OTel SDK/自动埋点 → Grafana Alloy → Tempo → Grafana 查询 Tempo | 主采集规范 | TraceQL 查询、服务图和跨信号跳转，不存储 Trace |
| Trace 派生指标 | Tempo metrics-generator 从 Span 生成指标 → Prometheus | 由 Trace 数据生成，但最终由 Prometheus 存储 | 服务图、RED 指标和告警 |

需要特别纠正一句常见说法：Prometheus 指标不是“直接送到 Grafana”。Prometheus 负责采集和存储，Grafana 通过数据源查询 Prometheus。Loki 与 Tempo 也分别承担日志和 Trace 的存储、索引或查询职责。

课程执行时遵守以下硬性原则：

1. 指标默认走 Prometheus 原生 Pull 模型，保留 Prometheus Client、Exporter、服务发现、Relabel 与 Targets 等核心能力。
2. 应用日志和 Trace 尽量使用 OpenTelemetry API/SDK、OTLP 与 Alloy。Promtail 已结束生命周期，并从 Loki 3.7.3 起移除；课程只在旧系统迁移说明中提及它。
3. Alloy 是课程默认的 OTel Collector 发行版。通过 Alloy 学习 receiver、processor、exporter、connector、队列、重试和内存保护等标准 Collector 概念。
4. 同一个信号的默认链路只保留一份采集，避免“上游 OTel Collector + Alloy”并行接收相同数据造成重复。
5. `trace_id`、`order_id`、用户 ID 等高基数字段不能成为 Loki 索引标签，也不能成为 Prometheus 标签；日志中应保留为结构化元数据或普通字段。
6. OpenSearch/Data Prepper 不进入本课程的任何章节、场景或 Compose。日志/Trace 检索与后端对比另行开设独立的 [OpenSearch 选修课程](15-OpenSearch独立选修课程.md)，使用仓库现有 `platform/` 环境；两套课程环境不同时运行。

## 二、课程定位与学习成果

### 2.1 适合谁

- 会使用终端、浏览器和 Docker 的开发、测试、运维或平台人员。
- 能看懂基本的 HTTP 请求和 JSON，但不要求提前掌握 PromQL、LogQL、TraceQL。
- 插件实操参加者需要具备基本的 JavaScript/TypeScript；后端插件深化课需要能阅读 Go。
- 培训采用“两人一套环境”，一人操作、一人记录与复核，每半天交换角色。

### 2.2 课程结束后必须能够做到

1. 画清楚业务、采集器、存储后端和 Grafana 之间的数据流，知道每个组件对哪些数据负责。
2. 为一个 HTTP 服务设计低基数指标，配置 Prometheus 抓取，并使用 PromQL 验证实时变化。
3. 使用 OpenTelemetry 自动埋点和手工 Span，让跨服务 Trace 正确传播；让日志包含可关联的 Trace 上下文。
4. 使用 Alloy 接收、处理和导出日志、Trace，并能从自身指标判断队列、拒收、发送失败与积压。
5. 使用 LogQL 和 TraceQL 定位实时故障，完成“指标 → Trace → 日志”和“日志 → Trace → 指标”的双向调查。
6. 在 Grafana 中建立值班首页、服务排障页、可观测管道页和平台治理页，形成可用的运维工作台。
7. 建立 SLI/SLO、录制规则、Grafana Alerting 规则、通知策略、静默与 Runbook 链接。
8. 理解 Panel、Data source、App 三类 Grafana 插件，独立完成一个使用实时 DataFrame 的 Panel 插件。
9. 理解 Grafana Server、Organization、Team、用户、服务账号与资源权限；完成 Keycloak OIDC 登录和角色映射。
10. 明确 Grafana OSS 与 Enterprise/Cloud 的权限边界，不把仪表板隐藏误当成数据隔离。

### 2.3 不把什么伪装成学习成果

- 能打开一个预置 Dashboard，不等于会设计运维工作台。
- 能复制一条 PromQL，不等于理解 Counter、时间窗口和聚合维度。
- 在 Trace 页面看到 Span，不等于理解上下文传播、采样和断链。
- Viewer 看不到某个仪表板，不等于 Viewer 无法直接查询该 Organization 内的数据源。
- 开发模式加载未签名插件，不等于完成了生产签名、兼容性测试和发布治理。

## 三、学制与市场化交付建议

### 3.1 推荐组合

| 交付包 | 时长 | 面向人群 | 能力边界 |
|---|---:|---|---|
| A. 可观测数据与故障调查 | 7 天 / 42 小时 | 开发、运维、测试、SRE | Prometheus、OTel、Alloy、Loki、Tempo 与跨信号排障 |
| B. Grafana 平台、插件与身份治理 | 3 天 / 18 小时 | SRE、平台管理员、平台研发 | 工作台、Alerting、首个 Panel 插件、权限与 OIDC |
| A+B 必修主课 | 10 天 / 60 小时 | 希望完整掌握本课程主线的团队 | 从采集到工作台、插件入门和身份打通 |
| C. Grafana 插件工程深化 | 2 天 / 12 小时 | 需要承担插件研发的前端/Go 工程师 | Data source 后端、App、测试、签名、发布与升级 |
| A+B+C 全量路径 | 12 天 / 72 小时 | 平台建设与插件研发团队 | 满足“充分学习插件开发体系”的完整交付口径 |

不建议把完整需求压缩到两天或五天。五天只能做技术认知和跟随式演示，无法同时保证零基础教学、真实故障调查、工作台建设、插件编码和身份治理。若客户只能安排五天，应明确标注为“入门体验版”，不能承诺独立上手。

### 3.2 必修主课的时间结构

每天净授课 6 小时，建议 09:30—12:30、14:00—17:00，课间休息不计入。10 天共 60 小时：

| 活动 | 每天 | 十天合计 | 占比 |
|---|---:|---:|---:|
| 理论讲解 | 1.5 小时 | 15 小时 | 25.0% |
| 讲师实时示范 | 0.75 小时 | 7.5 小时 | 12.5% |
| 引导式实操 | 1.75 小时 | 17.5 小时 | 29.2% |
| 独立挑战/场景演练 | 1.5 小时 | 15 小时 | 25.0% |
| 验收与复盘 | 0.5 小时 | 5 小时 | 8.3% |

每天都必须从实时业务数据开始，以学员自己生成的证据结束。理论连续讲授不超过 45 分钟。

## 四、目标技术栈与数据架构

### 4.1 技术选型

| 层次 | 组件 | 课程职责 | 说明 |
|---|---|---|---|
| 业务流量 | k6 | 持续请求、突发流量、不同场景参数 | 复用现有 `platform/traffic/traffic.js`，实施时复制到 `platform-lgtm/` |
| 演示业务 | FastAPI 订单前台、库存服务 | 真实上下游调用、错误、延迟、日志与 Trace | 复用现有应用并补充场景控制 |
| 指标埋点 | Prometheus Client / Exporter | 暴露 `/metrics`、Histogram、Exemplar | 默认主链路 |
| 指标采集与存储 | Prometheus | Pull、TSDB、PromQL、规则与告警评估 | Grafana 通过数据源查询它 |
| 应用遥测 | OpenTelemetry SDK | 日志、Trace、Context、Resource、语义约定 | OTLP Metrics 只做对比实验 |
| 采集与处理 | Grafana Alloy | OTLP receiver、批处理、过滤、采样、队列、重试与导出 | 默认替代主线中的上游 Collector |
| 日志后端 | Loki | 接收原生 OTLP 日志、LogQL 与保留 | 不使用高基数索引标签 |
| Trace 后端 | Tempo | OTLP Trace、TraceQL、服务图与 Span Metrics | 课堂使用单体教学部署 |
| 展示与告警 | Grafana | Explore、Dashboard、关联、Alerting、权限与插件 | 不承担三类信号的持久化 |
| 身份提供方 | Keycloak | OIDC、用户组、Claim 与角色映射 | 代表企业统一身份平台 |
| 通知接收 | Webhook Sink/Mailpit | 让学员看到告警通知和恢复通知 | 不依赖外部邮件或 IM |

### 4.2 主链路

```mermaid
flowchart LR
    K["k6 持续实时流量"] --> F["订单前台"]
    F --> I["库存服务"]

    F -->|"/metrics"] P["Prometheus"]
    I -->|"/metrics"] P
    E["Exporter"] -->|"/metrics"] P

    F -->|"OTLP Logs + Traces"] A["Grafana Alloy"]
    I -->|"OTLP Logs + Traces"] A
    A -->|"OTLP Logs"] L["Loki"]
    A -->|"OTLP Traces"] T["Tempo"]
    T -->|"Service Graph / Span Metrics remote write"] P

    O["Alloy / Loki / Tempo / Grafana 自监控指标"] -->|"Prometheus scrape"] P

    P -->|"PromQL"] G["Grafana 运维工作台"]
    L -->|"LogQL"] G
    T -->|"TraceQL"] G

    IDP["Keycloak / 企业 IdP"] -->|"OIDC"] G
    PL["Grafana 插件开发环境"] --> G
```

### 4.3 课堂必须建立的跨信号关联

```mermaid
flowchart LR
    M["Prometheus 指标异常"] -->|"Exemplar trace_id"] T["Tempo Trace"]
    T -->|"Trace to logs"] L["Loki 日志"]
    L -->|"Derived field / trace_id"] T
    T -->|"Trace to metrics"] M
    T -->|"Metrics generator"] SG["Prometheus 中的服务图指标"]
```

关联能否工作取决于统一的数据契约，而不是 Grafana 自动猜测。主课统一使用：

- Resource：`service.name`、`service.namespace`、`service.instance.id`、`deployment.environment.name`。
- Trace 上下文：W3C Trace Context；所有内部 HTTP 调用验证父子 Span 关系。
- 日志字段：`trace_id`、`span_id`、`severity_text`、`severity_number`、`service.name`，业务 ID 仅作为结构化字段。
- 指标标签：`service`、归一化的 `route`、`method`、`status_code`；禁止原始 URL、订单号和用户 ID。
- Exemplar：HTTP 延迟 Histogram 的样本携带 `trace_id`，用于从指标跳到 Trace。

Loki 的 OTLP 映射会把 OTel Resource 属性中的点转换为下划线。例如本课程明确配置 `service.name` → Loki 索引标签 `service_name`；`trace_id`、`span_id`、`order_id` 仍是 Structured Metadata 或普通字段，不是索引标签。默认映射中的 `service.instance.id`、`k8s.pod.name` 也要显式降为 Structured Metadata，避免实例或 Pod 高频变化造成 Stream 基数膨胀。

跨信号关联必须作为可测试配置落地：

- Prometheus Exemplar 的 `trace_id` 映射到固定的 Tempo data source UID。
- Tempo → Loki 把 `service.name` 映射为 `service_name`，并启用 Trace ID 过滤。
- Loki → Tempo 对 Structured Metadata 中的 `trace_id` 使用 Label 类型 Derived Field，不只对日志正文做正则。
- Tempo → 原生业务指标把 `service.name` 映射为 Prometheus 标签 `service`。
- Tempo 数据源的 `serviceMap.datasourceUid` 指向 Prometheus；Tempo、Loki 两侧都要配置，才能形成双向 Trace/Log 跳转。
- Trace to metrics 只是跳转到已有指标的查询模板，不生成指标，也不强制依赖 metrics-generator。

### 4.4 必须落到配置的实现前提

- Prometheus 启用 `--enable-feature=exemplar-storage`。Tempo metrics-generator 和 OTLP Metrics 对比实验要写回本地 Prometheus 时，再启用 `--web.enable-remote-write-receiver`，写入 `/api/v1/write`；该 Receiver 只服务课堂低流量派生指标/对比，不替代常规 Scrape。
- Trace 派生指标基线只启用 Tempo metrics-generator 的 service-graphs/span-metrics，remote write 到 Prometheus。Alloy 的 servicegraph/spanmetrics connector 默认关闭，只做互斥对比，防止生成两份重复或语义不同的序列。
- Prometheus 抓取应用/Exporter，也抓取 Alloy、Loki、Tempo、Grafana 和 Prometheus 自身指标。这里的“抓取 Alloy 自监控”不表示业务指标经过 Alloy。
- Alloy → Loki 采用 `otelcol.exporter.otlphttp`，base endpoint 为 `http://loki:3100/otlp`；Loki 原生 OTLP 日志入口不使用 OTLP/gRPC Exporter。
- Loki 使用 TSDB store、schema v13、24 小时 index period，并启用 `allow_structured_metadata: true`。课堂 24 小时保留还需启用 Compactor retention、配置 `delete_request_store` 并挂载命名卷。
- Tempo 基线只启用 metrics-generator 一处派生指标，课堂采用 `target=all` 和本地命名卷；显式设置 24 小时 block retention。该单体方案是教学部署，不是生产微服务模板。

### 4.5 版本管理策略

课程镜像全部固定到明确的 patch 版本，禁止使用 `latest`。已锁定并经过冒烟与回归验证的版本（2026-08-31，写入 `platform-lgtm/.env`）：Grafana 13.2.0、Prometheus 3.13.2 LTS、Loki 3.7.6、Tempo 3.0.2、Alloy 1.19.2、k6 2.0.0、Keycloak 26.2.0、Mailpit 1.31.0。Prometheus 虽有更新的普通版本，培训选择受长期支持的 3.13 系列以减少课堂漂移。各语言 OTel SDK、自动埋点包和语义约定版本也分别锁定，不能只写一个笼统的“OTel 版本”。**升级任何镜像前必须重跑 `verify-live-data.sh`**。

冒烟验证中实证的锁定版本关键 API 差异（教程命令均按此书写）：

- Tempo 3.0：`/api/v2/search/*` 已移除，Trace 搜索入口是 `/api/search?q=`；OTLP 接收器默认只绑 127.0.0.1，容器间写入必须显式绑 0.0.0.0。
- Prometheus 3.13：`query_range` 不再携带 Exemplar，Exemplar 查询走专属接口 `/api/v1/query_exemplars`（Grafana 11+ 同样经该接口取 Exemplar）。
- Loki 3.7：OTLP 的 `trace_id`/`span_id` 等结构化元数据返回在 `query_range` 结果的 `stream` 对象中（不在 `values` 里）；OTLP 翻译器无条件写入结构化元数据，`otlp_config.resource_attributes.ignore_defaults: true` 必须配置。
- Alloy 1.19：OTel 组件接线用 `output { signals = [...] }` 块语法（`->` 管道语法无效）；connector/processor 的 output 块必填；`otelcol.exporter.debug` 是 experimental 稳定性，需 `--stability.level=experimental`。

## 五、实时演示环境设计

### 5.1 复用与新增

| 资产 | 当前状态 | 下一版处理 |
|---|---|---|
| k6 每秒持续请求 | 已有 | 保留，增加多种可切换负载档位 |
| 订单前台 → 库存服务 | 已有 | 保留，增加请求标记与更多可控故障 |
| Prometheus `/metrics` | 已有 | 保留为默认指标链路 |
| 指标 Exemplar | 已有 | 保留并接入 Tempo 数据源跳转 |
| OTel 日志与 Trace 埋点 | 已有 | 保留，接收端改为 Alloy |
| OTel Metrics | 已有 | 默认关闭，只在“路径对比”实验中单独开启 |
| OpenSearch/Data Prepper | 已有 | 移出本课程，由独立的 OpenSearch 选修课程维护（见 docs/15） |
| Loki、Tempo、Alloy | 缺失 | 新增为默认主线 |
| Grafana Alerting 通知接收器 | 缺失 | 新增本地 Webhook/Mailpit |
| Grafana 用户与 OIDC | 缺失 | 新增 Keycloak 叠加层 |
| Grafana 插件源码与测试 | 缺失 | 新增可运行 Panel，并提供 Data source/App 参考工程 |

### 5.2 建议的 Compose 组织

```text
platform-lgtm/                     # 本课程环境目录（已实施，冒烟验证通过）
├── .env                           # 锁定版本矩阵
├── compose.yaml                   # Prometheus + Alloy + Loki + Tempo + Grafana + 业务 + k6
├── compose.identity.yaml          # Keycloak/OIDC 叠加层
├── compose.plugin-dev.yaml        # 插件开发挂载与开发模式
├── alloy/config.alloy
├── loki/config.yaml
├── tempo/config.yaml
├── keycloak/realm-training.json
├── demo-app/                      # 订单前台 + 库存服务（FastAPI + OTel）
├── traffic/                       # k6 持续流量脚本
├── alert-sink/
├── grafana/                       # provisioning 与 dashboards
├── prometheus/                    # prometheus.yml 与 rules
├── data/                          # 组件运行数据（宿主盘绑定挂载，已 gitignore）
└── scripts/
    ├── start.sh                   # 启动核心栈（含 Team 预建）
    ├── stop.sh                    # 停止但保留数据
    ├── scenario                   # 场景控制器
    └── verify-live-data.sh        # 核心栈实时性自检
```

本课程环境与 OpenSearch 选修课程环境完全分离：现有 `platform/` 目录整体归属 [OpenSearch 选修课程](15-OpenSearch独立选修课程.md)（含 `start.sh`、`check.sh`、`chaos-*.sh`），任何阶段不得删除；本课程环境独立建于 `platform-lgtm/`（已实施）。上述结构和以下命令是实施契约的落地结果，可直接执行。

#### 端口契约

| 组件 | 宿主机端口 | 说明 |
|---|---|---|
| Grafana | `3001` | 课堂统一入口（沿用现有习惯） |
| Prometheus | `9090` | Targets、PromQL、Rules |
| Loki | `3100` | LogQL 查询与原生 OTLP/HTTP 入口 `/otlp` |
| Tempo | `3200` | TraceQL 查询与 OTLP/HTTP 入口 |
| Alloy | `4317` / `4318` | OTLP gRPC / HTTP 接收 |
| 订单前台 / 库存服务 | `8080` / `8081` | 业务 API 与 `/metrics` |
| Keycloak | `8085` | 身份叠加层（compose.identity.yaml） |
| Mailpit | `8025` / `1025` | 告警通知查看 / SMTP |
| Webhook Sink | `9080` | Grafana Alerting 通知接收 |

### 5.3 场景控制契约

环境实施后，所有章节统一通过场景控制器切换状态，避免学员手工修改容器内部文件。统一用法：`./scripts/scenario <场景名>` 切换场景，`./scripts/scenario baseline` 恢复基线；核心栈实时性自检统一执行 `./scripts/verify-live-data.sh`。场景列表与契约如下：

| 场景 | 目标行为 | 用于章节 | 预期可见证据 |
|---|---|---|---|
| `baseline` | 6 RPS、0% 人工失败、20—80 ms 库存延迟 | 每天开场、恢复验收 | 指标、日志、Trace 持续增长且告警正常 |
| `burst` | 30 RPS，持续 5 分钟 | Prometheus、Dashboard、插件 | 请求速率和分位数同步变化 |
| `slow-inventory` | 库存延迟 900—1500 ms | Histogram、Tempo、SLO | P95 上升、慢 Trace 指向库存 Span |
| `error-inventory` | 库存 25% 失败 | SLO、LogQL、TraceQL、告警 | 5xx、错误日志、错误 Span 同时出现 |
| `dependency-down` | 库存服务不可达 | 端到端排障 | 前台 503、客户端 Span 异常、恢复证据 |
| `no-traffic` | 暂停 k6 | No Data 与流量中断告警 | `absent`/低速率告警、无新日志与 Trace |
| `log-storm` | 每个请求额外产生多条调试日志 | Loki、Collector 自监控 | 摄入量、队列和查询量上升 |
| `high-cardinality` | 受控地产生错误标签设计 | 指标与日志治理 | 新 Series/Stream 创建速率异常；整改后停止继续增长 |
| `trace-sampling` | 互斥切换 `head-100`、`head-10`、`tail-errors` | OTel、Tempo | Trace 数量变化但原生请求指标不随之消失 |
| `loki-down` | 暂停 Loki 3 分钟 | Alloy 可靠性 | 发送失败、队列/丢弃、恢复与实际数据缺口 |
| `tempo-down` | 暂停 Tempo 3 分钟 | Alloy 可靠性 | Trace 导出失败和可能缺口，不影响 Prometheus 拉取指标 |
| `role-change` | 修改 Keycloak 组成员 | 身份与权限 | 重新登录后角色变化，越权操作返回 403 |

每次切换场景都写入 Grafana Annotation，并记录 `scenario_id`、开始时间、操作者和预期恢复时间，使学员能把变更与异常对齐。

三个采样 Profile 必须互斥：`head-100` 由应用 AlwaysOn 且 Alloy 不做 Tail Sampling；`head-10` 由 SDK 比例采样且 Alloy 不做 Tail Sampling；`tail-errors` 则要求应用 AlwaysOn/100%，再由 Alloy 完整观察后决策。核心实时性自检始终使用 `head-100`。采样后日志里的 Trace ID 或 Exemplar 可能指向最终未保留的 Trace；从采样 Trace 生成的 RED/服务图也只代表 metrics-generator 收到的 Span，不能替代原生 Prometheus SLI。

### 5.4 实时性验收，而不是“库里有过数据”

不同 Compose 叠加层分开验收，避免第 1 天未启动身份或插件环境就被错误判定为失败。

核心栈每次启动必须同时通过：

1. 最近 60 秒 `demo_http_requests_total` 的速率大于零。
2. Loki 中最新一条业务日志距当前时间不超过 60 秒。
3. Tempo 在最近两分钟能搜索到订单前台 Trace。
4. 从最新日志提取一个 `trace_id`，Tempo 能查询到同一 Trace。
5. Prometheus Exemplar 能跳到 Tempo，Tempo 能跳到 Loki 和 Prometheus。
6. Alloy 没有持续增长的 refused/failed 指标；队列在故障恢复后回落。
7. Grafana 对 Prometheus、Loki、Tempo 三个数据源的实际查询均成功。

身份叠加层另行检查：Keycloak OIDC 登录成功，Viewer 的资源修改操作返回 403。插件叠加层另行检查：插件加载成功，并能收到最近一分钟的实时 DataFrame。

### 5.5 学员机器与课堂组织

- 全课程每组推荐：8 vCPU、24 GB 物理内存、40 GB 可用磁盘；最低 8 vCPU、16 GB 物理内存、30 GB 磁盘。
- 12 GB 只能作为核心栈降级方案，不能同时运行 Keycloak、Node/Playwright 插件测试或 OpenSearch 选修课程环境。
- 每两名学员一套环境；16 人以上建议配置 1 名讲师和 1 名助教。
- OpenSearch 选修课程环境（`platform/`）与本课程环境（`platform-lgtm/`）不同时运行，避免争抢内存。
- 开课前预拉镜像和 Node 依赖；封闭网络环境提供镜像 tar、npm 缓存和校验和。
- Loki/Tempo 课堂保留期固定为 24 小时并通过配置验收，而不是口头建议；课程结束仍提供显式清理，防止持续流量无限占用磁盘。

## 六、十天必修课程总览

| 天 | 主题 | 实时场景 | 当天可验收产物 |
|---:|---|---|---|
| 1 | 可观测心智模型与第一笔请求 | `baseline`、`burst` | 数据流图和单请求证据链 |
| 2 | Prometheus 原生采集与指标设计 | `baseline`、`burst`、`high-cardinality` | 抓取配置、Exporter 与标签预算 |
| 3 | PromQL、Histogram、SLO 与规则 | `slow-inventory`、`error-inventory`、`no-traffic` | 录制规则、SLO 与可行动告警 |
| 4 | OTel SDK、Context、Resource、日志与 Trace | `baseline`、`dependency-down`、`trace-sampling` | 连续 Trace 和关联日志 |
| 5 | Alloy/Collector 管道与可靠性 | `log-storm`、`loki-down`、`tempo-down` | 管道配置与故障边界报告 |
| 6 | Loki、OTLP 日志与 LogQL | `baseline`、`error-inventory`、`log-storm` | 日志查询、面板和日志告警 |
| 7 | Tempo、TraceQL、服务图与三信号关联 | `slow-inventory`、`dependency-down` | Metric → Trace → Log 根因链 |
| 8 | Grafana Explore、运维工作台与 Alerting | `burst`、`error-inventory`、恢复 | 四页工作台、通知和 Runbook |
| 9 | Grafana 插件开发入门到可运行 Panel | `baseline`、`burst`、`no-traffic` | 实时错误预算 Panel 与测试 |
| 10 | 用户、Team、权限、服务账号与 Keycloak OIDC | `role-change` + 综合事故 | 角色矩阵、403 证据和结业报告 |

每天统一执行同一套开收尾：开场切到 `baseline` 并运行核心栈实时性检查；结束前恢复 `baseline`、确认告警恢复、队列回落并提交当天证据。身份和插件日再执行各自叠加层检查。

## 七、逐日课程与实操设计

### 第 1 天：可观测心智模型与第一笔请求

#### 理论知识

- 监控、可观测性、遥测数据、采集器、后端和可视化前端的区别。
- 指标、日志、Trace 的数据模型、成本、保留和适用问题。
- RED、USE 和“四个黄金信号”；从用户影响而不是组件数量开始排障。
- Pull 与 Push：Prometheus 为什么拉指标，OTLP 为什么常推日志和 Trace。
- 时间范围、时区、采集间隔、查询步长和数据延迟。
- “没有数据”与“值为零”是两种不同状态。

#### 讲师实时示范

1. 打开 k6、订单前台和库存服务，确认 `baseline` 流量持续产生。
2. 在 Prometheus 查询最近一分钟请求速率，并切换 `burst` 观察曲线变化。
3. 在 Tempo 搜索一条订单 Trace，指出订单前台、HTTP 客户端和库存服务 Span。
4. 从 Trace 跳到 Loki 日志，再从日志的 `trace_id` 返回 Trace。
5. 停止流量，比较“零值”“无样本”“旧日志”和“无新 Trace”。

#### 学员逐步实操

1. 运行环境自检，记录 Prometheus、Loki、Tempo、Grafana 与 Alloy 状态。
2. 使用每组唯一且不在 k6 产品列表中的 SKU（例如 `TEAM01-BOOK`）手工发起一笔结算请求，记录返回的 `order_id` 和请求时间。
3. 用 PromQL 证明该时段的聚合请求计数或速率在变化；Prometheus 不能单独证明某一笔订单，单请求身份由日志和 Trace 证明。
4. 用 Tempo 时间范围与服务名找到本次 Trace。
5. 检查跨服务父子关系，记录 Trace ID 和最慢 Span。
6. 在 Loki 中定位同一请求的成功日志，确认 Trace ID 一致。
7. 画出“应用 → 采集 → 存储 → Grafana”的两条主链路。
8. 切换 `burst`，说明三类信号中哪些会立即变化、哪些受采样影响。

#### 产物与验收

- 一张由学员绘制的数据流图，组件职责无混淆。
- 一份包含请求、指标、Trace、日志时间戳和 Trace ID 的证据表。
- 能口述：Grafana 不存储这三类信号，Prometheus 指标默认不经过 Alloy。

### 第 2 天：Prometheus 原生采集与指标设计

#### 理论知识

- Prometheus Server、Target、Service Discovery、Scrape、TSDB 与规则评估。
- Exposition Format 与 `/metrics`；Exporter 和应用直埋的边界。
- Counter、Gauge、Histogram、Summary 的选择与常见误用。
- 标签的组合爆炸、时间序列生命周期、稳定路由模板。
- Scrape Relabel 与 Metric Relabel 的执行位置和风险。
- 抓取失败、应用失败与查询失败的区别。

#### 讲师实时示范

1. 从订单前台 `/metrics` 找到 `demo_http_requests_total` 和延迟 Histogram。
2. 在 Targets 中展示健康、抓取时长、最后抓取时间与错误信息。
3. 切换 `burst`，比较 Counter 原值与 `rate(...[1m])`。
4. 展示错误设计：把订单号作为标签会如何增加 Series 数。
5. 接入仓库现有的 Prometheus Health Exporter，解释采集契约。

#### 学员逐步实操

1. 对照应用代码，找出指标名、类型、标签和 Bucket。
2. 调用 `/metrics`，解释 HELP、TYPE、Bucket、Sum、Count。
3. 在 Prometheus Targets 找到两个业务服务并验证最新抓取时间。
4. 查询 `up`、抓取时长和请求速率，切换流量后截图或导出查询证据。
5. 让一个 Target 暂时不可达，区分 `up == 0` 与业务 5xx。
6. 新增或启用一个 Exporter Target，完成配置检查与热加载/重启。
7. 运行 `high-cardinality`，观察新 Series 创建速率并定位危险标签；整改后验证不再继续产生新组合。历史 Series 会保留到失效/保留期结束，干净对比可使用一次性数据卷。
8. 完成“允许标签/禁止标签/最大预估基数”的标签预算表。

#### 产物与验收

- 一段可工作的 scrape 配置和 Target 成功证据。
- 一张指标设计表：名称、类型、单位、标签、Bucket、使用场景。
- 能解释为何 `order_id`、原始 URL、错误消息不能成为 Prometheus 标签。

### 第 3 天：PromQL、Histogram、SLO 与规则

#### 理论知识

- Instant/Range Vector、Selector、Offset、聚合、向量匹配和 Subquery。
- Counter 重启与 `rate`、`irate`、`increase` 的差异。
- Histogram 分位数必须按 `le` 聚合；平均值与 P95 回答不同问题。
- 录制规则的命名、维度保留、计算成本和测试。
- SLI、SLO、错误预算、燃烧率；症状告警优先于根因猜测。
- 两套状态机不能混用：Prometheus 原生规则是 inactive/pending/firing；Grafana-managed 实例是 Normal/Pending/Alerting/Recovering，并另有 No Data/Error 健康状态。
- Prometheus 原生通知需要 Alertmanager。核心课第 3 天只学习规则评估，第 8 天使用 Grafana-managed Alerting 发送通知；若要演示原生通知，另启 Alertmanager 选修 Profile。

#### 核心 PromQL 练习

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
```

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum by (service) (rate(demo_http_requests_total[5m])), 0.001)
```

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (rate(demo_http_request_duration_seconds_bucket[5m]))
)
```

#### 学员逐步实操

1. 从裸 Counter 开始，逐步写出按服务聚合的每秒请求速率。
2. 在 `baseline` 与 `burst` 下验证查询是否符合预期数量级。
3. 写出 5xx 比例，并处理分母为零和无流量状态。
4. 切换 `slow-inventory`，计算各服务 P50/P95/P99 并解释差异。
5. 为 99.9% 可用性定义 SLI、好事件、总事件与错误预算。
6. 在课堂缩短窗口中建立 Prometheus 快速燃烧率规则，注入 `error-inventory`，观察 inactive → pending → firing。
7. 建立流量中断规则，切换 `no-traffic`，区分健康零错误与无请求；本日不把它误写成已发送通知。
8. 恢复 `baseline`，确认规则回到 inactive，并记录发现、触发和恢复时间。

#### 产物与验收

- 三条有注释的录制规则：请求速率、错误比例、P95。
- 一份 SLO 定义卡和至少两条可行动的 Prometheus 告警规则；通知链路在第 8 天接入。
- 所有规则都包含责任人、严重级别、影响、Runbook 和恢复验证方法。

### 第 4 天：OpenTelemetry SDK、Context、日志与 Trace

#### 理论知识

- OTel API、SDK、自动埋点、手工埋点、Exporter 和 Collector 的职责。
- Resource、Instrumentation Scope、Span、Event、Status、Attribute。
- W3C Trace Context、父子关系、异步边界和 Baggage 安全风险。
- Head Sampling、Tail Sampling 与“原生 Prometheus 指标完整、Trace 抽样”的差异；Tail Sampling 前应用端必须 AlwaysOn。
- OTel Logs 的 LogRecord、Resource/Scope/Record Attributes 与 Trace 关联。
- 语义约定的意义；业务属性命名、敏感信息和基数治理。

#### 讲师实时示范

1. 指出 FastAPI/HTTPX 自动埋点产生的服务端和客户端 Span。
2. 展示“检查库存”“创建订单”两个手工 Span 与业务属性。
3. 检查订单前台到库存服务的 `traceparent` 传播和父子关系。
4. 展示同一请求中日志的 Trace ID/Span ID。
5. 互斥对比 `head-100`、`head-10` 与 `tail-errors`：原生请求指标保持，保存的 Trace 数和偏差不同。

#### 学员逐步实操

1. 在代码中定位 OTel Resource、TracerProvider、Span Processor 和 OTLP Exporter。
2. 对一个未手工埋点的业务步骤新增 Span，设置低基数业务属性。
3. 对已知失败设置 Span Status 并记录异常，避免只写错误日志。
4. 发送一笔成功请求，验证跨服务 Trace 连续且 Span 名称可读。
5. 发送 `dependency-down` 请求，验证错误状态、异常事件和 503 日志一致。
6. 检查日志中的 Trace ID，不把订单号和 Trace ID 变成 Loki 索引标签。
7. 依次切换三个互斥采样 Profile，验证 Tail Sampling 时应用端为 AlwaysOn，并解释日志/Exemplar 为什么可能链接到未保留的 Trace。
8. 完成一张“自动埋点保留/手工补充/禁止采集字段”清单。

#### 指标路径对比小实验

本节只用 30 分钟单独打开 OTLP Metrics，观察应用 → Alloy → Prometheus 的推送/转换链路，再关闭。学员需要比较它与 `/metrics` Pull 链路的故障边界、temporality 和重复序列风险。主课程后续仍使用 Prometheus 原生拉取，不同时保留两份同名指标。

#### 产物与验收

- 一条连续的跨服务 Trace，含自动和手工 Span。
- 一条含 Trace ID 的关联日志和一份属性治理清单。
- 能解释为何日志/Trace 走 OTel，而 Prometheus 指标可以不进入 OTel 管道。

### 第 5 天：Grafana Alloy 与 Collector 管道可靠性

#### 理论知识

- Collector 数据面：receiver、processor、exporter、connector 与 extension。
- Alloy 组件图与标准 OTel Collector Pipeline 的对应关系。
- Batch、Memory Limiter、Resource/Attributes、Filter、Transform、Tail Sampling。
- 发送队列、重试、Backpressure、拒收、丢弃和失败重放边界；默认内存队列与有限重试不构成零丢失承诺。
- OTLP gRPC/HTTP、TLS、认证、Secret 和数据脱敏。
- Agent、Gateway、混合部署与水平扩展；有状态 Tail Sampling 的约束。
- 可观测系统必须监控自己：接收、拒绝、失败、队列、CPU、内存和数据新鲜度。

#### 学员逐步实操

1. 从应用 OTLP Endpoint 顺着 Alloy 配置画出日志和 Trace 的组件图。
2. 验证日志只导向 Loki、Trace 只导向 Tempo，Prometheus 指标不依赖该路径。
3. 增加 Resource 属性与敏感字段删除处理，重载并验证结果。
4. 切换 `log-storm`，观察 accepted、sent、failed、refused 和队列指标。
5. 执行 `loki-down`，按实测 outgoing batch rate × 180 秒核对队列容量，记录错误、积压、拒绝、丢弃和数据缺口。
6. 故障期间验证 Prometheus 仍能直接抓取业务指标。
7. 恢复 Loki，确认队列回落、最新日志时间恢复，并检查缺口或重复；不得预设三分钟故障一定完整回放。
8. 对 Tempo 重复同样实验，比较日志与 Trace 管道表现。
9. 修改一个错误 Endpoint，学会从 Alloy UI、日志和自身指标定位问题。
10. 给出生产 Agent/Gateway 拓扑与容量、HA、限流建议。

#### 产物与验收

- 一份经过配置检查的 Alloy 主线配置。
- 一份故障时间线：故障开始、首次失败、最大积压、丢弃、恢复和数据缺口；若 Alloy 重启导致内存队列丢失，应如实记录。
- 能明确回答“Loki/Tempo 故障为什么不应该让 Prometheus 指标一起消失”。

### 第 6 天：Loki、原生 OTLP 日志与 LogQL

#### 理论知识

- Loki 的 Stream、Label、Chunk、Index、Structured Metadata 与保留策略。
- OTel Resource/Scope/LogRecord 属性如何映射到 Loki。
- 为什么低基数 Resource 可以做标签，而 Trace ID、订单号和用户 ID 必须留在结构化元数据。
- LogQL 的 Stream Selector、行过滤、Parser、Label Filter、Unwrap 和 Metric Query。
- 摄入成本、查询范围、日志级别、采样、脱敏和审计。
- 日志告警的适用场景，以及为什么不能用日志代替所有指标。

#### 学员逐步实操

1. 在 Explore 选择 Loki，限定最近 5 分钟和 `service_name` 查询实时日志。
2. 按严重级别筛选错误日志，观察 `error-inventory` 前后速率变化。
3. 展开一条 OTel 日志，区分索引标签、结构化元数据与正文。
4. 用 Trace ID 筛选同一请求的日志，但不把 Trace ID 加入索引标签。
5. 从错误日志中提取字段并按服务聚合每分钟错误数量。
6. 切换 `log-storm`，比较无时间范围约束和窄范围查询的代价。
7. 建立“错误日志率”面板和一条持续错误日志告警。
8. 从 Loki 日志行点击链接跳到 Tempo Trace。
9. 审核标签基数，删除危险标签并验证不再继续创建新的高基数 Stream。历史 Stream 在查询窗口或保留期内仍会存在，干净对比可使用一次性 Loki 数据卷。

#### 产物与验收

- 至少五条有用途说明的 LogQL：实时日志、错误筛选、Trace ID、错误速率、字段聚合。
- 一张日志摄入与查询面板、一条日志告警和标签治理清单。
- 能从最新错误日志在两次点击内到达对应 Trace。

### 第 7 天：Tempo、TraceQL、服务图与三信号关联

#### 理论知识

- Trace/Span 数据模型、Span Kind、Status、Event、Link 与关键路径。
- TraceQL 的 Resource、Span、Intrinsic 属性、组合条件和结构化查询。
- Head/Tail Sampling、错误优先与慢请求优先策略。
- Tempo 单体与分布式部署的职责差异；课程单体部署不等于生产模板。
- Metrics-generator 如何从收到的 Trace 生成服务图/Span Metrics，Prometheus 如何存储它们；采样导致的少计或偏差使其不能取代原生 SLI。
- Exemplar、Trace to logs、Trace to metrics 与 Loki Derived Fields。

#### 学员逐步实操

1. 在 Tempo 按服务搜索最近 Trace，识别客户端/服务端 Span。
2. 切换 `slow-inventory`，使用 TraceQL 查找慢 Trace 并定位最长 Span。
3. 切换 `dependency-down`，搜索错误 Trace，核对异常事件和 Span Status。
4. 打开服务图，验证订单前台 → 库存服务边的 Rate、Error、Duration。
5. 从 Prometheus 延迟面板的 Exemplar 跳到 Tempo。
6. 从该 Trace 跳到 Loki，找出失败前后的同一请求日志。
7. 再从 Trace 跳回 Prometheus 对应服务指标，核对时间窗口。
8. 从一条 Loki 错误日志反向跳到 Trace，完成闭环。
9. 设计错误优先的 Tail Sampling 策略，说明它对成本与证据完整性的影响。

#### 产物与验收

- 一份至少包含指标图、Trace ID、关键 Span、日志证据和根因的调查记录。
- 服务图和 Span Metrics 可用，且能解释它们为何仍存储在 Prometheus。
- 在 15 分钟内完成 Metric → Trace → Log → 根因 → 恢复验证。

### 第 8 天：Grafana Explore、运维工作台与 Alerting

#### 理论知识

- Explore 适合临时调查，Dashboard 适合稳定心智模型和持续值班。
- Query、Transformation、Panel、Variable、Data Link、Annotation 的职责。
- Dashboard-as-code、Provisioning、版本评审、UID 与跨环境发布。
- Grafana-managed Alerting 的 Normal/Pending/Alerting/Recovering、No Data/Error，以及 Rule、Evaluation Group、Contact Point、Notification Policy、Silence/Mute Timing。
- 监控症状、容量和观测管道自身；避免“一个面板对应一个组件”的堆砌。
- Runbook 必须包含验证、止损、升级、恢复和复盘入口。

#### 四页运维工作台

| 页面 | 必须回答的问题 | 最少内容 |
|---|---|---|
| 值班首页 | 现在是否影响用户、影响多大、谁在处理 | SLO、流量、错误、延迟、当前告警、最近变更 |
| 服务排障页 | 哪个服务、哪类请求、什么根因 | RED、Top Route、错误日志、慢/错 Trace、服务依赖 |
| 观测管道页 | 数据是否还在持续进入、哪里积压 | Prometheus Scrape、Alloy 接收/失败/队列、Loki/Tempo 摄入与新鲜度 |
| 平台治理页 | 成本、基数和查询风险是否失控 | Active Series、Loki Stream、摄入量、查询耗时、磁盘/保留 |

#### 学员逐步实操

1. 导入讲师提供的四页骨架，检查统一变量：环境、服务、实例。
2. 复用第 3、6、7 天已经完成的指标、日志和 Trace 面板，不在当天从零重做。
3. 每组重点完善一页：值班首页、服务排障、观测管道或平台治理。
4. 配置必要的 Data Link、跨信号关联、Annotation 和数据新鲜度。
5. 四组互换评审后，由全班共同组装成完整工作台。
6. 建立错误率告警，发送到本地 Webhook/Mailpit。
7. 执行 `error-inventory`，记录检测、通知、确认与恢复时间。
8. 打开 Runbook，按步骤止损并恢复 `baseline`。
9. 导出/提交 Dashboard 与 Alerting Provisioning 文件，接受最终评审。

#### 产物与验收

- 四页可运行工作台，而不是静态截图。
- 告警通知与恢复通知各一份，包含可点击的 Dashboard 和 Runbook。
- 任意组员能从值班首页在 10 分钟内到达根因证据。

### 第 9 天：Grafana 插件开发——从类型选择到实时 Panel

#### 理论知识

- 三类插件：Panel 用于新可视化，Data source 用于连接新数据源，App 用于完整工作流和页面。
- Backend 是 Data source/App 的可选 Go 组件，不是第四种插件类型；它由 Grafana 作为独立子进程启动，通过 gRPC 通信，并且仍需要前端组件。
- `plugin.json`、`src/module.ts`、React、TypeScript、Grafana Packages 与兼容范围。
- Grafana DataFrame、Field、Value、Labels、多个 Frame、No Data 与刷新更新。普通 Prometheus Panel 是按 Dashboard 刷新周期获得新 DataFrame，只有使用 Grafana Live/Streaming API 才称为流式更新。
- Panel Option、Field Config、Theme、可访问性和响应式尺寸。
- Data proxy、Data source/App 配置中的 `jsonData`、`secureJsonData`，以及浏览器中不能保存 Secret 的原因。Panel 没有安全的 Secret 存储通道。
- 单元测试、端到端测试、签名、版本兼容、打包、发布和回滚。

#### 必做插件：错误预算燃烧率 Panel

插件不能直接写死 Prometheus URL。Dashboard 查询 Prometheus 后，Grafana 把实时 DataFrame 传给 Panel；Panel 负责验证输入、计算显示状态和渲染。

#### 学员逐步实操

1. 使用官方 `create-plugin` 脚手架生成 Panel 项目并检查目录结构。
2. 将插件开发 Compose 叠加层接入课堂 Grafana，只在开发环境允许指定的未签名插件。
3. 定义输入契约：当前燃烧率、短窗口燃烧率、长窗口燃烧率和 SLO 名称。
4. 从 `PanelProps` 读取 DataFrame，不依赖字段固定顺序。
5. 实现正常、预警、严重、No Data、查询错误五种状态。
6. 增加阈值、单位、标题和 Runbook URL 等 Panel Options。
7. 切换 `baseline`、`burst`、`error-inventory`、`no-traffic` 验证实时变化。
8. 编写纯函数单元测试，覆盖空 Frame、NaN、多个 Frame 和阈值边界。
9. 使用 Playwright 验证插件加载、编辑选项和实时渲染。
10. 构建 `dist`，检查签名要求、依赖许可和生产发布清单。

#### 参考演示，不要求零基础学员当天独立完成

- Data source 前端插件通过 Grafana Data Proxy 访问第三方 HTTP API。
- Go Backend 的 `QueryData`、`CheckHealth`、`CallResource`、指标与 Streaming。
- App 插件使用自定义页面、Scenes、UI Extension 和内置 Dashboard 形成业务运维入口。

#### 产物与验收

- 一个能随实时流量变化的 Panel 插件及 README。
- 单元测试和端到端测试通过；No Data 与查询错误不伪装为健康。
- 未签名插件开关只存在于 `compose.plugin-dev.yaml`，不进入默认/生产配置。

### 第 10 天：Grafana 用户、权限、服务账号与第三方身份打通

#### 理论知识

- Grafana Server Admin、Organization、Org Role、Team、Folder/Dashboard Permission 的层级。
- Admin、Editor、Viewer、None 的基本含义；Server Admin 不等于 Organization Admin。
- 人员身份使用 OIDC，自动化调用使用 Service Account，不共享管理员口令。
- OAuth2/OIDC：Authorization Code、ID Token、Access Token、UserInfo、Claim、Session 与登出。
- JIT 用户创建、角色同步、严格映射、禁用用户和本地 break-glass 管理员。
- Grafana OSS 的 Folder/Dashboard 权限不是数据源隔离；默认情况下 Organization 用户可直接查询其中的数据源。
- Enterprise/Cloud 的细粒度 RBAC、Data source permissions、SAML/Team Sync 等能力边界。

#### Keycloak 基础角色实验

| Keycloak 组 Claim | Grafana Org Role | OSS 中的 Team 处理 | 预期行为 |
|---|---|---|---|
| `platform-admin` | Admin | 课前预建，管理员/API 加入“平台管理员”Team | 管理数据源、用户组、文件夹和告警配置 |
| `sre-editor` | Editor | 可加入“SRE”Team，但 Team 不能缩小 Editor 已有的 Organization 级权限 | 体验 Organization 范围的编辑能力，不声称只限本团队 |
| `business-viewer` | Viewer | 可加入“业务只读”Team，但仍可查看 Organization 中基础角色允许的资源 | 体验 Organization 范围的只读能力，不得保存或删除资源 |

Org Role 是权限下限，较低的 Folder ACL 不能撤销 Editor/Viewer 已经拥有的更宽权限。因此课程另设一组真正用于资源边界验证的账号：OIDC 映射 Org Role `None`，管理员/API 把账号加入预建 Team，再只给该 Team 指定 Folder 的 Edit 或 View 权限。这样才能稳定验证“本团队文件夹 200、其他文件夹 403”。这仍不是数据源隔离。

课程只把受控的 Keycloak 组 Claim 映射为 Org Role。Grafana OSS Generic OAuth 不自动把外部组同步为 Grafana Team，Team 由课前 Provisioning、管理员或 API 维护；自动 Team Sync 只作为 Enterprise/Cloud 能力说明。保留一个只用于 IdP 故障的本地 break-glass 管理员，并对其使用进行审计。

OIDC 配置必须通过以下安全验收：

- Redirect URI 精确为 Grafana `root_url` 加 `/login/generic_oauth`，Scope 至少包含 `openid profile email`。
- `role_attribute_strict=true`，未知组不能用表达式兜底成 Viewer；未匹配授权组的用户登录应被拒绝。
- `allow_assign_grafana_admin=false`，外部 Claim 不得授予 Grafana Server Admin。
- 启用 ID Token 校验，并使用 Keycloak Discovery 暴露的 JWKS 地址配置 `jwk_set_url`；具体参数随锁定版本回归。
- 是否启用 Refresh Token 必须有明确选择，禁用用户、角色变化和既有会话的验收与该选择一致。

#### 学员逐步实操

1. 在 Keycloak 检查 Realm、Grafana Client、Redirect URI、组和测试用户。
2. 使用三个基础角色账号登录，记录 Grafana JIT 创建的用户和同步的 Org Role；确认 Team 成员不是由 OSS OAuth 自动同步。
3. 使用两名 Org Role 为 `None` 的隔离账号，由管理员/API 加入 SRE/业务 Team，并为指定 Folder 分别授予 Edit/View。
4. 使用 API 或 UI 执行同一操作，保存成功的 200 与拒绝的 403 证据。
5. 在 Keycloak 把一个 Viewer 移入 Editor 组，退出并重新登录，验证角色同步。
6. 禁用一个用户并验证新会话被拒绝；讨论已有会话和 Token 生命周期。
7. 创建一个基本角色为 `None` 的 Service Account，只给指定 Folder/Dashboard View 权限，通过 Grafana HTTP API 读取其 Dashboard JSON。若还要查询数据源，说明 OSS 无法只授予某一个数据源，需扩大基础权限或使用 Enterprise/Cloud Data source permissions/RBAC。
8. 撤销 Token，证明调用失败；不得把 Token 写进仓库。
9. 验证 Viewer 即使看不到某 Dashboard，在 OSS 中仍可能直接查询 Organization 数据源。
10. 给出企业现状到 OIDC/LDAP/SAML 的迁移设计和回退方案。

#### 综合结业事故

讲师随机组合 `burst`、`slow-inventory`、`error-inventory`、`loki-down` 或角色变更。小组必须在 45 分钟内完成：

1. 判断用户影响与数据是否可信。
2. 使用工作台形成指标、Trace、日志证据链。
3. 区分业务故障和观测管道故障。
4. 执行止损、恢复和回归验证。
5. 由正确角色更新事件状态；Viewer 越权操作必须失败。
6. 提交结论、时间线、根因、行动项和未确定事项。

#### 产物与验收

- 用户/组/角色/资源权限矩阵、OIDC 数据流图和 200/403 证据。
- 一个可撤销的最小权限 Service Account 使用记录。
- 一份完整事故报告，并通过现场答辩。

## 八、两天 Grafana 插件工程深化选修

如果团队的目标包含“独立开发生产级 Data source/App 插件”，第 9 天远远不够，应增加以下 12 小时。

### 第 11 天：Data source 插件与 Go Backend

- Query/Config Editor、Query Model、DataFrame 返回与 Variable 支持。
- Grafana Data Proxy 与 Backend 的选择标准。
- `jsonData` 与 `secureJsonData`；Secret 永不回传浏览器。
- Go SDK、实例管理、`QueryData`、`CheckHealth`、`CallResource`。
- Alerting 兼容、缓存、超时、取消、并发、错误语义和自身指标；自研数据源要参与 Grafana Alerting，通常需要 Backend `QueryData`。
- 实操：为课堂“库存健康 API”开发 Data source，实时查询健康与库存数据。
- 验收：Dashboard、Explore、变量和 Alerting 均可使用；凭据不出现在浏览器网络响应和日志。

### 第 12 天：App 插件、测试、签名与发布治理

- App Page、导航、Scenes、UI Extension、内置 Panel/Data source/Dashboard。
- 实操：建立“业务运维入口”App，嵌入服务概览、事件入口和 Runbook。
- 单元、E2E、兼容矩阵、签名、`MANIFEST.txt`、SBOM、依赖许可和漏洞检查。
- 私有插件、社区插件、商业插件与 Grafana Catalog 的发布边界。
- 灰度、回滚、Grafana 升级兼容、插件停用和数据迁移。
- 验收：形成可安装包、发布分类决策、签名命令/`MANIFEST.txt` 验证、升级回归报告和回滚演示。有统一 Grafana Cloud 签名账户、`plugins:write` Access Policy Token 和固定 `rootUrls` 时才做真实 Private signing；否则不承诺每位学员完成真实签名。

插件发布边界必须单独验收：

| 类型/渠道 | 适用范围 | 关键限制 |
|---|---|---|
| Private | 自己控制的 self-hosted Grafana | 免费签名，绑定 `rootUrls`；不进 Catalog、不能用于 Grafana Cloud，也不作为面向多客户的商业交付方式 |
| Community | 非商业、开放技术的公共插件 | 免费，评审进入 Catalog 后可供 Grafana Cloud 使用 |
| Commercial | 与商业产品/服务关联的公共插件 | 需要 Commercial Plugin Subscription，评审进入 Catalog 后可供 Cloud 使用；该订阅不等于 Grafana Enterprise 许可证 |
| Grafana / Enterprise | Grafana Labs 自有类别 | 只能由 Grafana Labs 签发 |
| Marketplace | 商业分发渠道 | 还需要 Marketplace Partner Agreement |

Grafana Cloud 只能安装 Catalog 中可用的插件，不能上传 Private、自定义或手工安装包。

## 九、Grafana 权限与身份能力边界

| 能力 | Grafana OSS | 自托管 Enterprise | Grafana Cloud | 课程处理 |
|---|---|---|---|---|
| Admin/Editor/Viewer 基础角色 | 支持 | 支持 | 支持 | 必做实操 |
| User、Team | 支持 | 支持 | 支持 | 必做实操 |
| 多 Grafana Organization | 支持 | 支持 | 不采用自托管 Grafana Organization 模型 | 仅自托管实验 |
| Folder/Dashboard Permission | 支持 | 支持 | 支持 | 必做实操 |
| Generic OAuth/OIDC | 支持 | 支持 | 支持，但受 Cloud 方案与配置入口约束 | 自托管 Keycloak 必做 |
| LDAP 基础集成 | 支持 | 支持并有增强能力 | 不适用自托管 LDAP 配置 | 架构对比，不与 OIDC 同时做主线 |
| Service Account | 支持 | 支持 | 支持 | 必做实操 |
| Data source permissions | 不支持 | 支持 | 支持 | 无许可证时只做架构说明 |
| 细粒度 RBAC | 不支持 | 支持 | 支持 | 无许可证时只做权限模型与配置阅读 |
| SAML | 不支持 | 支持 | 支持 | 企业身份选型对比 |
| Team Sync/增强目录同步 | 不支持 | 支持 | 支持 | 企业功能说明 |

Grafana Cloud 的 Cloud Organization、Stack 与自托管 Grafana Organization 不是同一层概念，Cloud 客户也不拥有自托管意义上的 Server Admin；课程不会把这些层级混用。自托管 Enterprise 功能必须购买并激活许可证，仅换用 Enterprise 镜像不会自动获得授权；Cloud 权益则以采购方案和当期官方文档为准。

关键安全结论：Grafana OSS 默认允许 Organization 中的用户直接查询该 Organization 的数据源，即使数据源没有出现在他能看到的 Dashboard 中。因此：

- 变量隐藏、Folder 权限和 Dashboard 权限不能承担租户数据隔离。
- 需要强隔离时，应使用 Enterprise/Cloud Data source permissions，或从架构上拆分 Organization/Grafana 实例、数据源凭据和后端租户。
- Loki/Tempo 多租户需要可信网关注入租户身份并由后端强制，不能信任浏览器传来的任意租户 Header。
- 插件中的后端授权必须再次校验身份与范围，不能只根据前端是否显示按钮判断。

## 十、考核、评分与通过标准

### 10.1 评分组成

| 项目 | 分值 | 主要证据 |
|---|---:|---|
| 数据流与实时证据 | 10 | 架构图、请求时间、最新数据证明 |
| Prometheus 指标与 PromQL | 15 | 指标设计、查询、录制/告警规则 |
| OTel 与 Alloy | 15 | 连续 Trace、关联日志、管道故障报告 |
| Loki 与 Tempo | 15 | LogQL、TraceQL、服务图和关联跳转 |
| Grafana 运维工作台 | 20 | 四页工作台、变量、关联、实时可用性 |
| 告警与事故处置 | 10 | 通知、Runbook、时间线、恢复验证 |
| Grafana Panel 插件 | 8 | 实时 DataFrame、异常状态、测试 |
| 权限与 OIDC | 7 | 角色矩阵、403、Service Account 撤销 |
| 合计 | 100 |  |

### 10.2 通过标准

- 总分达到 70 分；85 分以上为优秀。
- 以下任一项失败均不能通过，即使总分达到 70：
  - 无法证明数据是最近产生的；
  - 把 Trace ID、订单号或用户 ID 设计为 Prometheus/Loki 索引标签；
  - 无法完成日志与 Trace 的同一请求关联；
  - No Data 被显示为“健康”；
  - Viewer 能成功执行应被拒绝的资源修改；
  - 故障恢复后没有进行回归验证。

### 10.3 个人与小组责任

- 架构图、工作台和综合事故可以小组提交。
- PromQL、LogQL、TraceQL、插件代码阅读和权限验证必须个人抽查。
- 每天最后 30 分钟进行随机口述和环境验收，不以截图数量代替理解。

## 十一、面向当前仓库的实施路线

**实施状态（2026-08-31）**：以下路线已全部实施完成。P0–P3、P5 于 2026-08-31 落地并通过冒烟验证——`verify-live-data.sh` 7/7 通过，含 stop/start 全周期回归与场景基线回归（baseline 6 RPS / 0% 失败 / p50 20–80ms）；P4 按下方改写后的契约交付开发叠加层与目录占位，插件源码工程由教程 09/12 课堂现场生成。实施中做出两项课堂适配（均已写入相应配置注释）：组件运行数据改宿主盘绑定挂载（`platform-lgtm/data/`，已 gitignore，规避 Docker Desktop VM 盘被镜像挤占）；Loki 关闭 WAL 磁盘满节流（课堂数据 24 小时保留、随时可再生，宿主盘与 VM 盘本身长期高水位与该节流的“全局磁盘”测量口径冲突，生产环境务必保留默认值，详见[附录 B 故障排查表](教程/附录B-故障排查决策树与术语表.md)）。以下各节保留原实施顺序与验收要点，作为环境维护时的回归依据。

### P0：冻结设计与数据契约

- 确认指标主链路为 Prometheus Pull，日志/Trace 主链路为 OTel → Alloy。
- 固定 Resource、日志字段、指标标签、Exemplar 和场景名称。
- 将当前库存服务基线人工失败率从 3% 调整为 0%，另设“稀疏错误”场景；否则 99.9% SLO 会在健康基线持续燃烧。
- 建立 `.env.training`、版本矩阵和课程镜像清单。

### P1：构建 Grafana 原生核心栈

- 新增 Alloy、Loki、Tempo 配置和 Grafana 数据源 Provisioning。
- 默认关闭应用 OTel Metrics Exporter，保留 `/metrics`；对比实验按开关单独启用。
- 为 Prometheus 启用 Exemplar 存储和课堂 remote-write Receiver，并抓取整套观测栈的自身指标。
- 配置 Alloy 通过 OTLP/HTTP 写入 Loki 原生 `/otlp` Endpoint；设置 TSDB schema v13、Structured Metadata、低基数标签映射和 24 小时 Compactor Retention。
- 配置 Tempo `target=all`、24 小时 block retention、metrics-generator、Prometheus remote write 和服务图；Alloy 派生指标 Connector 默认关闭。
- 为 Alloy Exporter 队列按实测批次率计算三分钟容量；未启用稳定持久队列时明确重启/溢出会产生数据缺口。
- 现有 OpenSearch/Data Prepper 文件整体归属 OpenSearch 独立选修课程（docs/15），不再出现在本课程目录。

### P2：关联、工作台、告警和场景控制

- 配置 Prometheus Exemplar → Tempo、Tempo → Loki/Prometheus、Loki → Tempo。
- 实现四页工作台、Grafana-managed Alerting、Webhook/Mailpit 和 Runbook；Prometheus 原生通知如需教学则使用独立 Alertmanager Profile。
- 实现场景控制器、Annotation 和最近数据自检。
- 为 `baseline`、慢、错、无流量、后端中断编写自动恢复与验收。

### P3：身份与权限实验

- 新增 Keycloak Realm 导入、测试用户/组和 Grafana Generic OAuth 配置。
- Provision Organization、手工/API Team、`None` 基础角色、Folder 权限和最小权限 Service Account 实验。
- 验收严格角色映射、JWKS/ID Token 校验、未知组拒绝、Refresh Token 选择和 Server Admin 禁止映射。
- 编写 200/403 自动验收，保留 break-glass 流程。
- 把 Enterprise-only 内容单独标记，不让 OSS 学员执行不存在的菜单。

### P4：插件工程

**已交付（2026-08-31）**：`platform-lgtm/compose.plugin-dev.yaml` 开发叠加层（`GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS` 只允许存在于该叠加层，绝不进入默认 `compose.yaml`）；Node 22 工具链版本核验；`extensions/grafana-ops-panel/` 空目录占位与中文 README（占位保证挂载源存在且归学员用户所有——若由 Docker 代为创建，目录归属 root，学员的 `npm run build` 会写入失败）。**不预建插件源码**：源码工程由教程 09 步骤 1 用 `npx @grafana/create-plugin@latest` 课堂现场脚手架生成，Data source/App 参考工程在教程 12（两天深化课）现场生成，避免与学员路径冲突。环境侧仅保证：叠加层可正常拉起 Grafana（挂载空 dist 占位）、开关生效、宿主端口与核心栈不冲突。

### P5：逐步操作手册

每一天再拆为独立中文手册，统一使用以下模板：

1. 场景故事与本节目标。
2. 不超过两页的必要理论。
3. 开始前状态与实时数据检查。
4. 逐步命令、页面路径、预期结果和“看不到时怎么办”。
5. 独立挑战，不直接给答案。
6. 恢复步骤和环境清理。
7. 提交物、验收命令、评分点和参考答案。

## 十二、培训资料的全中文标准

“全中文”指面向学员的讲义、操作说明、场景卡、图示、作业、错误排查、答案和评分标准全部用中文编写。产品名称、代码标识符、协议名和查询语言保留官方英文，首次出现时给出中文解释，避免错误翻译。

每个章节必须包含：

- 中文概念解释和一张数据流/状态图。
- 可复制的命令或查询，逐行说明输入和预期输出。
- 实时场景，不使用预制截图代替操作。
- “为什么这样做”“常见错误”“排查顺序”“恢复方法”。
- 学员提交物和机器可验证的验收标准。
- 中文术语表：例如时间序列、基数、上下文传播、采样、错误预算、结构化元数据。

官方英文文档可以作为讲师备查和版本依据，但不能要求初学者依赖英文页面才能完成课堂步骤。

## 十三、讲师课前检查清单

### 开课前两周

- 固定所有镜像和 npm/go 依赖版本，完成许可证和漏洞检查。
- 在 Windows、macOS、x86_64/arm64 中选择实际授课组合回归。
- 从全新机器验证启动、停止、重启和数据清理。
- 逐一执行 12 个场景，确认都能自动恢复。
- 验证所有 Dashboard、Alert、关联、OIDC 和插件测试。

### 开课前一天

- 预拉镜像和依赖，准备离线包与 SHA256 校验值。
- 将所有环境切到 `baseline`，清理过期告警和异常场景。
- 创建学员账号，逐一登录 Viewer、Editor、Admin。
- 运行实时性自检，不接受“历史上有数据”作为通过。
- 准备备用环境和一份已知正常的 Provisioning 快照。

### 每天开课前

- 验证过去 60 秒有请求、日志和 Trace。
- 验证跨信号跳转与时区。
- 验证当天场景的注入、恢复和 Annotation。
- 重置当日练习账号和权限，不复用前一天的管理员 Token。

## 十四、风险与防误导说明

1. **双指标重复**：现有应用同时暴露 Prometheus 指标并发送 OTel Metrics。下一版核心环境默认关闭后者，只在隔离对比实验中开启。
2. **健康基线不健康**：现有库存服务默认 3% 失败，与 99.9% SLO 冲突。必须把人工基线失败改为 0 或极低值。
3. **Loki 高基数**：Trace ID、订单号、用户 ID 留在 Structured Metadata；`service.instance.id`、`k8s.pod.name` 也从默认索引标签降级。历史 Stream 不会在改配置后立即消失。
4. **Trace 采样误解**：采样后看不到某条 Trace，不代表请求没有发生；原生 Prometheus 请求指标仍应完整。采样 Trace 派生指标存在少计或偏差。
5. **管道共同故障域**：不要让日志/Trace 后端故障拖垮 Prometheus Pull 路径。
6. **Grafana 权限误解**：Folder/Dashboard 权限不是 Data source 权限；OSS 版必须明确这一点。
7. **OAuth 角色升级**：只信任受控 Claim，启用严格映射，不把用户可修改字段映射为管理员。
8. **插件 Secret 泄露**：Secret 使用 `secureJsonData` 或 Backend；Panel/浏览器代码不能持有生产密钥。
9. **未签名插件**：允许未签名插件只用于开发叠加层，不进入默认环境或生产建议。
10. **版本漂移**：所有查询、Dashboard 和插件必须随锁定版本回归，开课当天不追 `latest`。
11. **资源竞争**：本课程环境（`platform-lgtm/`）与 OpenSearch 选修课程环境（`platform/`）互斥运行，避免学员机器内存不足。
12. **数据无限增长**：实时流量长时间运行时，Loki 必须启用 Compactor Retention，Tempo 必须显式设置 block retention，并配置容量告警和显式清理。
13. **队列不等于零丢失**：Alloy 内存队列溢出、进程重启或重试超时都会产生缺口；课堂按实测批次率验收，不承诺三分钟后一定完整回放。
14. **告警引擎混用**：Prometheus 规则与 Grafana-managed Alerting 的状态和通知链路不同，讲义、截图和验收必须注明使用哪一个引擎。

## 十五、官方资料依据

以下资料用于讲师备课和版本核对，学员的操作内容仍由本课程提供中文说明：

- [Grafana Alloy 如何工作](https://grafana.com/docs/alloy/latest/introduction/how-alloy-works/)
- [Grafana 推荐的 OpenTelemetry Collector/Alloy 方案](https://grafana.com/docs/opentelemetry/collector/)
- [Alloy 组件选择：已有 Prometheus 指标无需改走 otelcol](https://grafana.com/docs/alloy/latest/collect/choose-component/)
- [Alloy OTLP/HTTP Exporter 的队列与重试](https://grafana.com/docs/alloy/latest/reference/components/otelcol/otelcol.exporter.otlphttp/)
- [Loki 原生 OTLP 接口与旧 Loki Exporter 的区别](https://grafana.com/docs/loki/latest/send-data/otel/native_otlp_vs_loki_exporter/)
- [Loki OTel 日志与属性映射](https://grafana.com/docs/loki/latest/send-data/otel/)
- [Loki Retention 配置](https://grafana.com/docs/loki/latest/operations/storage/retention/)
- [Tempo 安装与部署](https://grafana.com/docs/tempo/latest/set-up-for-tracing/setup-tempo/)
- [Tempo 本地部署与资源建议](https://grafana.com/docs/tempo/latest/set-up-for-tracing/setup-tempo/deploy/locally/linux/)
- [Tempo Metrics-generator](https://grafana.com/docs/tempo/latest/metrics-from-traces/metrics-generator/)
- [Grafana Service Graph](https://grafana.com/docs/grafana/latest/datasources/tempo/service-graph/)
- [Tempo Trace to logs 配置](https://grafana.com/docs/grafana/latest/datasources/tempo/configure-tempo-data-source/configure-trace-to-logs/)
- [Tempo Trace to metrics 配置](https://grafana.com/docs/grafana/latest/datasources/tempo/configure-tempo-data-source/configure-trace-to-metrics/)
- [Grafana Prometheus 数据源与 Exemplar](https://grafana.com/docs/grafana/latest/datasources/prometheus/configure/)
- [Prometheus Feature Flags](https://prometheus.io/docs/prometheus/latest/feature_flags/)
- [Prometheus Alerting Rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)
- [Grafana Alerting 基础](https://grafana.com/docs/grafana/latest/alerting/fundamentals/)
- [Grafana-managed Alert State 与 Health](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rule-evaluation/alert-rule-state-and-health/)
- [OpenTelemetry Context Propagation](https://opentelemetry.io/docs/concepts/context-propagation/)
- [OpenTelemetry Collector Components](https://opentelemetry.io/docs/collector/components/)
- [OpenTelemetry Semantic Conventions](https://opentelemetry.io/docs/specs/semconv/)
- [Grafana 三类插件与使用边界](https://grafana.com/developers/plugin-tools/key-concepts/plugin-types-usage)
- [Grafana Backend 插件系统](https://grafana.com/developers/plugin-tools/key-concepts/backend-plugins)
- [Grafana 插件签名](https://grafana.com/developers/plugin-tools/publish-a-plugin/sign-a-plugin)
- [Grafana 插件政策与发布分类](https://grafana.com/legal/plugins/)
- [Grafana Cloud 插件限制](https://grafana.com/docs/grafana-cloud/learn-and-build/get-started/learn/find-and-use-plugins/)
- [Grafana Roles and Permissions](https://grafana.com/docs/grafana/latest/administration/roles-and-permissions/)
- [Grafana Generic OAuth](https://grafana.com/docs/grafana/latest/setup-grafana/configure-access/configure-authentication/generic-oauth/)
- [Grafana Team Sync](https://grafana.com/docs/grafana/latest/setup-grafana/configure-access/configure-team-sync/)
- [Grafana Dashboard Permissions](https://grafana.com/docs/grafana/latest/administration/user-management/manage-dashboard-permissions/)
- [Grafana Data Source Permissions](https://grafana.com/docs/grafana/latest/administration/data-source-management/)
- [Grafana Service Accounts](https://grafana.com/docs/grafana/latest/administration/service-accounts/)
- [Grafana Enterprise Licensing](https://grafana.com/docs/grafana/latest/administration/enterprise-licensing/)
- [Grafana Cloud 身份与权限层级](https://grafana.com/docs/grafana-cloud/platform/security-and-account-management/security-and-access/authentication-and-permissions/)
- [Prometheus LTS 与发布周期](https://prometheus.io/docs/introduction/release-cycle/)

## 十六、最终交付定义

完整培训项目不是一份 PPT，而是以下可验收资产的组合：

1. 10 天全中文讲义、逐步操作手册、讲师手册和参考答案。
2. 可重复启动的实时流量实验环境及离线安装包。
3. Prometheus + Alloy + Loki + Tempo + Grafana 核心配置。
4. 12 个可控场景、自动恢复、Annotation 和实时性自检。
5. 四页 Grafana 运维工作台、Alerting、通知接收和 Runbook。
6. 一个可运行、可测试的 Grafana Panel 插件及两天深化课材料。
7. Keycloak OIDC、用户组、权限、服务账号和 200/403 验收。
8. OpenSearch 独立选修课程（docs/15）及其环境，与本课程互不干扰。
9. 个人考核、小组事故演练、评分量表与改进建议。

只有当学员能用自己刚刚产生的实时数据完成采集验证、跨信号排障、恢复、插件展示和权限验证，才算真正完成培训。

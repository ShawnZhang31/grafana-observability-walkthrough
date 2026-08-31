# 附录 B：故障排查决策树与术语表

## 1. 先判断“哪里没有数据”

```mermaid
flowchart TD
    A["Grafana 没有数据"] --> B{"手工业务请求成功吗"}
    B -->|"否"| C["先排业务/依赖故障"]
    B -->|"是"| D{"应用 /metrics 有新值吗"}
    D -->|"否"| E["检查应用埋点和请求路由"]
    D -->|"是"| F{"Prometheus Target 健康吗"}
    F -->|"否"| G["检查发现、网络、抓取配置"]
    F -->|"是"| H{"Prometheus 查询有新样本吗"}
    H -->|"否"| I["检查标签、时间和 PromQL"]
    H -->|"是"| J{"缺的是日志/Trace吗"}
    J -->|"否"| K["检查 Grafana 时间范围、变量、Data source"]
    J -->|"是"| L{"Alloy accepted 增长吗"}
    L -->|"否"| M["检查 SDK、OTLP endpoint、协议"]
    L -->|"是"| N{"export failed/queue 增长吗"}
    N -->|"是"| O["检查 Loki/Tempo 后端"]
    N -->|"否"| P["检查后端字段映射、查询范围和采样"]
```

## 2. 现象与第一检查点

| 现象 | 最先检查 | 不要先做 |
|---|---|---|
| Dashboard 全空 | 时间范围、变量、数据源健康 | 重启全部容器 |
| 单个服务指标空 | Prometheus Target、标签值 | 修改 Dashboard JSON |
| 指标正常、日志旧 | Alloy 日志 Exporter、后端新鲜度 | 宣称业务恢复 |
| 指标正常、Trace 少 | 采样配置、Tempo 接收量 | 把所有采样永久改成 100% |
| Trace 有、日志跳转空 | `trace_id`、字段映射、时间偏移 | 把 Trace ID 做 Loki 标签 |
| P95 很高但平均值正常 | Histogram Bucket、慢尾请求 | 只看平均值下结论 |
| 告警未通知 | 先区分 Prometheus 规则还是 Grafana-managed | 把两套状态机混用 |
| Viewer 看到不该看的数据 | Data source permissions/架构隔离 | 只隐藏 Dashboard 菜单 |
| 插件加载失败 | 签名、插件 ID、Grafana 兼容范围 | 在生产全局允许未签名插件 |
| Loki 持续 503 "Ingester is shutting down" | WAL 磁盘满节流：查 `loki_ingester_wal_disk_usage_percent` 是否 ≥ 0.90（默认 `disk_full_threshold`） | 盲目重启 Loki、查 shutdown 标志 |

## 3. 四类故障边界

### 业务故障

特征：

- 用户请求失败或变慢；
- 原生业务指标发生变化；
- 日志/Trace 如果管道健康，会出现对应异常证据。

### 指标采集故障

特征：

- 应用可能仍正常；
- `/metrics` 可访问，但 Prometheus `up == 0` 或样本变旧；
- 日志/Trace 可能继续。

### 日志/Trace Push 管道故障

特征：

- 业务和 Prometheus Pull 指标可能继续；
- Alloy 发送失败或队列增长；
- Loki/Tempo 最新时间停止。

### 查询/展示故障

特征：

- 后端 API 有新数据；
- Grafana 某个查询、变量、时间范围或权限导致看不到；
- 修改采集端不会解决。

## 4. 时间问题检查表

- 浏览器、宿主机和容器时区是否一致？
- Grafana 是最近 5 分钟还是固定绝对时间？
- PromQL Range Window 是否覆盖故障？
- 抓取间隔和规则评估间隔是多少？
- OTel Batch 等待多久？
- Trace 是否经过采样？
- Tempo/Loki 查询是否需要向前后扩展时间？
- 恢复后长窗口为何仍含故障样本？

## 5. 术语表

### 可观测性

通过系统输出推断内部状态的能力。它不等同于安装了多少监控工具。

### 遥测数据

系统产生的指标、日志、Trace 等可观测信号。

### 指标

按时间记录的数值。Prometheus 中由指标名、标签集合、时间戳和值构成时间序列样本。

### 时间序列

指标名和完整标签集合相同的一串样本。任何标签值变化都可能创建新序列。

### 基数

不同标签组合、日志 Stream 或属性值的数量。高基数会增加内存、索引和查询成本。

### Counter

通常只增加、进程重启后可能归零的累计值。查询速率时常用 `rate`。

### Gauge

可以上升和下降的当前值，例如队列长度或温度。

### Histogram

把观测值分配到 Bucket，并产生 Bucket、Sum、Count。Prometheus 分位数通常通过 `histogram_quantile` 计算。

### Exemplar

附在指标样本上的代表性上下文，例如 Trace ID，用于从指标跳到具体 Trace。它不是每个请求的完整索引。

### Label

Prometheus 用于标识时间序列的键值。必须保持低基数和稳定。

### Resource

OpenTelemetry 中描述遥测来源的属性集合，例如 `service.name`、环境和实例。

### Span

Trace 中的一段操作，包含开始/结束时间、父子关系、属性、状态和事件。

### Trace

一次请求跨进程、跨服务的完整调用树，由共享 Trace ID 的 Span 组成。

### Context Propagation

在服务调用之间传递 Trace/Span 上下文，使下游 Span 能加入同一 Trace。

### Baggage

随上下文跨服务传播的键值。不能放密码、Token 或敏感个人信息。

### Head Sampling

在 Trace 开始时决定是否保留。成本可预测，但还不知道请求最终是否错误或缓慢。

### Tail Sampling

观察到更多或全部 Span 后再决定。需要 Alloy 在决定前看到完整 Trace；应用端不能先按 10% 丢掉 90%。

### OTLP

OpenTelemetry Protocol，用于传输指标、日志和 Trace。常见承载是 gRPC 或 HTTP/Protobuf。

### Receiver

Alloy（OTel Collector 发行版）中接收遥测数据的组件。

### Processor

在转发前执行批处理、过滤、属性修改、采样或内存保护。

### Exporter

把处理后的遥测发送到后端。不要与 Prometheus 生态中暴露 `/metrics` 的 Exporter 混淆。

### Connector

连接 Alloy/OTel Pipeline 的组件，可把一种信号转换为另一种，例如从 Trace 生成指标。主线不能和 Tempo metrics-generator 重复生成同一派生指标。

### Structured Metadata

Loki 中随日志保存但不作为索引标签的结构化字段，适合 Trace ID、订单号等高基数上下文。

### Stream

Loki 中具有相同索引标签集合的日志流。动态标签会制造大量 Stream。

### LogQL

Loki 查询语言，可筛选日志行，也可把日志窗口聚合为指标结果。

### TraceQL

Tempo 的结构化 Trace 查询语言，可按 Resource、Span、状态和耗时等条件检索。

### SLI

服务水平指标，例如成功请求比例或满足延迟门槛的请求比例。

### SLO

在时间窗口内对 SLI 的目标，例如 30 天成功率 99.9%。

### 错误预算

SLO 允许的不良事件比例或时间。99.9% SLO 的错误预算是 0.1%。

### 燃烧率

错误预算被消耗的速度。燃烧率 1 表示正好按预算速度消耗，10 表示十倍消耗。

### Recording Rule

Prometheus 定期计算并保存为新时间序列的查询结果，用于降低重复查询成本和统一口径。

### Prometheus Alerting Rule

由 Prometheus 评估，状态通常是 inactive、pending、firing。通知通常需要 Alertmanager。

### Grafana-managed Alerting

由 Grafana 评估和路由的告警体系，包含 Contact Point 和 Notification Policy；状态命名与 Prometheus 不完全相同。

### DataFrame

Grafana 插件和可视化之间的统一数据结构，由 Field、Value、Label 等组成。

### Panel 插件

增加一种可视化。它接收 Grafana 查询后的 DataFrame，不应持有安全 Secret。

### Data source 插件

连接新的数据后端，包含查询编辑器；需要服务器端查询、Secret 或 Alerting 时通常增加 Go Backend。

### App 插件

提供完整页面、导航、Scenes、UI Extension 或组合体验，可包含 Panel/Data source。

### Organization Role

Grafana 自托管 Organization 范围的基础角色，例如 Admin、Editor、Viewer、None。

### Team

Organization 内的一组用户，可用于 Folder/Dashboard 权限。OSS Generic OAuth 不自动把外部组同步成 Team。

### Service Account

供自动化调用 Grafana HTTP API 的身份，不应与人共享管理员密码。

### 数据源权限

限制谁能查询指定 Grafana Data source 的能力。Grafana OSS 不提供 Enterprise/Cloud 的 Data source permissions；Dashboard 隐藏不能代替它。

## 6. 排障记录模板

```text
用户影响：
影响开始：
当前状态：

数据可信度：
- 指标：可信/不可信，因为……
- 日志：可信/不可信，因为……
- Trace：可信/不可信，因为……

假设一：
- 支持证据：
- 推翻条件：

假设二：
- 支持证据：
- 推翻条件：

根因与置信度：
止损动作：
恢复证据：
长期行动项：
```

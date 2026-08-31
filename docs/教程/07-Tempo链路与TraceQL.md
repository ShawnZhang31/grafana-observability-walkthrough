# 第 7 课：Tempo 链路与 TraceQL

> 本课解决的问题：一次请求慢或失败时，如何从聚合指标一路追到单条 Trace、关联到同一请求的日志、定位根因，再用 TraceQL 把"链路"当成可查询的数据，批量检索同类问题。
>
> 环境状态：本课属于 LGTM 核心课程，使用 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节；理论部分现在就可以学。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。Tempo 课堂配置契约见 `platform-lgtm/tempo/config.yaml`：单体 `target=all`、24 小时 block retention、启用 metrics-generator；这是教学形态，不是生产模板。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 Trace/Span 数据模型中的 Span Kind、Status、Event、Link 与关键路径，在真实 Trace 里识别客户端与服务端 Span。
2. 用 TraceQL 的 Resource、Span、Intrinsic 属性、组合条件与结构查询，定位慢 Trace 与错误 Trace。
3. 区分 Head Sampling 与 Tail Sampling，设计错误优先、慢请求优先的保留策略，并说清它对成本与证据完整性的影响。
4. 说出 Tempo 单体教学部署与生产分布式部署的职责差异，不把课堂部署当成生产模板。
5. 解释 metrics-generator 生成的服务图与 Span Metrics 为什么存储在 Prometheus、为什么不能替代原生 SLI。
6. 完成 Exemplar、Trace to logs、Trace to metrics、Loki Derived Field 四个方向的跨信号跳转闭环。
7. 在 15 分钟内完成 Metric → Trace → Log → 根因 → 恢复验证，产出包含指标图、Trace ID、关键 Span、日志证据与根因的调查记录。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 90 分钟 |
| 步骤 1—5：搜索、慢/错误 Trace 与服务图 | 105 分钟 |
| 步骤 6—9：四方向跨信号跳转 | 75 分钟 |
| 步骤 10—11：采样策略与 15 分钟演练 | 60 分钟 |
| 独立练习与复盘 | 30 分钟 |
| 合计 | 约 6 小时 |

## 三、前置知识

开始前请确认你已经能：

- 用 PromQL 写出 `rate()`、`histogram_quantile()` 查询（第 2、3 课）。
- 说清 OTel 埋点、W3C Context 传播与三种采样 Profile（第 4 课）。
- 说明 Alloy 在 OTLP 管道中的接收、处理与导出职责（第 5 课）。
- 用 LogQL 按 `service_name` 与 `trace_id` 找到同一请求的日志，并知道 `trace_id` 是 Structured Metadata 或普通字段、不是索引标签（第 6 课）。

如果下面这条 TraceQL 还完全读不懂，先看本课 4.2 节再动手：

```traceql
{ resource.service.name = "订单前台" && duration > 900ms } >> { name = "检查库存" }
```

## 四、必要理论

### 4.1 Trace 与 Span：Kind、Status、Event、Link 与关键路径

Trace 表示一次请求的完整因果路径，Span 表示其中一个有开始、结束和上下文的工作单元。本课要精读四个字段和一个概念：

| 概念 | 含义 | 本课实例 |
|---|---|---|
| Span Kind | Span 在调用中的角色 | `server`（接收请求）、`client`（发起出站调用）、`internal`（业务步骤）、`producer`/`consumer`（消息） |
| Status | 这个 Span 自身是否出错 | `unset`/`ok`/`error`；库存出错后，上游客户端 Span 与根 Span 也会置 `error`——错误沿调用链向上传播 |
| Event | Span 内带时间戳的事件 | `exception` 事件携带异常类型、堆栈与发生时刻，是"失败发生在哪一毫秒"的证据 |
| Link | 关联**另一条** Trace | 异步解耦、批处理场景用；本课同步 HTTP 链用不到，不要用 Link 伪造父子关系 |
| 关键路径 | 决定 Trace 总耗时的最长依赖链 | 慢请求几乎总是慢在"检查库存"链上；优化并行旁支（如"创建订单"）不会缩短总耗时 |

两个容易混淆的点：

- **客户端 Span 与服务端 Span 是同一 HTTP 调用的两端**，通过 W3C `traceparent` 相连：客户端 Span 的 Span ID 就是远端服务端 Span 的 Parent Span ID。它们是两个 Span，不是同一个。
- **Status 是 Span 自身的结果**，不代表整条 Trace 一定失败；但本课场景中错误会沿调用链传播，根 Span 的 `error` 通常由最深处的失败 Span 引起。

常见误用：把订单号拼进 Span 名称（名称必须稳定，订单号应是 Span Attribute）；只信 `http.status_code` 不看 Span Status（连接层失败时根本没有 `http.status_code` 属性）。

### 4.2 TraceQL：三类属性、两种模式、结构化查询

TraceQL 按三类属性组织查询条件：

| 类别 | 写法 | 说明 |
|---|---|---|
| Intrinsic | `name`、`duration`、`status`、`kind` | Span 内建字段；`duration` 可带单位，如 `> 900ms`、`< 2s` |
| Span Attribute（默认域） | `product.sku`、`http.status_code` | 这次操作发生了什么，直接写属性名 |
| Resource Attribute | `resource.service.name`、`resource.deployment.environment.name` | 谁产生数据，必须加 `resource.` 前缀 |

两种查询模式：**Traces 搜索模式**（默认）返回满足条件的 Trace，用 `&&`、`||`、`!` 组合，`=~` 做正则，括号分组；**Metrics 模式**（`| rate() by (...)`）把命中 Trace 聚合为时间序列。本课只用搜索模式。

常用查询速查：

| 意图 | TraceQL |
|---|---|
| 某服务的全部 Trace | `{ resource.service.name = "订单前台" }` |
| 服务 + 操作名 | `{ resource.service.name = "订单前台" && name = "POST /api/checkout" }` |
| 错误 Trace | `{ resource.service.name = "订单前台" && status = error }` |
| 慢 Trace | `{ resource.service.name = "订单前台" && duration > 900ms }` |
| Span 属性过滤 | `{ resource.service.name = "订单前台" && product.sku = "TEAM07-BOOK" }` |
| 正则 | `{ resource.service.name =~ ".*服务" }` |
| 排除 | `{ resource.service.name = "库存服务" && kind = server && status != error }` |
| 结构查询（祖先→后代） | `{ resource.service.name = "订单前台" } >> { resource.service.name = "库存服务" && duration > 900ms }` |

结构查询用 `>` 表示直接父子、`>>` 表示任意深度的祖先-后代，方向从左到右：`A >> B` 表示 A 是 B 的祖先。它回答"慢/错发生在哪段调用关系上"，而不是只看单个 Span 属性。

**为什么 TraceQL 是"扫描"而不是索引查询**：Tempo 不像 Loki/Prometheus 那样要求先按标签收敛，任何属性都可以直接查，query-frontend 会把大时间窗口拆成块并行扫描。因此属性条件越多、窗口越大、属性基数越高，查询越贵。习惯做法是先按 `resource.service.name`、`name` 收敛，再叠加属性过滤。

常见误用：

- `service.name` 漏掉 `resource.` 前缀：Resource 属性必须带前缀，Span 属性才是默认域。
- `duration > 900` 忘记单位：会按纳秒比较，什么都查不到。
- 用 SQL 习惯写 `AND`/`OR`：TraceQL 用 `&&`/`||`。
- 使用不存在的属性名（如 `latency`）：先打开一条 Trace 看真实属性，不要凭记忆猜。
- 只按 `http.status_code >= 500` 找错误：连接层失败时没有该属性，`status = error` 才可靠。

### 4.3 Head/Tail Sampling：错误优先与慢请求优先

- **Head Sampling** 在 SDK 内、请求开始时决定，成本最低（数据不出网），但看不到请求结果。
- **Tail Sampling** 在 Alloy 内：先收下全部数据、观察完整 Trace 后再决策，可以"错误优先、慢请求优先"；代价是带宽照付、决策前要暂存 Trace（等待与内存开销）。

课程三个采样 Profile 互斥（与第 4 课一致）：

| Profile | 应用 SDK | Alloy | 适用场景 |
|---|---|---|---|
| `head-100` | ParentBased + AlwaysOn/100% | 不采样 | 教学、实时性自检、短时排障 |
| `head-10` | ParentBased + TraceIdRatioBased 10% | 不采样 | 低成本 Head Sampling 对比 |
| `tail-errors` | ParentBased + AlwaysOn/100% | Tail Sampling 保留错误/慢 Trace | 需要看到结果再决定 |

典型 Tail Sampling 策略清单（自上而下，第一个命中生效）：

```text
1. status == ERROR    → 保留 100%（错误优先）
2. duration > 500ms   → 保留 100%（慢请求优先）
3. 其余               → 保留 5%（概率兜底）
```

两个前提：Tail 采样前 SDK 必须 AlwaysOn/100%（应用端已丢的 Span 不可能被补回）；同一 Trace 的所有 Span 必须到达同一个 Alloy 实例（本课单实例无此问题）。

**成本与证据完整性**是这组策略的两面：成本上 Tempo 只保留约 5—10% 的 Trace；证据上被丢弃的 Trace 永远无法追溯——日志里的 `trace_id`、Prometheus Exemplar 可能指向未保留的 Trace，metrics-generator 的派生指标也只统计保留 Span（错误占比虚高、总量少计）。策略必须写清楚并让团队知道边界。

### 4.4 Tempo 单体与分布式：课堂部署不是生产模板

Tempo 由多个职责组件构成：

| 组件 | 职责 |
|---|---|
| distributor | 接收 OTLP，按 Trace ID 哈希路由到 ingester |
| ingester | 内存分批 + WAL 保底，flush 成 block |
| querier | 读取 block 执行 TraceQL |
| compactor | 合并 block、执行 block retention |
| query-frontend | 把大时间窗口查询拆块并行 |
| metrics-generator | 从收到的 Span 派生服务图/Span Metrics，remote write 出去 |

课程环境 `platform-lgtm/tempo/config.yaml` 使用 `target=all`：以上组件跑在**一个进程**里。好处是启动简单、资源占用小、适合课堂；代价是故障域合一、无法横向扩展、没有高可用。生产 Tempo 按微服务拆分部署（如官方 helm chart）：ingester 按哈希分片、querier 无状态水平扩展、compactor 独立承担合并与保留。课堂 24 小时 block retention 由 compactor 配置落实，是教学保留期，不是生产保留策略。

结论：会操作课堂 Tempo 不等于会运维生产 Tempo，但 TraceQL 语法、查询行为与跨信号跳转完全一致。

### 4.5 metrics-generator：服务图与 Span Metrics 为什么在 Prometheus

metrics-generator 处理所有**收到的** Span：

- **span-metrics**：把 server Span 按 service/span 名称聚合为 RED（`traces_spanmetrics_*`）；
- **service-graphs**：把同一 Trace 中的 client/server Span 配对成"边"，产出边的请求速率、错误速率、耗时（`traces_service_graph_*`）。

产出通过 remote write 写入 Prometheus（课堂使用 `/api/v1/write` Receiver，只服务低流量派生指标）。**为什么存 Prometheus**：派生指标要参与趋势查询、告警和与原生指标对齐，这是 Prometheus 的职责；Tempo 只回答"这次链路长什么样"，generator 本身是无状态近实时处理器，不保存指标历史。

**为什么不能替代原生 SLI**：

1. 只统计"收到并保留"的 Span：`head-10` 直接少计 90% 请求，`tail-errors` 使错误占比虚高；
2. 管道故障（`tempo-down`、Alloy 队列溢出）期间派生指标有缺口，而 Prometheus 拉取的原生指标不受影响；
3. 语义不同：原生 `demo_http_requests_total` 覆盖全部流量、与业务代码同一口径，SLO 告警必须用它。

课程契约：派生指标只启用 metrics-generator 一处（service-graphs + span-metrics）；Alloy 的 servicegraph/spanmetrics connector 默认关闭，防止生成两套重复或语义不同的序列。Grafana 服务图视图依赖 Tempo 数据源的 `serviceMap.datasourceUid` 指向 Prometheus（UID `prometheus`）。

### 4.6 四个方向的跨信号关联契约

```mermaid
flowchart LR
    M["Prometheus 原生指标<br/>Exemplar 携带 trace_id"] -->|"点击 Exemplar"| T["Tempo Trace"]
    T -->|"Trace to logs<br/>service.name → service_name"| L["Loki 日志"]
    L -->|"Derived Field<br/>Structured Metadata trace_id"| T
    T -->|"Trace to metrics<br/>查询模板跳转"| M
    T -->|"metrics-generator<br/>remote write"| SG["Prometheus 服务图 / Span 指标"]
```

| 方向 | 机制 | 关键契约 |
|---|---|---|
| 指标 → Trace | Prometheus Exemplar | Histogram bucket 样本携带 `trace_id`；Prometheus 数据源把 Exemplar 的 `trace_id` 映射到固定 Tempo 数据源 UID `tempo` |
| Trace → 日志 | tracesToLogs | Tempo 数据源把 Span 的 `service.name` 映射为 Loki 索引标签 `service_name`，并启用 Trace ID 过滤 |
| Trace → 指标 | traceToMetrics | 只是"带查询模板的跳转"：把 `service.name` 映射为 Prometheus 标签 `service`，查询原生指标；**不生成任何指标，也不依赖 metrics-generator** |
| 日志 → Trace | Loki Derived Field | 对 Structured Metadata 的 `trace_id` 用 **Label 类型** Derived Field，内部链接到 Tempo；RegEx 类型只对日志正文生效，不要混用 |

三条要点：

- 关联成败由**数据契约**决定，不是 Grafana 自动猜出来：字段名、ID 格式必须统一（W3C Trace Context 的 32 位十六进制 `trace_id`）。
- 同一个 `service.name` 在两个方向映射不同：去 Loki 映射为 `service_name`，去 Prometheus 映射为 `service`。
- 双向 Trace/Log 跳转要求 Tempo 与 Loki **两侧数据源都配置**，只配一边就只有单向。

## 五、逐步实操

> 以下所有步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行。每步都要求看到**实时数据变化**，不接受"历史上有过数据"。

本课契约速查：

| 项 | 契约 |
|---|---|
| 场景控制 | `bash platform-lgtm/scripts/scenario <场景名>`；恢复用 `scenario baseline` |
| 实时性自检 | `bash platform-lgtm/scripts/verify-live-data.sh` |
| 组件与端口 | Grafana `3001`、Prometheus `9090`、Loki `3100`、Tempo `3200`、订单前台 `8080`、库存服务 `8081` |
| 数据源 UID | `prometheus`、`loki`、`tempo` |
| 服务名 | `订单前台`、`库存服务` |
| 手工 SKU | `TEAM07-XXX`（大写字母、数字、连字符，3—20 位） |
| 场景参数 | `baseline` 6 RPS、0% 失败、库存延迟 20—80 ms；`slow-inventory` 900—1500 ms；`error-inventory` 25% 失败；`dependency-down` 库存不可达 |
| Annotation | 每次切换场景自动写入 Grafana Annotation（scenario_id、开始时间、操作者、预期恢复时间） |

### 步骤 1：开场自检

**操作**

```bash
cd /Users/shawn/workspace/可观测培训
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
```

**预期结果**

- `scenario baseline` 恢复基线并在 Grafana 写入一条 Annotation；基线契约是 6 RPS、**0% 人工失败**、库存延迟 20—80 ms。本课所有错误都用场景制造，绝不动基线。
- 自检输出"全部检查通过，实时实训环境可用。"特别关注与 Tempo 有关的两项：Tempo 最近两分钟能搜到订单前台 Trace；从最新日志提取 `trace_id` 后，Tempo 能查到同一 Trace。
- 后续每一步都以"数据是最近产生的"为前提。

**看不到时怎么办**

- 自检有失败项：等待 1—3 分钟再执行一次；仍失败时用 `docker compose -f platform-lgtm/compose.yaml logs --tail=100 tempo` 与 `--tail=100 alloy` 查看最近日志。
- Tempo 搜不到 Trace 但 Loki 有日志：确认 Alloy 的 Trace 导出 endpoint 指向 Tempo（课程契约：Tempo `3200` 端口同时是 TraceQL 查询与 OTLP/HTTP 入口）。
- 基线 chaos 参数不是 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`：上一位学员的场景未恢复，先执行 `scenario baseline` 再自检。

### 步骤 2：按服务搜索最近 Trace，识别客户端/服务端 Span

**操作**

1. 发出你自己的请求作为"已知样本"，并记录时间：

```bash
date '+%H:%M:%S'
curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM07-BOOK'
```

2. Grafana Explore 选择 **Tempo** 数据源（UID `tempo`），时间范围最近 5 分钟，执行：

```traceql
{ resource.service.name = "订单前台" && product.sku = "TEAM07-BOOK" }
```

3. 打开与你请求时间吻合的 Trace，逐个 Span 核对：Span Name、Kind、所属 Resource、父子关系与耗时。

**预期结果**

- 命中你自己那笔请求的 Trace。注意作用域差异：`product.sku` 是 Span Attribute（默认域），`resource.service.name` 带 `resource.` 前缀。
- Span 结构自上而下：订单前台服务端 Span（`POST /api/checkout`，kind=server）→ `检查库存` 手工 Span（kind=internal）→ HTTPX 客户端 Span（kind=client）→ 库存服务服务端 Span（kind=server，Resource 显示 `库存服务`）；`创建订单` 是另一条业务分支。
- 客户端 Span 的 Span ID 就是库存服务端 Span 的 Parent Span ID：同一 HTTP 调用的两端通过 W3C `traceparent` 相连，它们是两个 Span，不是同一个。
- 记录这条 Trace 的 Trace ID，后续步骤反复使用。

**看不到时怎么办**

- 查询为空：确认选中 Tempo 数据源与时间范围；SKU 必须符合 `TEAM07-XXX` 格式且请求返回过 201；再等 1 分钟让 Span 导出。
- 搜到很多 Trace 但都不是你的：用 `date` 记录的时间把范围缩到该时刻前后 1 分钟。
- 只有订单前台 Span、没有库存服务 Span：这是上下文传播断链，按第 4 课检查 `traceparent` 注入/提取，不要先怀疑 Tempo。
- 看不到 Kind 列：切换 Trace 详情视图（waterfall / 表格），或展开 Span 详情看 `kind` 属性。

### 步骤 3：切 slow-inventory，用 TraceQL 定位慢 Trace 与最长 Span

**操作**

```bash
bash platform-lgtm/scripts/scenario slow-inventory
curl -sS http://localhost:8081/admin/chaos
```

确认延迟参数后，先到 Grafana 的 Prometheus Explore 看 P95 实时变化：

```promql
histogram_quantile(0.95, sum by (service, le)(rate(demo_http_request_duration_seconds_bucket{service="订单前台"}[1m])))
```

再切到 Tempo 执行：

```traceql
{ resource.service.name = "订单前台" && duration > 900ms }
```

打开最新一条慢 Trace 观察各 Span 耗时，然后用结构查询验证：

```traceql
{ resource.service.name = "订单前台" } >> { resource.service.name = "库存服务" && duration > 900ms }
```

**预期结果**

- chaos 返回 `{"failure_rate":0.0,"min_delay_ms":900,"max_delay_ms":1500}`；Grafana 出现一条 `slow-inventory` Annotation。
- P95 在切换后 1—2 分钟内从几十毫秒爬升到 1 秒上下——**先看聚合指标再查 Trace**：指标告诉你"影响面多大"，Trace 告诉你"慢在哪条链上"。
- `duration > 900ms` 命中若干 Trace；打开后最长 Span 是库存服务服务端 Span（约 900—1500 ms），根 Span 总耗时略大于它；`创建订单` 等旁支只有几毫秒。
- 关键路径结论：总耗时由"检查库存"链决定，优化旁支不改善总耗时。`>>` 结构查询返回"慢在库存调用上"的 Trace 集合。
- `duration` 是 Intrinsic 属性，必须带单位；写成 `duration > 900` 会按纳秒比较，什么都查不到。

**看不到时怎么办**

- P95 没变化：确认场景切换成功（chaos 参数 + Annotation），等一个 `[1m]` 窗口重新聚合。
- 查不到慢 Trace：等 1—2 分钟让新延迟下的请求进入查询窗口；或先把阈值降到 `duration > 700ms`。
- 最长 Span 不是库存服务端 Span：以实际 Trace 为准（延迟注入位置可能不同），用时间轴看 Span 重叠关系再下结论。
- 本步骤结束后执行 `bash platform-lgtm/scripts/scenario baseline` 恢复，不要带着慢场景进下一步。

### 步骤 4：切 dependency-down，核对错误 Trace 的异常事件与 Span Status

**操作**

```bash
bash platform-lgtm/scripts/scenario dependency-down
```

1. 先在 Prometheus 确认 503 速率实时上升：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout",status_code="503"}[1m]))
```

2. 在 Tempo 执行：

```traceql
{ resource.service.name = "订单前台" && status = error }
```

3. 打开最新一条错误 Trace，展开各 Span 的 Events 与 Attributes，核对：根 Span Status、HTTPX 客户端 Span 的异常 Event、是否还有库存服务端 Span。

**预期结果**

- 503 速率从 0 爬升到接近前台请求速率：库存不可达时，前台对每笔请求返回 503。
- `status = error` 是 Intrinsic 关键字比较，命中多条错误 Trace。
- 错误 Trace 中：根 Span status=error；HTTPX 客户端 Span status=error 且带 `exception` 类型 Event（内容如 `ConnectError`/连接拒绝），Event 时间戳就是失败发生时刻；**没有库存服务服务端 Span**——请求根本没到达库存服务，这不是上下文断链。
- 客户端 Span 上很可能没有 `http.status_code` 属性（连接层失败收不到 HTTP 响应）。这就是为什么错误搜索要用 `status = error` 而不是 `http.status_code >= 500`。
- Loki 中同一 `trace_id` 的订单前台日志出现 ERROR 级别行（"库存服务不可达"等），这是步骤 9 的素材。

**看不到时怎么办**

- 503 速率为 0：场景未生效，查看 `scenario` 输出与 Grafana Annotation；不要手动停库存容器冒充场景。
- 客户端 Span 没有 exception Event：确认 SDK/自动埋点版本是否记录异常事件，以实际埋点输出为准。
- 把"没有库存 Span"误判为断链：dependency-down 下这正是正确现象；断链的判别特征是"有库存 Span 但 Trace ID 不同"。
- 若只做本步骤，完成后恢复基线；继续步骤 5 时可保持该场景，步骤 5 结束后统一恢复。

### 步骤 5：打开服务图，验证订单前台 → 库存服务边的 Rate/Error/Duration

**操作**

1. 保持 `dependency-down`（或重新切换它）——这是观察 Error 边的最佳时机。
2. Grafana Explore 选 Tempo 数据源，把查询类型切到 **Service Graph**，时间范围最近 15 分钟。
3. 定位 `订单前台 → 库存服务` 的边，分别查看 Rate、Error、Duration 三个标签页。
4. 再到 Prometheus 直接查派生指标（指标名以实施后实际导出为准）：

```promql
sum(rate(traces_service_graph_request_total{client="订单前台", server="库存服务"}[1m]))
sum(rate(traces_service_graph_request_failed_total{client="订单前台", server="库存服务"}[1m]))
```

**预期结果**

- 服务图节点为 `订单前台`、`库存服务`，边上有请求速率、错误率与耗时。
- `dependency-down` 期间：边的请求速率仍在（前台持续调用），错误率接近 100%，耗时显著低于基线（连接立即失败，没有等待时间）。
- 执行 `scenario baseline` 后再观察：错误率回到 0，耗时回到 20—80 ms 量级——服务图随实时流量变化，不是静态截图。
- 这些边指标由 Tempo metrics-generator 从收到的 Span 生成并 remote write 到 Prometheus；服务图视图通过 Tempo 数据源的 `serviceMap.datasourceUid` 指向 Prometheus（UID `prometheus`）读取它们。
- 你能解释：图里的错误率代表"保留 Trace 中这条边的失败比例"，是链路视角的 RED 补充，不是 SLO 口径，不能替代原生 SLI（见 4.5）。

**看不到时怎么办**

- 服务图为空或无边：确认 `serviceMap.datasourceUid` 指向 Prometheus；确认 metrics-generator 已启用且 remote write 成功（在 Prometheus 查 `traces_service_graph_*` 指标名）；等待 1—2 分钟让 generator 处理窗口内 Span。
- 边存在但无数据：把时间窗口对齐场景时段；先在 Prometheus 确认指标存在，再怀疑 Grafana 配置。
- 如果发现 Alloy 侧也开着 servicegraph/spanmetrics connector：这是违反课程契约的重复派生，停掉 Alloy 侧，只保留 metrics-generator 一处。

### 步骤 6：从 Prometheus 延迟面板的 Exemplar 跳到 Tempo

**操作**

1. 恢复基线并等待 1 分钟。
2. Grafana Explore 选 Prometheus 数据源，执行 P95 查询（同步骤 3 第一条），并在查询 Options 中打开 **Exemplars** 开关。
3. 图上出现带 Exemplar 的标记点：点击标记 → 弹出该样本携带的 `trace_id` → 点击 Trace 链接。
4. 观察打开的 Trace：它应该是最近几秒内一条真实的订单前台链路。

**预期结果**

- Exemplar 只存在于 Histogram 的 bucket 样本中，Counter 没有 Exemplar。应用以 OpenMetrics 格式暴露 `demo_http_request_duration_seconds_bucket` 时，样本注释携带 `trace_id`。
- 跳转成立的条件是 Prometheus 数据源已把 Exemplar 的 `trace_id` 映射到固定 Tempo 数据源 UID `tempo`；点击后 Grafana 在 Tempo 打开对应 Trace，时间范围自动对齐。
- 这条 Trace 与 P95 面板是同一时刻的同一流量：聚合指标（"有多慢"）与单条证据（"这条 Trace"）在这里第一次连起来。

**看不到时怎么办**

- 图上没有 Exemplar 标记：确认 Prometheus 启动参数含 `--enable-feature=exemplar-storage`；用 `curl -sS http://localhost:8080/metrics/ | grep -A1 demo_http_request_duration_seconds_bucket` 看样本行是否有 `# {trace_id="..."}` 注释。
- 有标记但点击没有 Trace 链接：Prometheus 数据源的 Exemplar 映射（exemplarTraceIdDestinations）没有指向 Tempo UID `tempo`，检查 provisioning。
- 跳转后 Tempo 报 Trace not found：时间范围过窄、Trace 超出 24 小时保留，或当前采样 Profile 丢弃了它（基线 `head-100` 不应发生）。

### 步骤 7：从 Trace 跳到 Loki，找出同一请求的日志

**操作**

1. 在步骤 6 打开的 Trace 详情里，点击某个 Span 右侧的 **Logs for this span** 图标（Tempo 数据源的 tracesToLogs 跳转）。
2. 观察自动生成的 Loki 查询；分别在订单前台根 Span 与库存服务服务端 Span 上各跳一次。

**预期结果**

- 跳转按契约把 Span 的 `service.name` 映射为 Loki 索引标签 `service_name`，并附加 Trace ID 过滤，生成形如：

```logql
{service_name="订单前台"} | trace_id="<TRACE_ID>"
```

- 打开后看到同一请求的多条日志（接收请求、查询库存、结算完成），`trace_id` 与 Trace ID 一致；展开行能看到 `order_id`、`sku`、`severity_text` 等字段。
- 从库存服务端 Span 跳转则生成 `{service_name="库存服务"} | trace_id="<TRACE_ID>"`，证明映射跟随每个 Span 的 Resource 工作。
- `trace_id` 过滤写在 `{...}` 索引选择器之外：它是 Structured Metadata 或普通字段，不是索引标签。

**看不到时怎么办**

- Span 上没有 Logs 按钮：Tempo 数据源未配置 tracesToLogs，或缺少 `service.name → service_name` 标签映射；检查数据源配置与 Loki 的 OTLP 映射契约。
- 跳转后 Loki 为空：核对跳转自带的时间范围；手动执行 `{service_name="订单前台"} | trace_id="<TRACE_ID>"`，区分是跳转配置问题还是数据问题。
- 若 `{trace_id="..."}` 也能执行且出现海量 Stream：Trace ID 被错配成了 Loki 索引标签，这是第 6 课治理过的高基数错误，必须整改映射而不是继续用。

### 步骤 8：从 Trace 跳回 Prometheus，核对时间窗口

**操作**

1. 仍在这条 Trace 上，使用 Trace 详情里的 **Metrics for this span**（traceToMetrics 跳转）。
2. 观察自动生成的 PromQL 模板（契约：把 `service.name` 映射为指标标签 `service`），形态类似：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[5m]))
```

3. 把查询时间窗口调整到该 Trace 发生时刻前后 ±2 分钟，依次核对：请求速率、5xx 比例、P95 延迟。

**预期结果**

- 跳转只是"导航 + 查询模板"：查询的是 Prometheus 原生指标，与 metrics-generator、Tempo 是否在线无关；跳转本身**不生成任何指标**。
- 时间窗口对齐后，能看到该 Trace 所处时段的服务聚合行为：基线下速率约 6 RPS、0% 5xx、P95 几十毫秒；如果该 Trace 来自 slow-inventory 时段，P95 面板对应时刻恰好是高位。
- 你能说出两者的关系：这条 Trace 是聚合行为中的一个样本；聚合指标证明"有多慢、影响面多大"，Trace 证明"慢在哪条链路上"——互补，不是互相替代。

**看不到时怎么办**

- 没有 Metrics 跳转按钮：Tempo 数据源未配置 traceToMetrics 查询模板。
- 跳转后 No data：模板标签与 Prometheus 实际标签不一致（最常见是 `service.name` 没有映射成 `service`），对照 `/metrics` 输出核对标签名。
- 不要为了让跳转"有数据"去改原生指标标签设计：模板契约属于数据源配置，指标标签属于埋点契约，两边都要按规划落地。

### 步骤 9：从 Loki 错误日志反向跳到 Trace，完成闭环

**操作**

1. 制造错误，确认 `failure_rate` 为 0.25：

```bash
bash platform-lgtm/scripts/scenario error-inventory
curl -sS http://localhost:8081/admin/chaos
```

2. 在 Loki Explore 执行：

```logql
{service_name="订单前台"} | severity_text="ERROR"
```

3. 展开一条最近的错误日志，找到 `trace_id` 字段旁的链接（Derived Field），点击它。

**预期结果**

- 日志行按 Structured Metadata 的 `severity_text` 过滤；展开后 `trace_id` 旁有可点击的内部链接——它来自 Loki 数据源的 Derived Field 配置：**Label 类型**读取 Structured Metadata 的 `trace_id`，内部链接到 Tempo（UID `tempo`）。
- 点击后 Tempo 打开该 Trace：status=error，客户端 Span 带 exception Event，时间与日志吻合。至此完成 Log → Trace → Log 的闭环。
- 如果该 Trace 已被采样丢弃，跳转会 404：这正是 4.3 节"证据完整性"的实景——日志还在、Trace 没了，反向关联断在保留策略上，而不是配置错误。

**看不到时怎么办**

- `trace_id` 旁没有链接：Derived Field 未配置，或类型错选了 RegEx（RegEx 只匹配日志正文，读不到 Structured Metadata 字段）。
- 没有 ERROR 日志：确认场景生效（chaos 参数 0.25 + Annotation），等 1 分钟让错误请求产生日志。
- 跳转 404：先确认 Trace 时间在 24 小时保留期内、采样 Profile 是 `head-100`；都成立时检查 Derived Field 的 Internal link 是否指向 Tempo 数据源 UID。
- 完成后恢复基线。

### 步骤 10：设计错误优先的 Tail Sampling 策略

**操作**

1. 切换采样场景（三个 Profile 互斥；用法以实施后脚本输出为准），并阅读 Alloy 的 tail sampling 配置段：

```bash
bash platform-lgtm/scripts/scenario trace-sampling tail-errors
grep -n -A 30 'tail_sampling' platform-lgtm/alloy/config.alloy
```

2. 在笔记里写下策略清单（自上而下，第一个命中生效）：

```text
1. status == ERROR    → 保留 100%（错误优先）
2. duration > 500ms   → 保留 100%（慢请求优先）
3. 其余               → 保留 5%（概率兜底）
```

3. 叠加验证：切 `error-inventory`，观察 5 分钟——对比 Tempo 相同时长窗口的 Trace 数量（错误 Trace 都应能查到，正常 Trace 大幅减少）；查 Prometheus 原生指标 `sum(rate(demo_http_requests_total[1m]))` 仍约 6 RPS、5xx 比例仍约 25%，**不随 Trace 采样变化**；再抽查一条正常请求日志的 `trace_id` 到 Tempo 查询，大概率 404。

**预期结果**

- 错误与慢 Trace 命中率接近 100%，Tempo 存储量降到约 5—10%。
- 你能写出成本与证据完整性的权衡结论：成本上少存 90% 以上 Trace；证据上被丢弃的 Trace 无法事后追溯，日志里的 `trace_id`、Exemplar 跳转可能指向未保留的 Trace，服务图/Span Metrics 只统计保留 Span（错误占比虚高、总量少计）——这正是它们不能替代原生 SLI 的原因。
- 注意两个前提：应用 SDK 必须 AlwaysOn/100%（Tail 采样发生在 Alloy，应用端先丢了就补不回）；本课单 Alloy 实例不存在 Span 分片问题。

**看不到时怎么办**

- 切换后 Trace 数量不变：确认场景控制器已重载 Alloy 配置（看脚本输出与 Alloy 日志）。
- 错误 Trace 也查不到：先确认应用没有继续用 10% Head Sampling（`head-10` 与 `tail-errors` 互斥）。
- 原生指标"跟着变"：检查是否把 OTLP Metrics 当成了指标主链路；原生指标由 Prometheus 拉取 `/metrics`，与 Trace 采样无关。
- 完成后依次执行 `bash platform-lgtm/scripts/scenario trace-sampling head-100` 与 `scenario baseline`：实时性自检始终使用 `head-100`。

### 步骤 11：整理调查记录，完成 15 分钟闭环演练

**操作**

1. 恢复基线并自检通过后，按下述模板在笔记里整理本次（或任选 slow-inventory / error-inventory / dependency-down 之一）的调查记录：

```text
现象（指标图）：PromQL 与观察窗口、异常值
Trace ID：<32 位十六进制>
关键 Span：名称 / kind / 耗时 / status / exception Event
日志证据：LogQL 与关键行（trace_id、order_id、severity）
根因结论：一句话归因到具体服务与环节
恢复动作与验证：scenario 命令 + verify-live-data.sh 结果
证据边界：每条信号能证明什么、不能证明什么
```

2. 计时 15 分钟，从头完成一次演练：值班首页发现异常（指标）→ Exemplar 跳 Trace → Trace to logs → 定位根因 → 写下结论 → 恢复场景 → 自检验证。

**预期结果**

- 调查记录同时包含指标图、Trace ID、关键 Span、日志证据与根因，且每个结论都能指出对应的实时证据。
- 15 分钟内完成 Metric → Trace → Log → 根因 → 恢复验证；超时通常卡在"不会先用指标/场景收窄范围"，而不是 Grafana 操作慢。
- 服务图与 Span Metrics 可用，你能口头解释它们为什么存储在 Prometheus、为什么不能用于 SLO 告警。

**看不到时怎么办**

- 演练超时：回到步骤 3 的顺序——先用 Prometheus 聚合指标定位时段，再经 Exemplar 精确进入 Trace，不要从 Trace 列表里翻。
- 记录缺证据：每个结论都要有对应的 PromQL/TraceQL/LogQL 与时间窗口，不接受"我感觉"。
- 环境被他人场景污染：先 `scenario baseline` + 自检，再开始计时。

## 六、独立练习

不看参考答案完成：

1. 用 TraceQL 找出最近 5 分钟内耗时最长的 3 条订单前台 Trace，并指出每条的关键路径。
2. 用结构查询找出"库存服务端 Span 直接作为订单前台某 Span 的子节点且 status=error"的 Trace，写出查询。
3. 解释为什么 `dependency-down` 的错误 Trace 里没有库存服务端 Span，而"上下文断链"却会有。
4. 在 `error-inventory` 下观察服务图边的 Error rate：它接近 25% 吗？为什么它不能写进 SLO 告警？
5. 完成一次四方向闭环：Exemplar → Trace → Loki →（Derived Field）→ Trace →（traceToMetrics）→ Prometheus，并把每一步的配置契约写下来。
6. 为"保留全部错误 Trace、保留 20% 慢于 500 ms 的 Trace、其余保留 1%"写出一份 Tail Sampling 策略清单，并说明如何验证"所有错误 Trace 都被保留"。
7. 说明 Tempo 单体 `target=all` 与生产分布式部署在故障域上的本质差异。

## 七、参考答案

1. 先执行 `{ resource.service.name = "订单前台" }` 并按时间倒序，或叠加 `duration > 500ms` 收敛后再比较耗时；关键路径看最长依赖链（本课通常是"检查库存"链）。
2. 形如 `{ resource.service.name = "订单前台" } > { resource.service.name = "库存服务" && status = error }`（`>` 是直接父子，`>>` 是任意深度后代）。
3. dependency-down 时请求没到达库存服务，自然没有服务端 Span；断链是"请求到了、Span 也有，但 Trace ID 不同"——判别特征不同。
4. 约 25%（等于场景失败率），因为边指标按保留 Span 聚合；但它是 Trace 采样与管道可用性影响下的派生统计，覆盖面和口径都不等于原生 SLI，SLO 必须用 `demo_http_requests_total`。
5. 契约对应 4.6 节四行：Exemplar 的 `trace_id` → Tempo UID `tempo`；tracesToLogs 把 `service.name → service_name` 并附加 Trace ID 过滤；Loki Derived Field 用 Label 类型读 Structured Metadata 的 `trace_id`；traceToMetrics 用查询模板把 `service.name → service`。
6. 策略顺序：`status == ERROR` 保留；`duration > 500ms` 且保留 20%（用 rate_limit 或比例策略实现）；其余 1% 概率。验证：切 `error-inventory`，把若干 5xx 请求日志的 `trace_id` 逐个到 Tempo 查询，命中率应接近 100%。
7. 单体一个进程承担 distributor/ingester/querier/compactor 等全部职责，故障域合一、不能横向扩展；分布式按组件独立部署与扩展，ingester 哈希分片、querier 无状态扩容，单点故障影响被隔离。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能用 TraceQL 按服务/操作/错误/耗时四种方式搜到实时 Trace。
- [ ] 我能识别客户端与服务端 Span，并说出它们如何通过 W3C `traceparent` 相连。
- [ ] 我在 slow-inventory 下定位过最长 Span，并能说出"关键路径"结论。
- [ ] 我在 dependency-down 下核对过 exception Event 与 Span Status，并能解释为什么没有库存服务端 Span。
- [ ] 我能打开服务图并解释边指标的 Rate/Error/Duration 来源。
- [ ] 我能解释服务图/Span Metrics 为什么存 Prometheus、为什么不能替代原生 SLI。
- [ ] 我完成过 Exemplar → Tempo → Loki → Tempo → Prometheus 的完整闭环。
- [ ] 我知道 Loki 的 Derived Field 必须用 Label 类型读 Structured Metadata 的 `trace_id`。
- [ ] 我能写出错误优先 + 慢请求优先的 Tail Sampling 策略，并说明成本与证据完整性影响。
- [ ] 我在 15 分钟内完成过 Metric → Trace → Log → 根因 → 恢复验证，并留有调查记录。
- [ ] 我没有把课堂 `target=all` 单体 Tempo 说成生产部署模板。

## 九、恢复基线

本课结束前恢复：

```bash
bash platform-lgtm/scripts/scenario trace-sampling head-100
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

自检输出"全部检查通过，实时实训环境可用。"采样 Profile 恢复 `head-100`（实时性自检始终使用它）。准备继续下一课时保持环境运行；当天学习结束才停环境，且不要执行带 `-v` 的删除命令。

## 十、延伸阅读与下一课

- 课程规划与实施契约：`docs/14-Grafana可观测全栈培训课程规划.md`（4.3/4.4 关联契约、5.3 场景契约）
- Tempo 课堂配置：`platform-lgtm/tempo/config.yaml`（实施后）
- Alloy 管道配置：`platform-lgtm/alloy/config.alloy`（实施后）
- [Grafana Tempo 文档](https://grafana.com/docs/tempo/latest/)
- [TraceQL 指南](https://grafana.com/docs/tempo/latest/traceql/)
- [Tempo metrics-generator](https://grafana.com/docs/tempo/latest/metrics-generator/)
- [Tail Sampling Processor（OTel Collector）](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/processor/tailsamplingprocessor)
- [Grafana 数据源内部链接与关联](https://grafana.com/docs/grafana/latest/administration/data-source-management/)
- 下一课：[第 8 课：Grafana 运维工作台与 Alerting](08-Grafana运维工作台与Alerting.md)

完成本课后，你不应只会"在 Tempo 看到一条线"，而应能证明：这条线是哪个服务产生的、慢在哪个 Span、它与哪条日志和哪块指标面板是同一个请求，以及采样策略如何决定这条证据是否还存在。

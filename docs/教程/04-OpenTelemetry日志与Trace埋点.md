# 第 4 课：OpenTelemetry 日志与 Trace 埋点

> 本课解决的问题：一次结算请求为什么慢、错在订单前台还是库存服务，以及怎样用同一个 `trace_id` 把 Trace 和日志连起来。
>
> 环境状态：本课属于 LGTM 核心课程，依赖 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（OTel SDK → Alloy → Loki/Tempo）。该环境已建成，所有实操步骤均可直接执行；埋点代码在 `platform-lgtm/demo-app/` 可直接阅读。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 OpenTelemetry、OTLP、Alloy（OTel Collector 发行版）和存储后端不是同一个东西。
2. 区分 Trace、Span、Resource、Span Attribute、Log Record 和 Context。
3. 使用自动埋点得到 HTTP 服务端/客户端 Span，再用手工 Span 表达业务步骤。
4. 验证 W3C Trace Context 跨"订单前台 → 库存服务"传播。
5. 让 OTel 日志携带 `trace_id`、`span_id`，并按同一请求关联日志与 Trace。
6. 正确选择 Head Sampling 和 Tail Sampling，避免两次采样。
7. 解释为什么日志和 Trace 优先走 OTel，而 Prometheus 指标不必走 OTel。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 70 分钟 |
| 代码阅读与埋点实验 | 110 分钟 |
| 环境实操 | 120 分钟 |
| 独立练习与复盘 | 60 分钟 |
| 合计 | 6 小时 |

环境已建成：理论、代码阅读和"预测每一批预期结果"可直接完成，环境实操部分可直接执行。

## 三、前置知识与准备

你需要已经会：

- 在仓库根目录运行终端命令；
- 使用 `curl` 发起 HTTP 请求；
- 理解一次 HTTP 请求有方法、路径、状态码和耗时；
- 知道 Prometheus 通过 `/metrics` 拉取指标；
- 能在 Grafana 打开 Explore 并选择数据源（第 1 课）。

先进入仓库根目录并确认文件存在：

```bash
pwd
test -f platform/demo-app/telemetry.py
test -f platform/demo-app/frontend.py
test -f platform/demo-app/inventory.py
```

三个命令都不应报错。`pwd` 应以 `可观测培训` 结尾。这些应用代码目前位于 OpenSearch 选修课程环境目录 `platform/` 下；课程规划 P1 实施时会复制改造到 `platform-lgtm/`，本课的代码阅读现在就可以完成。

## 四、环境状态与信号边界

| 能力 | 本课程目标环境（`platform-lgtm/`，已实施） |
|---|---|
| 持续流量 | k6，约 6 次结算/秒，场景可切换 |
| 指标主链路 | `/metrics` → Prometheus；OTLP Metrics 仅对比实验 |
| 日志/Trace SDK | Python OTel SDK，OTLP/gRPC 发往 Alloy |
| 采集器 | Grafana Alloy（OTel Collector 发行版） |
| 日志后端 | Alloy → Loki 原生 OTLP/HTTP（`http://loki:3100/otlp`） |
| Trace 后端 | Alloy → Tempo |

本课的信号边界是：

```text
指标：应用 /metrics ──Prometheus Pull──> Prometheus ──PromQL──> Grafana
日志：应用 OTel Log SDK ──OTLP──> Alloy ──OTLP/HTTP──> Loki ──LogQL──> Grafana
Trace：应用 OTel Trace SDK ──OTLP──> Alloy ──OTLP──> Tempo ──TraceQL──> Grafana
```

Grafana 负责查询和展示，不是这三类数据的存储。不要说"应用把指标直接送到 Grafana"。

## 五、必要理论

### 5.1 OpenTelemetry 提供什么

OpenTelemetry 提供 API、SDK、自动埋点库、语义约定、OTLP 协议和 Collector 组件。它负责生成、处理和传输遥测数据，不是长期查询后端。

- API：业务代码创建 Span、记录事件或日志时使用的接口。
- SDK：采样、处理、批量和导出数据的实现。
- 自动埋点：自动为 FastAPI、HTTPX 等库创建通用 Span。
- OTLP：在 SDK、Collector、后端之间传输信号的协议。
- Alloy：本课程的 OTel Collector 发行版，接收、处理、路由和导出数据。
- Loki/Tempo：保存并查询日志/Trace 的后端。

### 5.2 Trace 与 Span

Trace 表示一次请求的完整因果路径；Span 表示其中一个有开始、结束和上下文的工作单元。

本项目一次成功结算通常包含：

```text
订单前台 HTTP 服务端 Span
├── 检查库存（手工 Span）
│   └── HTTPX 客户端 Span
│       └── 库存服务 HTTP 服务端 Span
└── 创建订单（手工 Span）
```

常用字段：

| 字段 | 用途 | 示例 |
|---|---|---|
| Trace ID | 标识整条链路，通常为 32 个十六进制字符 | `4bf92f...` |
| Span ID | 标识一个 Span，通常为 16 个十六进制字符 | `00f067...` |
| Parent Span ID | 指向直接父 Span | HTTP 客户端 Span 的 ID |
| Span Name | 稳定的操作名称 | `检查库存` |
| Span Kind | server/client/internal 等角色 | `SERVER` |
| Status | unset/ok/error | `ERROR` |
| Attribute | 查询和解释 Span 的键值 | `product.sku=BOOK-001` |
| Event | Span 内发生的时点事件 | exception |

Span 名称必须稳定。不要把订单号拼入名称，例如 `创建订单-<uuid>` 会制造无界名称集合；订单号应是 Span Attribute。

### 5.3 Resource 与请求属性

Resource 描述"谁产生数据"，通常在进程生命周期内稳定：

- `service.name=订单前台`
- `service.namespace=可观测课堂`
- `service.instance.id=<容器实例>`
- `deployment.environment.name=培训环境`

Span Attribute 描述"这次操作发生了什么"：

- `product.sku=BOOK-001`
- `order.id=<订单号>`
- `inventory.delay_ms=57`

不要把每次请求才变化的订单号、用户 ID 放进 Resource。

### 5.4 Context 传播

跨服务链路依赖上下文传播。W3C `traceparent` 头携带 Trace ID、父 Span ID 和采样标志。

本项目中：

- FastAPI 自动埋点从入站请求提取 Context；
- HTTPX 自动埋点把当前 Context 注入出站请求；
- 库存服务提取后创建同一 Trace 下的服务端 Span。

如果两个服务都有 Span，但 Trace ID 不同，优先检查传播和异步上下文，不要先怀疑 Tempo 查询。

### 5.5 日志与 Trace 关联

日志必须在当前 Span 的上下文中产生，SDK/桥接器才能写入有效的 `trace_id` 和 `span_id`。

推荐字段：

```text
timestamp、severity、body、service.name、trace_id、span_id、业务字段
```

`trace_id`、`span_id`、`order_id`、`user_id` 都是高基数字段。在 Loki 中它们应成为 Structured Metadata 或普通字段，不能成为索引标签；在 Prometheus 中也不能成为指标标签。

### 5.6 自动埋点与手工埋点如何配合

自动埋点回答"HTTP 调用了谁、多久、状态如何"；手工埋点回答"业务正在检查库存还是创建订单"。推荐顺序：

1. 先启用框架和客户端自动埋点；
2. 验证传播连续；
3. 只给关键业务阶段增加手工 Span；
4. 增加有诊断价值且受控的属性；
5. 再考虑采样和成本。

### 5.7 三种采样 Profile 必须互斥

| Profile | 应用 SDK | Alloy | 适用场景 |
|---|---|---|---|
| `head-100` | ParentBased + AlwaysOn/100% | 不做 Tail Sampling | 教学、自检、短时排障 |
| `head-10` | ParentBased + TraceIdRatioBased 10% | 不做 Tail Sampling | 低成本 Head Sampling 对比 |
| `tail-errors` | ParentBased + AlwaysOn/100% | Tail Sampling 保留错误/慢 Trace | 需要看到请求结果后再决定 |

Tail Sampling 前必须让 SDK 使用 AlwaysOn/100%。应用端已经丢掉的 Span 不会到达 Alloy，Alloy 无法"补回"。同一条链路不能同时开 10% Head Sampling 和错误 Tail Sampling。

## 六、逐步实操

> 以下步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行。

### 步骤 1：读懂当前埋点代码（现在就可以做）

**操作**

```bash
sed -n '1,180p' platform/demo-app/telemetry.py
sed -n '1,180p' platform/demo-app/frontend.py
sed -n '1,180p' platform/demo-app/inventory.py
```

请在纸上或笔记中标出：

1. `TracerProvider`、`BatchSpanProcessor`、`OTLPSpanExporter`；
2. `LoggerProvider`、`BatchLogRecordProcessor`、`OTLPLogExporter`；
3. FastAPI 与 HTTPX 自动埋点；
4. `检查库存`、`创建订单` 两个手工 Span；
5. Resource 四个关键字段；
6. 日志格式器写入 `trace_id`/`span_id` 的位置。

**预期结果**

你能指出"生成数据""传播上下文""导出数据"分别由哪段代码负责。注意：`PeriodicExportingMetricReader` 是 OTLP Metrics 对比实现，不是本课要求的指标主链路；Prometheus Client 的 `/metrics` 才是默认指标主线。

**看不到时怎么办**

- 文件不存在：确认处于仓库根目录；这些文件当前位于 `platform/demo-app/`（OpenSearch 选修课程环境目录），课程规划实施时会复制改造到 `platform-lgtm/`，本课代码阅读不受影响。
- 看不懂 Python：只读注释和关键类名，本课重点是理解职责，不是重写代码。

### 步骤 2：启动环境并通过实时性自检

**操作**

```bash
bash platform-lgtm/scripts/start.sh
bash platform-lgtm/scripts/verify-live-data.sh
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

七项实时性自检全部通过：Prometheus 有 60 秒内的新指标、Loki 有 60 秒内的新日志、Tempo 两分钟内能搜到订单前台 Trace、从最新日志提取的 `trace_id` 能在 Tempo 查到同一 Trace。

**看不到时怎么办**

- 首次启动等待 1—3 分钟再运行自检；
- 用 `docker compose -f platform-lgtm/compose.yaml ps` 找到非 `Up`/非 `healthy` 服务；
- 用 `docker compose -f platform-lgtm/compose.yaml logs --tail=100 alloy` 检查 OTLP 接收与导出失败；
- 此时 `platform-lgtm/` 目录不存在属于正常现状，不是启动失败，先学习课程规划第十一节。

### 步骤 3：确认实时流量与健康基线

**操作**

```bash
curl -fsS http://localhost:8081/admin/chaos
curl -fsS -X POST 'http://localhost:8080/api/checkout?sku=TEAM04-BOOK'
```

**预期结果**

第一条返回基线 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`；第二条返回 HTTP 201 的订单 JSON。基线失败率为 0%，持续 503 说明环境不在 `baseline` 场景。

**看不到时怎么办**

- SKU 必须是 3—20 位大写字母、数字或连字符；
- 若连续失败，执行 `bash platform-lgtm/scripts/scenario baseline`，再试数次；
- 若连接失败，先检查 8080、8081 端口和容器状态。

### 步骤 4：证明 Prometheus 指标不依赖 Trace 后端

**操作**

```bash
curl -fsSG http://localhost:9090/api/v1/query \
  --data-urlencode 'query=sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))'
```

**预期结果**

结果值大于 0。该指标由 Prometheus 从应用 `/metrics` 拉取，不要求日志或 Trace 成功写入 Loki/Tempo。

**看不到时怎么办**

结果为空时先看 `http://localhost:9090/targets` 中应用 Target 是否为 UP，再确认 k6 或手工流量仍在产生。

### 步骤 5：在 Tempo 查看最新 Trace 并确认字段

**操作**

1. 在 Grafana 打开 Explore，选择 **Tempo** 数据源，时间范围最近 5 分钟：

```traceql
{ resource.service.name = "订单前台" }
```

2. 打开最新 Trace，记录一个 Trace ID，并观察各 Span 的服务名、Span 名、Span ID、父 ID、Kind 与状态字段。

**预期结果**

能看到订单前台服务端、检查库存、HTTPX 客户端、库存服务端和创建订单等 Span；最新 Trace 的起始时间不超过 60 秒。

**看不到时怎么办**

- 查询为空时先确认选中 Tempo、时间范围正确，再看 Alloy 接收/导出指标；不要先修改 TraceQL。
- 只看到部分 Span：展开 Span 详情，检查 Parent Span ID 是否指向另一个服务。

### 步骤 6：用 Trace ID 还原父子关系

**操作**

把上一步的 Trace ID 替换到查询中：

```traceql
{ trace:id = "<TRACE_ID>" }
```

按开始时间排序查看全部 Span。

**预期结果**

同一 Trace 中同时出现订单前台和库存服务 Span；客户端/服务端调用及手工 Span 构成连续父子关系。

**看不到时怎么办**

- 只有一侧服务：检查 HTTPX/FastAPI 自动埋点是否启用；
- 两侧 Trace ID 不同：检查 `traceparent` 注入/提取，不要先怀疑 Tempo；
- Trace 已被采样丢弃：核心自检应使用 `head-100` Profile，见步骤 9。

### 步骤 7：用同一 Trace ID 在 Loki 找日志

**操作**

1. 在 Trace 详情使用 **Logs for this span**（Trace to logs）；
2. 或复制 Trace ID，在 Explore 选择 **Loki** 执行：

```logql
{service_name="订单前台"} | trace_id="<TRACE_ID>"
```

**预期结果**

找到同一请求的库存查询和订单日志；日志 `trace_id` 与 Trace 一致，且是 Structured Metadata/字段过滤，不在 `{...}` 索引选择器里。

**看不到时怎么办**

- 查不到时先从最新日志确认 `trace_id` 字段位置；
- 在 Span 外产生的启动日志没有 Trace ID 是正常的；
- 若控制台 JSON 有 Trace ID 但 OTel 日志没有，检查 `LoggingHandler` 是否绑定正确的 `LoggerProvider`。

### 步骤 8：注入一次可见错误

**操作**

```bash
bash platform-lgtm/scripts/scenario error-inventory
curl -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM04-FAIL'
```

重复几次直到出现 503，然后按步骤 5—7 找到错误 Trace 和关联日志。完成后立即恢复：

```bash
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

库存 Span 和订单前台的"检查库存"Span 能提供错误证据；日志出现"库存查询被故障注入中断"或"结算失败"。场景切换会在 Grafana 中留下 Annotation，能对齐异常与变更时间。

**看不到时怎么办**

25% 失败率是概率，不保证第一次失败。不要把持续重试产生的多条请求误认为同一 Trace。

### 步骤 9：验证三种采样模式

**操作**

依次切换 `trace-sampling` 场景下的三个互斥 Profile，每个持续 5 分钟并记录：请求数、原生 Prometheus 请求指标、Tempo Trace 数、错误 Trace 命中率：

```bash
bash platform-lgtm/scripts/scenario trace-sampling --profile head-100
bash platform-lgtm/scripts/scenario trace-sampling --profile head-10
bash platform-lgtm/scripts/scenario trace-sampling --profile tail-errors
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- `head-100`：用于实时性验收，Trace 最完整；
- `head-10`：Trace 约按比例减少，Prometheus 原生指标不应同步减少；
- `tail-errors`：应用端 AlwaysOn，Alloy 观察完整 Trace 后优先保留错误/慢 Trace。

**看不到时怎么办**

Tail Sampling 下错误 Trace 大量缺失时，先确认应用没有继续使用 10% Head Sampler，再确认同一 Trace 的 Span 是否被路由到同一 Alloy 实例。

### 步骤 10：OTLP Metrics 对比小实验（30 分钟）

**操作**

按课程规划单独打开应用 OTLP Metrics 导出（对比实验开关），观察应用 → Alloy → Prometheus 的推送/转换链路 10 分钟后关闭。

**预期结果**

能看到同一指标经 Push 链路进入 Prometheus，与 `/metrics` Pull 链路的故障边界、temporality 和重复序列风险不同。主课程后续仍使用 Prometheus 原生拉取，**不同时保留两份同名指标**。

**看不到时怎么办**

若同名指标出现两套标签或重复序列，先检查 Prometheus Pull 与 OTLP Metrics 是否被同时当成主链路——这正是本实验要观察的风险。

## 七、独立练习

不看参考答案，完成以下任务：

1. 手工发起一个 SKU 为 `TEAM04-LAB` 的结算请求。
2. 找到它所属 Trace，画出至少四个 Span 的父子关系。
3. 从 Trace ID 找到同一请求的日志。
4. 注入故障，找出一条 503 Trace 的第一个错误 Span。
5. 说明 `order.id` 应放在 Resource、Span Attribute、Loki 索引标签还是 Structured Metadata。
6. 设计"保留所有错误 Trace，并抽样一部分成功 Trace"的采样链路，写清 SDK 和 Alloy 各自的采样设置。
7. 解释停止 Trace 后端后，为什么 `demo_http_requests_total` 仍应继续增长。

## 八、参考答案

1. 请求响应会返回订单号；用请求时间、SKU/日志字段和最新 Trace 缩小范围。
2. 典型关系是订单前台服务端 → 检查库存 → HTTPX 客户端 → 库存服务端；创建订单是订单前台下的另一个业务 Span。
3. 在 Loki 用 `{service_name="订单前台"} | trace_id="<TRACE_ID>"` 过滤 Structured Metadata 中的 `trace_id`。
4. 库存服务端 Span 通常最先记录故障；上游客户端和业务 Span 随后体现传播后的错误。以实际时间和状态为准。
5. `order.id` 是请求级业务属性：适合 Span Attribute 和日志 Structured Metadata，不是 Resource，也不是 Loki/Prometheus 索引标签。
6. SDK 使用 ParentBased + AlwaysOn；Alloy 使用单一 Tail Sampling 处理器，错误策略保留错误 Trace，再用概率策略保留部分其他 Trace。不要同时启用 10% Head Sampling。
7. 原生指标由应用 `/metrics` 暴露、Prometheus 主动拉取；它不依赖 OTLP Trace 是否成功写入后端。

## 九、过关检查

只有全部满足才算过关：

- [ ] 能口述 OpenTelemetry 不负责长期存储。
- [ ] 能分清 Resource 与 Span Attribute。
- [ ] 能找到订单前台和库存服务同一 Trace ID。
- [ ] 能从 Trace ID 找到关联日志。
- [ ] 能说明日志/Trace 优先 OTel、指标默认 Prometheus Pull。
- [ ] 没有把 Trace ID、订单 ID 设计成指标/Loki 索引标签。
- [ ] 能写出三种互斥采样 Profile。
- [ ] 能说明 Tail Sampling 前为什么必须 AlwaysOn。

## 十、环境恢复

恢复环境：

```bash
bash platform-lgtm/scripts/scenario baseline
curl -fsS http://localhost:8081/admin/chaos
bash platform-lgtm/scripts/verify-live-data.sh
```

**预期结果**

故障率恢复为 0%、延迟 20—80 ms，七项实时性自检通过。

停止环境会保留数据卷；不要使用 `docker compose down -v`，除非你明确要删除所有课堂数据卷。

## 十一、延伸学习

- [OpenTelemetry 概览](https://opentelemetry.io/docs/what-is-opentelemetry/)
- [OpenTelemetry Context 传播](https://opentelemetry.io/docs/concepts/context-propagation/)
- [OpenTelemetry 采样](https://opentelemetry.io/docs/concepts/sampling/)
- [Python 传播配置](https://opentelemetry.io/docs/languages/python/propagation/)
- 下一课：[Alloy 采集管道与可靠性](05-Alloy采集管道与可靠性.md)

完成本课后，你不应只会"看到一条 Trace"，而应能证明：这条 Trace 来自哪个服务、上下文如何传播、日志如何关联、采样发生在哪里，以及指标为什么仍走独立的 Prometheus 主链路。

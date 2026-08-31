# 第 6 课：Loki 日志与 LogQL

> 本课解决的问题：一条 OTel 日志进入 Loki 后变成了什么；怎样用 LogQL 从"最新日志"一路查到"每分钟错误数"和"同一条 Trace"；以及为什么 Trace ID、订单号永远不能变成 Loki 索引标签。
>
> 环境状态：本课属于 LGTM 核心课程，使用 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节；理论部分现在就可以学。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 Loki 的 Stream、Label、Chunk、Index、Structured Metadata 与 24 小时保留策略分别是什么。
2. 解释 OTel Resource/Scope/LogRecord 属性如何映射到 Loki，以及为什么只有低基数 Resource 可以做索引标签。
3. 用 LogQL 的 Stream Selector、行过滤、Parser、Label Filter 查询实时日志。
4. 用 `trace_id` 筛选同一请求的日志，且不把它写进 `{}` 索引选择器。
5. 从错误日志提取字段，按服务聚合每分钟错误数量（Metric Query 与 Unwrap 入门）。
6. 用 `log-storm` 场景比较宽/窄时间范围查询的成本差异，理解摄入成本、日志级别、采样、脱敏与审计。
7. 建立"错误日志率"面板和一条持续错误日志告警，并说明为什么日志告警不能替代所有指标。
8. 配置 Loki Derived Field，从最新错误日志在两次点击内到达对应 Tempo Trace。
9. 审核标签基数、删除危险标签，并验证不再继续创建新的高基数 Stream。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 60 分钟 |
| 逐步实操（含场景切换观察） | 180 分钟 |
| 独立练习 | 60 分钟 |
| 验收、恢复与复盘 | 60 分钟 |
| 合计 | 约 6 小时 |

## 三、前置知识

开始前请确认你已经完成：

- 第 1 课：会启动 `platform-lgtm/` 环境、运行 `verify-live-data.sh`、在 Explore 中使用三个数据源。
- 第 4 课：知道 OTel 的 Resource、LogRecord、`trace_id`/`span_id`、`severity_text` 字段，知道日志走 OTel、指标走 Prometheus Pull。
- 第 5 课（建议）：知道日志链路是"应用 OTel Log SDK → Alloy → Loki 原生 OTLP 接口 `http://loki:3100/otlp`"。
- 会用 `curl`；知道 `baseline` 场景是 6 RPS、0% 人工失败、库存延迟 20—80 ms。

本课的数据契约（来自课程规划 4.3/4.4 节，先记下来再动手）：

- Loki 索引标签**只有** `service_name`（由 Resource 的 `service.name` 映射而来，OTLP 映射把点转下划线）。
- `trace_id`、`span_id`、`order_id`、`service.instance.id`、`k8s.pod.name` 一律是 Structured Metadata 或普通字段，**严禁**做索引标签。
- Loki 使用 TSDB store、schema v13、24 小时 index period、24 小时保留并启用 `allow_structured_metadata: true`，配置在 `platform-lgtm/loki/config.yaml`。
- Grafana 三个数据源 UID 分别是 `prometheus`、`loki`、`tempo`；Tempo 侧 TraceQL 写 `{ resource.service.name = "订单前台" }`，Loki 侧写 `{service_name="订单前台"}`。

## 四、必要理论

### 4.1 一条日志进入 Loki 后变成了什么

```text
OTel LogRecord 到达 Loki 原生 /otlp 入口后：

索引标签（本课只有 service_name）
        │ 决定
        ▼
Stream ── 同一标签集合下的一条日志流
   │
   ├── 日志行按时间追加进 Chunk（一段时间内的压缩数据块）
   │
   └── 标签值写入 Index（倒排索引），正文不写索引

超过保留期（本课 24 小时）的 Chunk 由 Compactor 删除
```

| 概念 | 是什么 | 本课中的例子 | 与成本的关系 |
|---|---|---|---|
| Stream | 一组唯一索引标签集合下的日志流 | `{service_name="订单前台"}` | Stream 数量 = 标签组合数量 |
| Label（索引标签） | 参与 Stream 定义、写入索引的键值 | `service_name` | 只能放低基数字段 |
| Chunk | 一个 Stream 在一段时间内的压缩日志块 | 最近 5 分钟订单前台日志 | 决定一次查询要扫描多少数据 |
| Index | 标签值到 Chunk 位置的倒排索引 | TSDB store、schema v13、24h index period | 写放大随标签基数增长 |
| Structured Metadata | 随每行存储、可过滤但不进索引 | `trace_id`、`severity_text` | 过滤要扫描 Chunk，但不制造 Stream |

课堂保留策略在 `platform-lgtm/loki/config.yaml` 中显式配置（示意，实施后以实际文件为准）：

```yaml
limits_config:
  retention_period: 24h
  allow_structured_metadata: true
schema_config:
  configs:
    - from: 2026-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index:
        prefix: index_
        period: 24h
compactor:
  retention_enabled: true
  delete_request_store: filesystem
```

要点：保留期不是口头建议，而是配置验收项。实时流量会让数据无限增长，没有 Compactor 保留策略的 Loki 最终会写满磁盘。

### 4.2 OTel 属性如何映射到 Loki

OTLP 的 Resource 属性名带点，Loki 标签名不允许点，映射时**点转下划线**：

| OTel 来源 | 例子 | Loki 中的位置 | 说明 |
|---|---|---|---|
| Resource 属性（低基数） | `service.name=订单前台` | 索引标签 `service_name` | 本课唯一的索引标签 |
| Resource 属性（实例类字段） | `service.instance.id`、`k8s.pod.name` | 显式降为 Structured Metadata | 默认映射会把它们变标签；实例/Pod 一变就产生新 Stream，必须降级 |
| LogRecord 字段 | `trace_id`、`span_id`、`severity_text`、`severity_number` | Structured Metadata | 高基数或通用字段 |
| LogRecord 业务属性与正文 | `order_id`、`sku`、日志消息 | 普通字段或正文 | 查询时用 Parser 提取 |

对应的映射示意（实施后以实际配置为准）：

```yaml
otlp_config:
  resource_attributes:
    attributes_config:
      - action: index_label
        attributes: [service.name]
      - action: structured_metadata
        attributes: [service.instance.id, k8s.pod.name]
      # 其余 Resource 属性按课程契约丢弃或降为 Structured Metadata
```

### 4.3 为什么低基数可以做标签、Trace ID 不行

- 每个**新的标签值组合**产生一个新 Stream；新 Stream 意味着新的索引项和新的 Chunk 序列。
- `service_name` 只有两个值，全局只有个位数 Stream，索引极小。
- `trace_id` 每个请求一个值：把它变成索引标签，就是"每个请求一个 Stream"。索引写放大、内存膨胀、Chunk 碎片化（每个 Chunk 只有一两行）、标签值列表爆炸，全部随之而来。
- `order_id`、用户 ID 同理。基数治理的边界不是"现在流量小没事"，而是"这个字段的取值域是否随业务增长"。
- Structured Metadata 同样支持精确过滤：`| trace_id="..."` 不建索引，只扫描限定时间范围内的 Chunk——精确查询本来就必须限定时间范围，所以它没有损失。
- 整改映射只影响**新数据**：历史 Stream 已写入索引，在查询窗口和 24 小时保留期内仍会存在。课程通过标准的一票否决项就包括把 Trace ID/订单号设计成索引标签（课程规划 10.2）。

### 4.4 LogQL 的六个组成部分

| 部分 | 语法 | 作用 | 本课例子 |
|---|---|---|---|
| Stream Selector | `{...}` | 用索引标签选出 Stream | `{service_name="订单前台"}` |
| 行过滤 | `\|=` `!=` `\|~` `!~` | 匹配日志正文 | `\|= "库存"` |
| Parser | `\| json`、`\| logfmt`、`\| pattern` | 把正文解析成字段 | `\| json` |
| Label Filter | `\| 字段 运算符 值` | 对解析字段和 Structured Metadata 比较 | `\| severity_text="ERROR"` |
| 范围聚合 + Unwrap | `[1m]` 与 `unwrap` | 把日志转成数值序列 | `unwrap latency` |
| Metric Query | `count_over_time`、`sum by`、`rate`、`quantile` | 对序列做聚合运算 | `sum by (service_name) (...)` |

把它们串起来的例子：

```logql
sum by (service_name) (
  count_over_time(
    {service_name=~"订单前台|库存服务"} | severity_text="ERROR" [1m]
  )
)
```

从左到右：`{}` 选出两个 Stream → Label Filter 只留错误行 → `count_over_time` 统计每分钟行数 → `sum by (service_name)` 按服务分开聚合。注意 `severity_text` 是 Structured Metadata，所以写在 `{}` **之外**；只有索引标签才允许写进 `{}`。

### 4.5 摄入成本、查询范围、日志级别、采样、脱敏与审计

- **摄入成本** = 行数 × 平均大小。降低它的手段是控制级别、控制字段数量和保留策略，而不是削减索引。
- **查询范围**：时间范围是第一道防线——它决定了要扫描多少 Chunk；行过滤和 Label Filter 都要扫行，范围越宽越贵。
- **日志级别**：DEBUG 日志量大价值低；`log-storm` 场景就是"每请求多条调试日志"的放大演示，生产环境通常只发 WARN 及以上。
- **采样**：高量低价值日志（DEBUG）适合采样；错误日志**不能采样**——丢了错误行就丢了根因证据，与第 4 课 `tail-errors` 保留错误 Trace 是同一个思路。
- **脱敏**：敏感字段应在 Alloy 处理管道删除（第 5 课能力），不进后端；不要把脱敏当成查询端的显示问题。
- **审计**：Loki 支持查询日志审计；配合 Grafana 权限（第 10 课）控制谁能查、查了什么。

### 4.6 日志告警的适用场景，以及为什么不能替代所有指标

| 用日志告警合适 | 用指标告警更合适 |
|---|---|
| 错误日志频率持续偏高 | 延迟分位数、SLO 燃烧率 |
| 某条具体错误消息出现（如"库存接口超时"） | 资源使用、饱和度 |
| 日志断流（本应持续产生却没有） | 容量与趋势 |

原因：指标在**写入时已经聚合**，告警评估只做轻量计算；日志告警每次评估都要扫描 Chunk，成本随日志量线性增长；延迟问题更是早已被 Histogram（`demo_http_request_duration_seconds_bucket`）量化。本课建立的是 Grafana-managed 告警规则（状态机 Normal/Pending/Alerting/Recovering，第 8 课再接通知），用日志捕捉"错误在持续"这个模式，而不是把日志当指标库用。

### 4.7 本课术语速查

- **基数**：一个字段可能取值的数量；`service_name` 是低基数，`trace_id` 是高基数。
- **索引标签**：写入 Index、决定 Stream 的标签；加一个高基数标签 = 批量制造新 Stream。
- **Structured Metadata**：随日志行存储、不建索引、可用 Label Filter 过滤的元数据。
- **保留期**：数据自动删除的时限；本课 24 小时，由 Compactor 执行。
- **Parser**：把日志正文拆成可过滤字段的解析器（`json`、`logfmt`、`pattern`）。
- **Unwrap**：把日志字段或正文转成数值，交给范围聚合和分位数计算。
- **Derived Field**：Grafana 从日志行字段生成外部链接的机制，本课用于跳 Tempo。
- **采样**：按规则只保留部分数据；错误日志和错误 Trace 通常不采样。

## 五、逐步实操

> 以下所有步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行；不要用仓库现有的 `platform/`（OpenSearch 版）环境替代本课环境。
>
> 每一步都用实时数据验证：不接受预制截图，只接受"刚刚发生的日志"作为证据。每次场景切换都会写入 Grafana Annotation（含 `scenario_id` 与操作者），请养成在 Explore 里对照 Annotation 的习惯。

### 步骤 0：开场恢复基线并运行实时性自检

**操作**

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期结果**

- 自检七项全部通过；其中第 2 项"Loki 最新业务日志不超过 60 秒"是本课的主角。
- chaos 返回 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`——健康基线 0% 失败。

**看不到时怎么办**

- 自检失败：按第 1 课步骤 4 的顺序排查（应用 → Prometheus → Alloy → Loki/Tempo）。
- chaos 显示非 0 失败率：有人正在做实验，重新执行 `scenario baseline` 后复查。

### 步骤 1：Explore 查询实时日志（对应课程实操 1）

**操作**

1. 浏览器打开 <http://localhost:3001> → **Explore** → 数据源选 **Loki**。
2. 时间范围设为"最近 5 分钟"，自动刷新 5 秒。
3. 执行：

```logql
{service_name="订单前台"}
```

4. 再执行 `{service_name="库存服务"}`，并打开标签浏览器观察可用标签。

**预期结果**

- 两条 Stream 都在**持续产生新日志**：baseline 约 6 RPS 结算 + 每笔一次库存调用，每分钟合计数百行，最新时间戳不断逼近当前时间。
- 标签浏览器里索引标签只有 `service_name`，取值只有"订单前台"和"库存服务"两个。

**看不到时怎么办**

- 结果为空：先运行 `verify-live-data.sh` 区分"Loki 无新数据"还是"Grafana 查询失败"；前者看 `alloy` 日志，后者检查 Loki 数据源配置。
- 时间戳停留在过去：摄入中断，回到第 5 课的管道检查顺序（Alloy 队列指标、loki 容器状态）。
- 标签浏览器里出现 `trace_id`：映射配错了，直接跳到步骤 9 整改。

### 步骤 2：按严重级别筛选错误日志，观察 error-inventory 前后速率（实操 2）

**操作**

1. baseline 下执行并记下结果条数：

```logql
{service_name=~"订单前台|库存服务"} | severity_text="ERROR"
```

2. 切换场景：

```bash
bash platform-lgtm/scripts/scenario error-inventory
```

3. 回到 Explore（最近 5 分钟）持续观察 2—3 分钟；同时打开 Annotations，查看场景切换记录。
4. 恢复：

```bash
bash platform-lgtm/scripts/scenario baseline
```

5. 再查一次，确认错误日志归零。

**预期结果**

- baseline：错误日志为 0（0% 人工失败契约；"健康基线有少量错误"是错误认知）。
- error-inventory（库存 25% 失败）：错误日志从 0 跃升到每分钟几十条（量级约 6 RPS × 25% × 60 秒），订单前台同时出现"库存查询失败/结算失败"类错误日志。
- 每次场景切换各出现一条 Annotation；恢复 baseline 后错误日志回到 0。

**看不到时怎么办**

- baseline 下仍见错误：先 `curl http://localhost:8081/admin/chaos` 确认失败率 0.0，再观察一分钟。
- 切换后无变化：查看 `scenario` 脚本输出与 Annotation，确认场景真的生效。
- 错误数明显低于估算：25% 是概率，短窗口有波动，观察 1 分钟以上再下结论。

> 为什么：`severity_text` 是 Structured Metadata，所以写在 `{}` 之外。如果 `{service_name="订单前台",severity_text="ERROR"}` 也能出结果，说明严重级别被错配成了索引标签——这也是本课要治理的对象。

### 步骤 3：展开一条 OTel 日志，区分三种字段（实操 3）

**操作**

1. 在步骤 2 的查询结果中点击任意一条日志行，展开详情。
2. 依次核对三个区域：Labels（索引标签）、Fields / Structured Metadata、正文。
3. 记录一条错误日志的完整字段清单，特别是 `trace_id` 的值（下一步要用）。

**预期结果**

- Labels 区只有 `service_name`（可能有 Loki 自身内部字段）——没有 `trace_id`、`order_id`。
- Fields 区能看到 `trace_id`、`span_id`、`severity_text`、`severity_number`、`service.instance.id` 等 Structured Metadata，以及解析出的 `order_id`、`sku` 等业务字段。
- 正文是可读的消息文本。

**看不到时怎么办**

- 找不到 `trace_id`：先确认这条日志来自 OTel SDK（OTLP 路径）；启动日志等不在 Span 内的日志没有 Trace ID 是正常的。
- `severity_text` 出现在 Labels 区：映射与契约不符，检查 `platform-lgtm/loki/config.yaml`，并按步骤 9 处理。
- 看不到解析字段：打开 Options 的 Detected fields，或直接给查询加 `| json`。

### 步骤 4：用 Trace ID 筛选同一请求日志（实操 4）

**操作**

1. 复制步骤 3 记录的错误日志 `trace_id`，执行（替换成你的值）：

```logql
{service_name="订单前台"} | trace_id="<TRACE_ID>"
```

2. 想用自己的请求也行：

```bash
curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM06-BOOK'
```

然后在 Loki 执行 `{service_name="订单前台"} |= "TEAM06-BOOK"` 找到这笔请求的日志，复制其 `trace_id` 再执行上面的查询。

3. 记录同 `trace_id` 下的多条日志与各自 `span_id`。

**预期结果**

- 返回同一请求的多条日志：`trace_id` 相同、`span_id` 不同（对应不同 Span）。
- 时间范围覆盖该请求时，结果精确到这一笔请求，与 k6 流量互不混淆。
- （可选交叉验证）在 Tempo 用 `{ resource.service.name = "订单前台" }` 找到同一 Trace，确认关联——第 7 课将系统练习双向跳转。

**看不到时怎么办**

- 查询为空：确认过滤写在 `{}` 之外、时间范围覆盖请求时间、`trace_id` 复制完整（32 位十六进制）。
- 如果 `{trace_id="..."}` 也能执行：说明 Trace ID 被错配成了索引标签，这是课程通过标准的一票否决项（课程规划 10.2），立即记录并在步骤 9 整改。
- 手工请求 422：SKU 必须匹配 `[A-Z0-9-]{3,20}`，使用 `TEAM06-BOOK`。
- `|= "TEAM06-BOOK"` 查不到：按请求时间直接翻最近日志，展开后用 Detected fields 核对 SKU 的实际存储位置（若是解析字段，改用 `| json | sku="TEAM06-BOOK"`）。

### 步骤 5：提取字段并按服务聚合每分钟错误数量（实操 5）

**操作**

1. 解析正文看字段：

```logql
{service_name=~"订单前台|库存服务"} | json
```

2. 聚合每分钟错误数：

```logql
sum by (service_name) (count_over_time({service_name=~"订单前台|库存服务"} | severity_text="ERROR" [1m]))
```

3. 在 Prometheus 中执行 5xx 速率作对照：

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[1m]))
```

4. 分别在 baseline 与 error-inventory 下执行第 2 条，观察曲线变化。

**预期结果**

- `| json` 后 Detected fields 出现 `order_id`、`sku` 等字段（以实际日志为准）。
- 聚合查询 baseline 下为 0；error-inventory 下"库存服务"每分钟几十条，订单前台也出现错误序列。
- 日志错误速率与 Prometheus 5xx 速率同升同降：指标回答"错了多少"，日志回答"错的具体是什么、哪个订单"。

**看不到时怎么办**

- 聚合结果为空：先按步骤 3 核对 `severity_text` 的实际值与大小写。
- 与 5xx 曲线对不上：两者粒度不同（日志即时、指标按抓取与窗口聚合），用 1 分钟以上窗口比较。
- 想按 `sku` 或 `order_id` 聚合：查询期分组不写索引，成本可控，可以做；但把它变成索引标签就是步骤 9 的错误示范。

### 步骤 6：log-storm 下比较宽/窄范围查询代价（实操 6）

**操作**

1. 记录 baseline 摄入速率：

```bash
curl -s http://localhost:3100/metrics | grep -E 'loki_distributor_(lines|bytes)_received_total'
```

或在 Prometheus 查询 `sum(rate(loki_distributor_lines_received_total[1m]))`。

2. 切换场景：

```bash
bash platform-lgtm/scripts/scenario log-storm
```

3. 在 Explore 对同一条查询 `{service_name="订单前台"}` 分别以"最近 24 小时"和"最近 5 分钟"执行两次，打开 **Stats**（统计）开关，记录 Processed rows（处理行数）、Chunks 与耗时。
4. 观察摄入速率上升情况，恢复 baseline。

**预期结果**

- log-storm 下摄入行数速率明显高于 baseline（每请求额外多条 DEBUG 日志）。
- 宽范围查询扫过的 Chunk 数与行数比窄范围多一个量级以上，耗时更高；窄范围同样实时、代价更小。
- Stats 给出的是**实测数据**，这就是"时间范围是日志查询第一道防线"的直接证据。

**看不到时怎么办**

- 指标名为空：`curl -s http://localhost:3100/metrics | grep distributor` 核对当前版本真实指标名，不要凭记忆猜。
- 两次查询耗时差异不大：场景刚注入，宽范围内新日志占比还低；观察 5 分钟再比一次。
- 没有 Annotation：场景脚本或 Annotation 配置有问题，记录并反馈讲师。

### 步骤 7：建立"错误日志率"面板与持续错误日志告警（实操 7）

**操作**

1. 新建 Dashboard"第 6 课：日志摄入与查询"，添加三个面板：

- 面板 1"错误日志率"（数据源 Loki）：

```logql
sum by (service_name) (count_over_time({service_name=~"订单前台|库存服务"} | severity_text="ERROR" [$__interval]))
```

- 面板 2"日志摄入行数速率"（数据源 Prometheus，指标名以实际 /metrics 为准）：

```promql
sum(rate(loki_distributor_lines_received_total[$__interval]))
```

- 面板 3"Loki 查询耗时 P95"（数据源 Prometheus）：

```promql
histogram_quantile(0.95, sum by (le) (rate(loki_request_duration_seconds_bucket[$__interval])))
```

2. Alerting → Alert rules → 新建 Grafana-managed 规则：

- 名称：`持续错误日志（第 6 课）`
- Query A（数据源 Loki）：`sum(count_over_time({service_name=~"订单前台|库存服务"} | severity_text="ERROR" [1m]))`
- Reduce：Last（Strict）；Threshold：`> 0`；评估每 1 分钟，**For 5 分钟**（持续 5 分钟才触发）。
- No Data 处理：把"无数据处理"设为 **OK**——这是有意选择：基线期错误日志本来就该没有，无数据 = 正常（与"值为零"的区分见第 1 课）。
- 本课只验收规则状态机；Contact Point 与通知链路在第 8 课接入。

3. 观察状态：baseline 下 Normal → 执行 `scenario error-inventory` → Pending → 持续 5 分钟后 Alerting → 恢复 baseline 后回 Normal。

**预期结果**

- 面板随实时数据变化：错误日志率在 baseline 下显示 No data（零错误没有序列，正常），error-inventory 下出现两条服务序列；摄入速率随 log-storm 上升。
- 告警完整走一遍 Normal → Pending → Alerting → Normal。场景注入约 1—2 分钟后进入 Pending（1 分钟窗口填满），再持续 5 分钟后 Alerting；恢复后约 1 分钟回 Normal。
- Annotation 与告警状态历史可以对齐到同一时间轴。

**看不到时怎么办**

- 规则一直 Normal：检查 Reduce/Threshold 与数据源选择；先确认查询 A 本身有数据（回步骤 2）。
- 规则一直显示 No Data 而不是 Normal：检查规则的"无数据处理"是否设为 OK。
- 面板 No data 但 Explore 有数据：检查面板数据源 UID 与时间范围变量。

### 步骤 8：从日志行点击链接跳到 Tempo Trace（实操 8）

**操作**

1. Connections → Data sources → **Loki** → Derived fields → Add derived field：

- Name：`trace_id`
- Type：**Label**（Structured Metadata 的值直接用 Label 类型取；不要用 Regex 从正文里抠 ID）
- Label：`trace_id`
- Link：Internal link → Datasource：**Tempo**（UID `tempo`）→ Query：`${__value.raw}`

2. 保存后回到 Explore，切 `error-inventory` 制造新错误日志并查询。
3. 展开一条最新错误日志，点击 `trace_id` 旁的链接。

**预期结果**

- 链接打开 Tempo，展示该 `trace_id` 的完整 Trace；error-inventory 下能看到库存服务错误 Span。
- 从"看到最新错误日志"到"打开对应 Trace"共两次点击（展开日志行一次、点链接一次），满足本课"两次点击内到达"的验收。
- 这同时是实时性自检第 4 项（从日志提取 `trace_id` 到 Tempo 查到同一 Trace）的 UI 版本。

**看不到时怎么办**

- 展开后没有链接：确认 Derived field 保存成功、Type 为 Label、Label 名与结构化元数据名完全一致。
- 点击后 Tempo 查询为空：该 Trace 可能未被采样或超出保留期；`head-100` 下重试，并回顾第 4 课采样契约。
- 链接内容是一段 URL 而非 Trace ID：Type 误用了 Regex，改回 Label。

### 步骤 9：审核标签基数、删除危险标签（实操 9）

**操作**

1. baseline 下统计 Stream 数：

```logql
count(count_over_time({service_name=~"订单前台|库存服务"} [5m]))
```

2. 盘点标签与取值：

```bash
curl -s http://localhost:3100/loki/api/v1/labels
curl -s http://localhost:3100/loki/api/v1/label/service_name/values
```

3. 切换 `high-cardinality` 场景，1 分钟后重复第 1、2 步，观察新标签名出现、取值持续增长、Stream 数上升。
4. 整改：编辑 `platform-lgtm/loki/config.yaml` 的 OTLP 映射，把该危险属性从索引标签中删除（丢弃或降为 Structured Metadata 均可，按讲师实施约定），保存后重载/重启 Loki。
5. 验证：再观察 2 分钟，新 Stream 不再增长、该标签不再出现新值。**历史 Stream 在查询窗口和 24 小时保留期内仍会存在**——这是索引已写入的必然结果；需要干净对比时使用一次性 Loki 数据卷（课程规划实施约定）。
6. 完成"日志标签治理清单"：允许的索引标签（`service_name`）、禁止的（`trace_id`、`span_id`、`order_id`、用户 ID、`service.instance.id`、`k8s.pod.name`）与各自理由。
7. 恢复 baseline。

**预期结果**

- baseline 下 Stream 数是个位数（约等于服务数），`/labels` 只有 `service_name`。
- high-cardinality 下出现每请求变化的新索引标签（受控注入，具体名称以实施后的场景说明为准），Stream 数每分钟增长数百——这就是"把高基数字段做成标签"的放大效应。
- 整改后新 Stream 停止增长；历史 Stream 不消失，但不再继续产生新组合。

**看不到时怎么办**

- 第 1 步不是个位数：环境已有其他索引标签，先 `/labels` 盘点完再继续。
- 切换后无新标签：确认 `scenario high-cardinality` 生效（脚本输出 + Annotation）。
- 改配置后行为没变：确认 Loki 确实重载/重启且配置语法通过（启动日志会校验配置）。
- 历史 Stream 仍在不是整改失败：删除映射只影响新数据。

> 为什么改映射而不是改应用：处置点可以是 Alloy（删除属性）或 Loki（排除映射）；本课按契约在 Loki 侧整改，因为它直接决定"哪些字段进入索引"这一最后防线。应用侧也应避免把请求级字段塞进 Resource（第 4 课清单）。

### 步骤 10：整理五条 LogQL 与实验记录（产物）

**操作**

在学习笔记中整理以下五条，每条注明验证场景与当时的实时结果：

1. 实时日志：`{service_name="订单前台"}` —— 用途：查看最近 5 分钟新日志。
2. 错误筛选：`{service_name=~"订单前台|库存服务"} | severity_text="ERROR"` —— 用途：只保留错误行。
3. 同一请求关联：`{service_name="订单前台"} | trace_id="<TRACE_ID>"` —— 用途：按 Trace 关联日志。
4. 每分钟错误数量：`sum by (service_name) (count_over_time({service_name=~"订单前台|库存服务"} | severity_text="ERROR" [1m]))` —— 用途：按服务聚合错误速率。
5. 字段提取与过滤：`{service_name=~"订单前台|库存服务"} | json | order_id != ""` —— 用途：解析业务字段并过滤。

**预期结果**

- 五条都在 baseline 或 error-inventory 下用实时数据验证过，而不是抄写。
- 能口头指出每条里每一段属于 LogQL 的哪个组成部分（对应 4.4 的表格）。

**看不到时怎么办**

- 某条查询无结果：回到对应步骤，按"先数据、后语法"的顺序排查，不要先改查询蒙答案。

## 六、独立练习

不看参考答案，完成以下任务：

1. 写出"库存服务最近 5 分钟 WARN 及以上严重级别"的 LogQL（提示：Label Filter 支持正则）。
2. 写出订单前台最近 5 分钟"每分钟日志行数"的查询，并把查询步长改为 10 秒观察曲线变细。
3. 手工发起 SKU 为 `TEAM06-LOG` 的结算请求，找到它的 `trace_id`，写出同一请求日志的 LogQL；一句话说明为什么 `trace_id` 不能写进 `{}`。
4. 在 error-inventory 下写出按服务聚合的错误速率 LogQL，并与 Prometheus 5xx 速率对比：两者为什么一致，又各回答什么问题。
5. 在 log-storm 下用 Stats 比较 24 小时与 5 分钟范围；说明哪种日志适合采样、哪种绝不应该采样。
6. 说明"用日志告警替代指标做延迟告警"为什么是坏主意，并给出一个正确的指标 + 日志组合方案。
7. 在 high-cardinality 下用标签 API 找出危险标签；解释整改后为什么历史 Stream 依然存在。

## 七、参考答案

1. `{service_name="库存服务"} | severity_text =~ "WARN|ERROR|FATAL"`
2. `count_over_time({service_name="订单前台"}[1m])`；查询面板步长改为 10 秒即可（API 对应 `step=10s`）。步长只影响采样显示，窗口仍是 1 分钟。
3. 先 `{service_name="订单前台"} |= "TEAM06-LOG"` 找到日志并复制 `trace_id`，再执行 `{service_name="订单前台"} | trace_id="<TRACE_ID>"`。`trace_id` 每请求唯一，写成索引标签会让每个请求产生一个新 Stream，索引与 Chunk 碎片化爆炸；Structured Metadata 过滤不建索引，配合时间范围同样精确。
4. `sum by (service_name) (count_over_time({service_name=~"订单前台|库存服务"} | severity_text="ERROR" [1m]))`。两者一致是因为错误日志与 5xx 都来自同一批失败请求；指标便宜、回答"错了多少"，日志贵、回答"错在哪条消息、哪个订单"。
5. 24 小时范围扫过的 Chunk 与行数远大于 5 分钟范围。DEBUG 类高量低价值日志适合采样；ERROR 日志不能采样，否则根因证据丢失（与第 4 课 tail-errors 同理）。
6. 延迟已有 Histogram 指标（`demo_http_request_duration_seconds_bucket`），指标写入时已聚合，告警评估轻量；日志告警每次评估都要扫描 Chunk，成本随日志量线性增长。正确组合：指标告警发现延迟异常 → 日志与 Trace 定位根因。
7. `curl -s http://localhost:3100/loki/api/v1/labels` 找出每请求变化的新标签，再用 `/loki/api/v1/label/<名称>/values` 观察取值膨胀。整改映射后新 Stream 停止增长；历史 Stream 已写入索引，保留期（24 小时）内仍存在，干净对比用一次性数据卷。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能解释 Stream、Label、Chunk、Index、Structured Metadata 与 24 小时保留策略。
- [ ] 我能说出 OTLP 映射点转下划线、`service.name` → `service_name`，以及 `service.instance.id`、`k8s.pod.name` 为什么必须降为 Structured Metadata。
- [ ] 五条 LogQL 全部在实时数据上验证过，并能口述每段的用途。
- [ ] 我没有把 `trace_id`、`order_id`、用户 ID 写进 `{}` 或配置成索引标签。
- [ ] error-inventory 前后，错误日志速率从 0 上升并恢复为 0。
- [ ] "错误日志率"面板与持续错误日志告警完整走过 Normal → Pending → Alerting → Normal。
- [ ] 我能从最新错误日志在两次点击内到达对应 Tempo Trace。
- [ ] high-cardinality 整改后新 Stream 停止增长，并知道历史 Stream 为何仍在。
- [ ] 我能解释日志告警的适用场景，以及为什么不能替代所有指标。

## 九、恢复基线

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

同时确认：错误日志归零、告警状态回 Normal、摄入速率回到 baseline 水平、Grafana 中出现恢复 Annotation。准备继续下一课时保持环境运行；停止环境不删除命名卷，不要自行执行带 `-v` 的删除命令。

## 十、延伸阅读与下一课

- 课程规划与 Loki 契约：`docs/14-Grafana可观测全栈培训课程规划.md`（4.3/4.4 节）
- Loki 配置：`platform-lgtm/loki/config.yaml`（实施后）
- [Loki 原生 OTLP 接口与旧 Loki Exporter 的区别](https://grafana.com/docs/loki/latest/send-data/otel/native_otlp_vs_loki_exporter/)
- [Loki OTel 日志与属性映射](https://grafana.com/docs/loki/latest/send-data/otel/)
- [LogQL 查询语法](https://grafana.com/docs/loki/latest/query/)
- [Loki 保留策略](https://grafana.com/docs/loki/latest/operations/storage/retention/)
- 下一课：[第 7 课：Tempo、TraceQL、服务图与三信号关联](07-Tempo链路与TraceQL.md)

完成本课后，你不应只会"搜到一条日志"，而应能证明：这条日志属于哪个 Stream、哪些字段走了索引、哪些走了 Structured Metadata、为什么这样设计，以及它如何与指标、Trace 组成同一条证据链。

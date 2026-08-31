# 第 2 课：Prometheus 采集与指标设计

> 本课解决的问题：`/metrics` 里的指标是谁写出来的、Prometheus 怎样把它拉进自己的时间序列数据库，以及怎样设计标签才不会被自己的流量"炸"掉。
>
> 环境状态：本课属于 LGTM 核心课程，使用 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节；理论部分和两处代码阅读现在就可以做。本课不含 OpenSearch——OpenSearch/Data Prepper 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。
>
> 本课手工请求的 SKU 统一使用 `TEAM02-` 前缀（例如 `TEAM02-BOOK`），与 k6 持续使用的 `BOOK-001`、`PHONE-002`、`LAPTOP-003`、`CABLE-004` 互不混淆。健康基线的失败率是 **0%**，错误只在场景实验中出现。

## 一、学习目标

完成本课后，你应该能够：

1. 说清 Prometheus Server、Target、Service Discovery、Scrape、TSDB 与规则评估各自做什么。
2. 读懂 Exposition Format：`HELP`、`TYPE`、样本行、Histogram 的 `_bucket`/`_sum`/`_count` 与 Exemplar。
3. 对照应用代码找到指标的完整四要素：名称、类型、标签、Bucket，并说出 `route` 标签为什么必须是路由模板。
4. 在 Targets 页面验证抓取健康与最新抓取时间，并用 PromQL 查询 `up`、抓取时长和实时请求速率。
5. 用一次"Target 不可达"实验，区分 `up == 0`（抓取失败）与业务 5xx（应用失败）。
6. 读懂并接入仓库现有的 Prometheus Health Exporter，说清它的采集契约。
7. 运行 `high-cardinality` 场景定位危险标签，解释历史 Series 为何保留，完成整改并验证。
8. 完成标签预算表，能解释 `order_id`、原始 URL、错误消息为什么不能成为 Prometheus 标签。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 55 分钟 |
| 代码阅读与 /metrics 解读 | 40 分钟 |
| Targets、up 与实时查询 | 50 分钟 |
| up==0 与业务 5xx 对比实验 | 30 分钟 |
| 健康 Exporter 接入 | 55 分钟 |
| 高基数场景与整改验证 | 60 分钟 |
| 标签预算表与产物整理 | 30 分钟 |
| 独立练习与复盘 | 40 分钟 |
| 合计 | 约 6 小时 |

## 三、前置知识

开始前请确认：

- 已完成[第 1 课](01-环境与第一笔请求.md)，能独立执行 `platform-lgtm/scripts/start.sh` 和 `verify-live-data.sh`。
- 会使用 `curl`、`docker compose`，能打开 Prometheus 查询页面并执行 PromQL。
- 能读懂简单 Python（本课只要求阅读 `telemetry.py`、`frontend.py`、`inventory.py` 和 Exporter 源码，不要求会写）。
- 记得 SKU 规则：3—20 位大写字母、数字或连字符（`[A-Z0-9-]{3,20}`），本课手工请求用 `TEAM02-` 前缀。

## 四、必要理论

### 4.1 Prometheus 的采集与存储架构

Prometheus 是一个"定时拉取 + 本地时序存储 + 规则评估"的系统。课堂环境（锁定 Prometheus 3.13.2 LTS）的数据流是：

```text
Service Discovery（本课主要是 static_configs 静态配置）
        │ 得到 Target 列表（地址 + 标签）
        ▼
Scrape ──每 5 秒对每个 Target 发起 HTTP GET /metrics（Pull）
        │ 解析 Exposition Format → 按标签落到时间序列
        ▼
TSDB ──新样本先写内存 head block，每 2 小时压缩落盘为 block
        │
规则评估 ──每 evaluation_interval 评估录制规则/告警规则，结果写回 TSDB
        │
HTTP API（PromQL 查询、Targets、Rules）──Grafana 通过数据源查询，不存储指标
```

几个关键结论：

- **Pull 模型的故障边界**：应用不感知 Prometheus 的存在；Prometheus 挂了，应用照常运行。反过来，一个 Target 抓取失败只影响该 Target 的数据，不波及其他服务。
- **Target** 是"一个可抓取的 HTTP 端点"，由地址加一组标签描述；Service Discovery 负责生成它，静态配置是最简单的一种。
- **Scrape** 是一次抓取动作；`scrape_interval`（课堂为 5 秒）决定新鲜度上限，`scrape_timeout` 决定单次抓取的时限。
- **规则评估**把 PromQL 表达式定期计算成新序列（录制规则）或告警状态（告警规则）。本课不接 Alertmanager，告警规则只观察状态变化。
- Grafana 不存储任何 Prometheus 指标，它只是查询方。

### 4.2 Exposition Format 与 /metrics

Exposition Format 是纯文本格式，应用和 Exporter 都以它暴露指标。以课堂应用为例：

```text
# HELP demo_http_requests_total 演示应用收到的 HTTP 请求总数。
# TYPE demo_http_requests_total counter
demo_http_requests_total{service="订单前台",route="/api/checkout",method="POST",status_code="201"} 48213
# HELP demo_http_request_duration_seconds 演示应用 HTTP 请求耗时（秒）。
# TYPE demo_http_request_duration_seconds histogram
demo_http_request_duration_seconds_bucket{service="订单前台",route="/api/checkout",method="POST",le="0.01"} 1301
demo_http_request_duration_seconds_bucket{service="订单前台",route="/api/checkout",method="POST",le="0.1"} 45211
demo_http_request_duration_seconds_sum{service="订单前台",route="/api/checkout",method="POST"} 5874.3
demo_http_request_duration_seconds_count{service="订单前台",route="/api/checkout",method="POST"} 48213
demo_http_request_duration_seconds_bucket{service="订单前台",route="/api/checkout",method="POST",le="0.1"} 45211 1724918400000 # {trace_id="4bf92f..."} 0.062
```

| 行 | 含义 |
|---|---|
| `# HELP` | 指标用途说明，给人看 |
| `# TYPE` | 类型声明：`counter`/`gauge`/`histogram`/`summary`/`untyped` |
| 样本行 | `名称{标签="值",...} 数值 [可选毫秒时间戳]`，抓取时一般不写时间戳 |
| `_bucket{le="..."}` | Histogram 累计计数：耗时 **小于等于** le 的请求数，逐桶递增 |
| `_sum` / `_count` | 观测值总和 / 观测次数，与桶配套 |
| `# {trace_id="..."}` | Exemplar：依附在某个 `_bucket` 样本后的样例 Trace ID（见 4.4 与步骤 2） |

**Exporter 与应用直埋的边界**：两者输出格式完全相同，Prometheus 无差别拉取，区别在"谁写这些指标"。

| 方式 | 适用场景 | 课堂实例 | 边界 |
|---|---|---|---|
| 应用直埋 | 你能改代码，指标语义来自业务内部 | `demo_http_requests_total`、延迟 Histogram | 业务指标放这里，不要为"攒指标"写 Exporter |
| Exporter | 不能改的目标系统，或需要"由外向内"探测的依赖健康 | 本课的 Health Exporter（探测订单前台、库存服务） | 只做翻译/探测，不生成业务指标，不把错误文本放进标签 |

### 4.3 Counter、Gauge、Histogram、Summary 的选择与误用

| 类型 | 含义 | 课堂实例 | 常见误用 |
|---|---|---|---|
| Counter | 只增不减的累计值 | `demo_http_requests_total` | 用 Gauge 代替：进程重启会归零、丢失增量，`rate()` 结果失真 |
| Gauge | 可升可降的瞬时值 | `up`、`training_dependency_up` | 用 Counter 记会下降的量（队列长度、温度） |
| Histogram | 客户端把观测值落到预定义桶，可跨实例聚合 | `demo_http_request_duration_seconds` | 桶设计不当导致分位数精度差；桶集合变更后新旧数据不可比 |
| Summary | 客户端直接算分位数 | 本课程不使用 | **分位数不能跨实例聚合**，多实例环境下必然算错，请优先 Histogram |

其他硬性习惯：Counter 名称以 `_total` 结尾（OpenMetrics 兼容）；对 Counter 只使用 `rate`/`increase` 等"算增量"的函数，不能直接取原值当速率（第 3 课详解）；Exemplar 只能挂在 Histogram/Summary 的 `_bucket` 样本上。

### 4.4 标签、基数与时间序列生命周期

一条时间序列的身份 = **指标名 + 全部标签的取值组合**。基数（cardinality）就是唯一序列的条数：

```text
预估基数 ≈ 各标签取值数之积
```

标签组合爆炸：给 `demo_http_requests_total` 增加一个 `sku` 标签，假设商品目录有 1000 个 SKU，序列数就从数百条变成数十万条——每个"标签值组合"都要独立存储、独立查询、独立参与规则评估。

时间序列的生命周期：

1. 第一次出现样本 → 序列在 head block 中激活；
2. 持续有新样本 → 保持活跃；
3. 连续约 5 分钟没有新样本 → 被标记为 stale，查询不再返回；
4. 但历史样本一直保留到保留期结束。**改配置不会让已经产生的序列立刻消失**，这正是步骤 7 的"历史 Series 保留"现象。

因此标签设计有两条铁律：

- **值集合必须有限且稳定**：`service`、归一化的 `route` 模板、`method`、`status_code` 都是好标签。路由必须用模板：`/api/stock/{sku}`，而不是原始 URL `/api/stock/BOOK-001`——否则每个 SKU、每个带 ID 的路径都是一个新序列。课堂代码从 FastAPI 路由对象取 `route.path` 得到模板，未匹配路由时回退到原始路径，这是生产代码应改进的点。
- **无界值一律禁止**：`order_id`、`sku`、`trace_id`、用户 ID、客户端 IP、错误消息文本、原始 URL。它们不仅让基数随流量无限增长，错误消息还会泄漏敏感信息、且对聚合毫无意义。

### 4.5 Scrape Relabel 与 Metric Relabel

两处 relabel 名字相似，执行位置和风险完全不同：

| | `scrape_relabel_configs` | `metric_relabel_configs` |
|---|---|---|
| 执行位置 | 抓取**之前**，对 Target 及其携带的标签做过滤和改写 | 抓取**之后**、样本入库**之前**，对每条样本逐条处理 |
| 用途 | 按标签选择抓哪些目标、重命名 job/instance、附加环境标签 | 删除高基数标签、丢弃整类指标、改写标签值 |
| 风险 | `keep`/`drop` 写错会让整个 Target 消失，连 `up` 都没有 | 每条样本都过一遍，有计算成本；删掉的标签/指标无法再查询，误删不可逆 |

课堂默认几乎不使用 relabel；本课只在步骤 7 的整改讨论中提到"用 `metric_relabel_configs` 丢弃危险标签"这一手段。生产环境修改后必须 `promtool check config` 并在非生产环境验证再重载。

### 4.6 抓取失败、应用失败与查询失败

这是本课最重要的概念辨析之一，"失败"出现时必须先判断是哪一类：

| 失败类型 | 判据 | 典型原因 | 课堂演示 |
|---|---|---|---|
| 抓取失败 | `up == 0`，Targets 显示 Error/连接拒绝/超时 | 端口不通、容器停止、路径写错、抓取超时 | `dependency-down` 场景 |
| 应用失败 | `up == 1`，但业务指标显示 5xx 上升 | 业务代码报错、依赖故障、故障注入 | `error-inventory` 场景 |
| 查询失败 | PromQL 语法错误、查询超时、Empty result | 表达式写错、时间窗口无样本 | 输入错误的 PromQL |

`up` 是 Prometheus 在每次抓取后自己生成的指标，它回答"我能不能抓到"，**不回答"业务好不好"**。业务好坏由业务指标（如 `status_code="503"` 的速率）回答。此外第 1 课已强调："没有数据"与"值为零"是两种状态——`up == 0` 和查询 Empty result 都要先判断是哪一类失败，不要直接下"应用挂了"的结论。

## 五、逐步实操

> 以下步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行；步骤 1 与步骤 6 的**代码阅读**现在就能做，因为源码已在仓库中。每次切换场景，场景控制器都会向 Grafana 写入一条 Annotation（含 `scenario_id` 和操作者），切换后记得去确认。

### 步骤 0：开场基线检查

**操作**

```bash
bash platform-lgtm/scripts/start.sh
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期结果**

实时性自检七项全部通过；最后一条返回基线参数：

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

这是每天的开场标准动作：**不接受"历史上有数据"作为通过**。

**看不到时怎么办**

- 自检有个别项失败：等待 1—3 分钟重跑；仍失败按脚本输出的提示查看对应容器日志（`docker compose -f platform-lgtm/compose.yaml logs --tail=100 <服务名>`）。
- chaos 参数不是基线：说明有人在实验，执行 `scenario baseline` 后重新查询。
- 本机同时运行 OpenSearch 选修课环境（`platform/`）时先停掉它，两套环境互斥运行。

### 步骤 1：对照应用代码找指标四要素（代码现在可读）

**操作**

阅读仓库现有实现（已随环境落地到 `platform-lgtm/demo-app/`）：

```bash
sed -n '1,145p' platform-lgtm/demo-app/telemetry.py
sed -n '1,70p' platform-lgtm/demo-app/frontend.py
sed -n '1,95p' platform-lgtm/demo-app/inventory.py
```

在笔记中回答四个问题：指标名、类型、标签、Bucket 分别是什么？`route` 标签的值从哪来？Exemplar 在哪一行写入？`/metrics` 端点在哪一行挂载？

**预期结果**

- `demo_http_requests_total`：Counter，标签 `service`/`route`/`method`/`status_code`；中间件在每个请求结束后 `inc()`。
- `demo_http_request_duration_seconds`：Histogram，标签 `service`/`route`/`method`，Bucket 为 `(0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0)`；`observe()` 时携带 `trace_id` Exemplar。
- `route` 取自 FastAPI 路由模板（`/api/stock/{sku}`），而不是请求的原始路径；未匹配路由时才回退到原始路径——这是"稳定路由模板"的代码证据。
- `/metrics` 通过 `make_asgi_app()` 挂载，Prometheus 拉取的就是它。

**看不到时怎么办**

- 文件不存在：先确认自己在仓库根目录；当前源码位于 `platform-lgtm/demo-app/`。
- 找不到埋点代码：`grep -n "demo_http\|Histogram\|make_asgi_app\|exemplar" platform-lgtm/demo-app/telemetry.py`。
- 注意 `demo.otel.orders` 等 `demo.otel.*` 指标来自 OTel Meter（OTLP 推送对比链路），在 LGTM 环境默认关闭，**不要**把它们算进本课主链路。

### 步骤 2：调用 /metrics 并逐行解读

**操作**

```bash
curl -sS http://localhost:8080/metrics/ | grep -E '^(# HELP|# TYPE|demo_http)' | head -n 30
curl -sS http://localhost:8081/metrics/ | grep -c 'demo_http_request_duration_seconds_bucket'
```

先手工发一笔本组请求，再连续抓取两次对比：

```bash
curl -sS -X POST 'http://localhost:8080/api/checkout?sku=TEAM02-BOOK'
curl -sS http://localhost:8080/metrics/ | grep 'route="/api/checkout".*status_code="201"'
```

**预期结果**

- 看到 `# HELP`（中文说明）、`# TYPE` 两行，以及按标签组合展开的 Counter 样本；Counter 数值很大且持续增长（k6 一直在发请求）。
- Histogram 部分：同一标签组合下有 10 条 `_bucket{le=...}`、1 条 `_sum`、1 条 `_count`；`le` 值从 `0.01` 到 `5.0` 逐桶递增，计数满足"小桶值 ≤ 大桶值"。
- 若 Prometheus 启用了 `--enable-feature=exemplar-storage`，某些 `_bucket` 样本行末尾会出现 `# {trace_id="..."}`，这就是第 7 天"从指标跳到 Trace"的桥梁。
- 手工请求后，`status_code="201"` 的 Counter 在两次抓取间增加（k6 同时也在请求，因此增量通常大于 1）。
- 页面里还有 `python_*`、`process_*` 运行时指标，属于 `prometheus_client` 默认注册的进程指标，不是业务指标。

**看不到时怎么办**

- 返回 404/307：使用带末尾斜杠的 `/metrics/`；应用容器未就绪时先看容器状态。
- 没有 `demo_` 指标：等待几秒让流量产生样本；再不行用 `curl -i` 看 HTTP 状态码和 Content-Type（应为 `text/plain`）。
- 只有 `# HELP`/`# TYPE` 没有样本：该路由暂无请求属于正常，换 `route="/api/checkout"` 再看。
- 看不到 Exemplar：确认 Prometheus 启动参数含 exemplar-storage；应用侧 Exemplar 只在有 Trace 上下文时写入。

### 步骤 3：在 Targets 页面验证抓取健康与最新抓取时间

**操作**

浏览器打开 <http://localhost:9090/targets>，或用 API：

```bash
curl -sS http://localhost:9090/api/v1/targets
```

找到两个业务服务（以及实施后配置中的 Prometheus、Alloy、Loki、Tempo、Grafana 自监控和 Health Exporter 等 job），逐项记录：State、Last scrape、Scrape duration、Error。

**预期结果**

- 所有 Target 的 State 为 **UP**，Health 为绿色。
- Last scrape 显示"几秒前"，且稳定地每 5 秒（课堂 `scrape_interval`）刷新一次。
- Scrape duration 为毫秒级，Error 列为空。
- 点开单个 Target 能看到实际的抓取 URL（如 `http://frontend:8000/metrics`，容器网络地址）和标签。

**看不到时怎么办**

- Target 为 DOWN：先看 Error 列的文本（连接拒绝/超时/404 是三类不同问题），再核对 `prometheus.yml` 中 `static_configs` 的地址是否为容器网络地址而不是 `localhost`。
- Last scrape 停滞：确认 Prometheus 容器仍在运行，且网络能到应用容器（`docker compose -f platform-lgtm/compose.yaml ps`）。
- 找不到某个 job：检查该 Target 是否被 relabel 规则过滤，或配置重载是否成功。
- 本页只回答"采集是否健康"，Target UP 不代表业务没有 5xx——这正是步骤 5 的内容。

### 步骤 4：查询 up、抓取时长与请求速率，并用 burst 对比

**操作**

在 Prometheus 查询页面（<http://localhost:9090>）依次执行：

```promql
up
scrape_duration_seconds
sum by (service) (rate(demo_http_requests_total[1m]))
```

记下当前 Counter 原值：

```promql
sum(demo_http_requests_total{service="订单前台"})
```

然后切换流量并观察 3 分钟：

```bash
bash platform-lgtm/scripts/scenario burst
```

观察结束后恢复：

```bash
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- `up`：全部为 1，标签为 `job`/`instance`（由抓取配置产生，不是业务标签）。
- `scrape_duration_seconds`：几毫秒到几十毫秒；抓取两个业务服务通常比抓取后端更快。
- 请求速率：基线约 6 RPS；`burst` 期间升到约 30 RPS，5 分钟后回落；`sum by (service)` 能看到订单前台与库存服务速率几乎同步（每笔结算调一次库存）。
- Counter 原值始终单调上升；`rate()` 曲线才反映"每秒多少次"——原值曲线上升变陡的时段，恰好是 burst 的 5 分钟。两次场景切换在 Grafana 各出现一条 Annotation。

**看不到时怎么办**

- `rate` 查询为空：等 60 秒让 `[1m]` 窗口积累样本；检查指标名和标签过滤是否写错。
- burst 后速率没变化：确认 `scenario` 脚本输出无错误、k6 容器在运行；用 `docker compose -f platform-lgtm/compose.yaml logs --tail=50 traffic-generator` 查看。
- 库存速率明显低于前台：先查库存服务 Target 是否 UP（步骤 3），这通常意味着抓取问题而不是业务问题。
- Counter 原值有值但速率是 0：说明"历史有值、近期无样本"，先查抓取是否停止。

### 步骤 5：让一个 Target 暂时不可达——区分 up==0 与业务 5xx

**操作**

先确认基线，然后执行"依赖不可达"场景：

```bash
bash platform-lgtm/scripts/scenario dependency-down
```

观察 2 分钟：Targets 页面中库存服务的状态、`up` 的值、以下查询：

```promql
rate(demo_http_requests_total{service="订单前台",status_code="503"}[1m])
```

恢复基线，再执行"业务失败"场景对比：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/scenario error-inventory
```

观察 2 分钟后再看 `up` 和下面的查询，最后恢复：

```promql
rate(demo_http_requests_total{service="库存服务",status_code="503"}[1m])
```

```bash
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- `dependency-down` 期间：库存服务 Target 显示 DOWN、`up{job="库存服务"} == 0`，库存服务的业务指标**停止产生新样本**（几分钟后查询窗口内消失）；同时订单前台 Target 仍 UP，前台 503 速率上升——这就是"抓取失败 + 上游应用失败"同时发生的典型现场。
- `error-inventory` 期间：**两个 Target 都 UP**，`up == 1`，但库存服务 503 速率约为总速率的 25%，前台 503 同步上升。
- 结论：`up == 0` 说明 Prometheus 抓不到指标（采集健康），5xx 速率上升说明业务在失败（应用健康），两者完全独立。排障时先报采集状态，再报业务状态，不要混为一谈。
- 两次场景切换都写入 Grafana Annotation，可据此对齐时间轴。

**看不到时怎么办**

- `dependency-down` 后 `up` 仍为 1：打开 Targets 页看 Error 文本与 Last scrape；若场景未生效，查看 `scenario` 脚本输出和 Annotation。
- 503 速率查询为空：确认时间窗口覆盖故障期；可先不限制状态码看总速率是否还在。
- 库存服务指标很快"消失"是 stale 的正常现象（约 5 分钟），不是数据被删除。

### 步骤 6：接入 Health Exporter 作为新 Target（代码现在可读）

**操作**

先阅读仓库现有扩展（`platform-lgtm/` 实施时会接入）：

```bash
cat extensions/prometheus-health-exporter/README.md
sed -n '1,90p' extensions/prometheus-health-exporter/exporter.py
```

在笔记中写下它的采集契约（指标名/类型/标签/探测方式/配置项/端口/超时），再对照 `platform-lgtm/prometheus/prometheus.yml`（实施后）确认新增的 `static_configs` job。环境实施后，启动 Exporter 服务并配置 Prometheus：

1. 确认 Compose 中 `health-exporter` 服务已运行，监听 9108 端口；
2. 在 `prometheus.yml` 的 `scrape_configs` 下确认存在指向 `health-exporter:9108` 的 job（job 名以实施后配置为准）；
3. 语法检查后热加载：

```bash
docker compose -f platform-lgtm/compose.yaml exec prometheus promtool check config /etc/prometheus/prometheus.yml
curl -X POST http://localhost:9090/-/reload
```

**预期结果**

采集契约（代码证据）：

- `training_dependency_up{target,url}`：Gauge，探测成功为 1、失败为 0；
- `training_dependency_probe_duration_seconds{target,url}`：Gauge，探测耗时（秒）；
- 探测目标来自环境变量 `PROBE_TARGETS`（`名称=URL` 逗号分隔，默认探测两个服务的 `/health`），**目标名与 URL 来自配置，错误文本不进标签**；
- 每次 Prometheus 抓取时同步探测（自定义 Collector 的 `collect()` 里现探现报），不在后台维护全局 Gauge；每次新建 MetricFamily，目标删除后旧标签值不会残留；
- 探测超时 2 秒，保证在 `scrape_timeout` 内返回；默认端口 9108。

Targets 页出现新 job 且 UP；查询 `training_dependency_up` 基线全为 1；再执行一次 `scenario dependency-down`（随后恢复），可以看到 `training_dependency_up{target="库存服务"}` 变成 0——这就是"由外向内探测依赖健康"的价值。

**看不到时怎么办**

- 容器内探测超时/失败：`PROBE_TARGETS` 里写 `localhost` 在容器内不通，必须用容器网络地址（常见坑）。
- `promtool` 报错：按提示修 YAML 缩进或语法，改完再重载。
- `/-/reload` 返回 405/404：Prometheus 未启用 `--web.enable-lifecycle`，改用重启 Prometheus 容器的方式加载配置。
- Targets 里没有新 job：检查 `static_configs` 地址与 Exporter 实际监听端口是否一致，再看 Prometheus 日志。
- 仓库现有 Prometheus 配置中已有同名 job 的参考写法（实施时沿用该接入方式并只保留 LGTM 组件），实施后以 `platform-lgtm/` 内文件为准。

### 步骤 7：high-cardinality 场景——定位危险标签并整改验证

**操作**

先记录基线，再注入场景：

```promql
prometheus_tsdb_head_series
```

```bash
bash platform-lgtm/scripts/scenario high-cardinality
```

观察 3—5 分钟，记录 Series 总量与创建速率：

```promql
rate(prometheus_tsdb_head_series_created_total[1m])
```

定位危险标签（以"把订单号放进标签"为例，实施后以场景实际注入的标签为准）：

```promql
count by (order_id) (demo_http_requests_total)
```

随后整改：`scenario baseline` 停止注入；若错误标签来自可修改的代码/配置，修复后重载并再次观察上述两个查询。最后核对 Series 总量。

**预期结果**

- 注入前：`prometheus_tsdb_head_series` 在数百到数千量级（含自监控指标），创建速率接近 0（标签组合已稳定）。
- 注入期间：创建速率明显上升（每秒新增数十甚至数百条），Series 总量快速攀升——每一个新 `order_id` 都是一条新序列。
- `count by (order_id)` 显示唯一值数量≈请求次数，且还在增长：这是"无界标签"的直接证据。
- 整改后：创建速率回落到接近 0，**但 Series 总量不会立刻下降**——历史 Series 会保留到失效或保留期结束。这就是"改配置不等于清理历史"。
- 需要干净对比时，可用一次性数据卷：停止 Prometheus，挂载新的命名卷启动做前后对比，完成后恢复原课堂数据卷；以实施后的 Compose/脚本为准。

**看不到时怎么办**

- 场景没生效：查看 `scenario` 脚本输出与 Grafana Annotation；确认 k6 仍持续产生请求。
- 找不到危险标签：用 `count by (标签名) (demo_http_requests_total)` 逐个枚举标签，唯一值数量随流量线性增长的标签就是元凶。
- Series 总量没变但创建速率高：这是 churn（标签值快速更替），同样危险，按上面方法定位。
- 整改后总量仍高：属于预期现象（历史保留）；不要为"看起来干净"去删除课堂数据卷，干净对比用一次性数据卷。

### 步骤 8：完成标签预算表并整理当天产物

**操作**

在笔记中完成下面两张表。基数用实时数据核对：`count by (标签) (指标)` 数出当前唯一值数，而不是凭感觉填。

| 指标 | 类型 | 单位 | 允许标签 | 禁止标签 | 最大预估基数 |
|---|---|---|---|---|---|
| `demo_http_requests_total` | Counter | 请求 | `service`、`route`、`method`、`status_code` | `order_id`、`sku`、原始 URL、错误消息、`trace_id`、客户端 IP | 2×6×5×10 ≈ 600 |
| `demo_http_request_duration_seconds` | Histogram | 秒 | `service`、`route`、`method` | 同上 | 2×6×5×(10 桶+2) ≈ 720 |
| `training_dependency_up` | Gauge | 无 | `target`、`url` | 错误文本、动态地址 | 2—3 |
| `training_dependency_probe_duration_seconds` | Gauge | 秒 | `target`、`url` | 同上 | 2—3 |

再书面回答三个"为什么"：为什么 `order_id`、原始 URL、错误消息不能成为 Prometheus 标签？并整理证据：Targets 页成功截图或 API JSON、你修改后的 scrape 配置片段、步骤 7 前后两张查询结果。

**预期结果**

- 表格完整，预估基数均为数百级；若有人提议加 `sku` 标签（假设 1000 个商品），你能立即算出基数将乘以 1000。
- 三个"为什么"的回答要点：值集合无界（每个请求/错误都产生新值）→ 组合爆炸与 churn；存储、查询、规则评估全面恶化；错误消息还泄漏信息且无聚合意义。原始 URL 的正确替代物是归一化的 `route` 模板。
- 证据链能证明"配置可工作 + Target 成功 + 实时数据变化"，而不是只有截图。

**看不到时怎么办**

- 基数估计没有依据：回到 Prometheus 用 `count by` 数出真实唯一值数，把估计改成实测。
- "为什么"写不出来：回看 4.4 与步骤 7 的实时数据，用自己观察到的 Series 增长曲线作答。
- 证据不足：重新走一遍步骤 3—7，每一项都必须用当时的实时数据验证。

## 六、独立练习

请在不看下一节答案的情况下完成：

1. 用 Targets API 列出所有 job，找出抓取耗时最长的 Target，并解释为什么它可能最慢。
2. 写一条 PromQL，计算订单前台最近 5 分钟"耗时不超过 0.1 秒"的请求占比，并解释公式每一部分的含义。
3. 切换 `slow-inventory`（结束后恢复基线），观察哪些 `le` 桶的增速明显上升，说明这代表什么。
4. 设计一张新指标卡：为"订单金额"设计直埋指标（名称、类型、单位、标签、Bucket），并说明哪些字段坚决不能成为标签。
5. 分别说明：`up == 0` 且 5xx 上升、`up == 1` 且 5xx 上升、`up == 1` 且 5xx 为 0 但查询 Empty result，三种现场各应优先排查什么。
6. 如果团队要求在指标里加入 `sku` 标签以便按商品统计，估算序列数变化，并给出一个不增加基数的替代方案。
7. 解释为什么 Summary 在本课程不用，以及为什么多实例环境的分位数必须用 Histogram 聚合。
8. 口述：Health Exporter 的"每次抓取同步探测"与"后台定时更新全局 Gauge"两种实现，在故障感知延迟和旧标签残留上有什么不同。

## 七、参考答案

### 练习 1

```bash
curl -sS http://localhost:9090/api/v1/targets
```

按 `lastScrapeDuration`（秒）降序找最大值。耗时最长通常不是应用慢，而是该 Target 返回的指标多或目标本身在容器内距离远/负载高；结合 `scrape_samples_scraped` 判断。

### 练习 2

```promql
sum(rate(demo_http_request_duration_seconds_bucket{service="订单前台",le="0.1"}[5m]))
/
sum(rate(demo_http_request_duration_seconds_count{service="订单前台"}[5m]))
```

分子是"耗时 ≤0.1 秒"的每秒次数，分母是总每秒次数；Histogram 的分位数计算必须按 `le` 聚合，这是第 3 课 `histogram_quantile` 的前置概念。

### 练习 3

`slow-inventory`（库存延迟 900—1500 ms）下，`service="库存服务"` 的 `le="1.0"` 与 `le="2.0"` 桶增速明显上升，`le="0.5"` 以下基本不变：说明延迟分布整体右移，而不是请求量变大（总 `_count` 增速不变可以佐证）。

### 练习 4

示例：`demo_order_value_eur_total`（Counter，单位 EUR，标签 `service`）。金额可正可负时用 Gauge；需要分布时用 Histogram（桶按金额区间）。`order_id`、客户 ID、商品明细绝不能作标签——它们无界；想按商品统计也只能用受控的商品分类标签，而不是 `sku` 原值。

### 练习 5

- 前者：先看 Targets 与 `up`，判断是依赖真的不可达还是抓取配置问题（`dependency-down` 现场）；
- 中者：采集健康，问题在业务，查 5xx 对应的日志与 Trace（`error-inventory` 现场）；
- 后者：先检查时间窗口与 PromQL 语法，再判断"没有数据"还是"值为零"，不要直接说业务失败。

### 练习 6

基数从约 600 变为 600×1000 ≈ 60 万，且在 SKU 持续上新时无上限。替代方案：指标只保留 `service`/`route` 等低基数标签；按商品的明细统计放在日志/Trace 中查询，或用受控的"商品分类"标签代替 `sku` 原值。

### 练习 7

Summary 的分位数在客户端本地计算，两台实例的分位数无法合并（0.9 分位数的平均不是 0.9 分位数）。Histogram 桶是原始分布，可先按标签求和再算分位数，因此多实例必须用 Histogram。

### 练习 8

同步探测：抓取即探测，故障感知延迟 ≤ 一个 scrape 周期，探测结果随每次抓取产生、目标从配置删除后旧标签值不残留；后台全局 Gauge：后台线程周期更新，抓取只是读取，若目标被移除且线程未清理，旧标签值会一直残留，且全局状态可能掩盖单次探测失败。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能说出 Prometheus Server、Target、Service Discovery、Scrape、TSDB、规则评估各自职责。
- [ ] 我能逐行解读 `/metrics` 中的 `HELP`、`TYPE`、`_bucket`、`_sum`、`_count` 与 Exemplar 行。
- [ ] 我在代码中找到了两个业务指标的完整四要素，并知道 `route` 是路由模板。
- [ ] 我在 Targets 页面确认全部 Target UP，Latest scrape 在秒级持续刷新。
- [ ] 我能查询 `up`、`scrape_duration_seconds` 与按服务聚合的请求速率，并用 `burst` 验证实时变化。
- [ ] 我用 `dependency-down` 与 `error-inventory` 对比出 `up == 0` 与业务 5xx 的区别，且实验后已恢复基线。
- [ ] 我读懂了 Health Exporter 源码，能复述它的采集契约，并让它在 Targets 页以新 job 形式 UP。
- [ ] 我在 `high-cardinality` 场景中观察了 Series 创建速率、定位了危险标签，并验证整改后不再新增。
- [ ] 我能解释为什么历史 Series 在整改后仍然保留，并知道干净对比用一次性数据卷。
- [ ] 我的标签预算表完整，三个"为什么"（`order_id`、原始 URL、错误消息）能脱离笔记口述。
- [ ] 我保存了可工作的 scrape 配置片段和 Target 成功证据，全部基于实时数据而非截图背诵。

## 九、恢复基线

本课结束前恢复基线并验证：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

- 自检七项全部通过；
- chaos 返回 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`；
- Targets 页面全部 UP；
- `training_dependency_up` 全为 1，Series 创建速率回落到接近 0。

如果你在步骤 7 使用了**一次性数据卷**做干净对比，请停止该临时实例并恢复挂载课堂原数据卷。不要对课堂环境执行带 `-v` 的删除命令，除非你明确要清除全部课堂数据。

## 十、延伸阅读与下一课链接

- 课程规划与实施契约：`docs/14-Grafana可观测全栈培训课程规划.md`
- 本课环境配置：`platform-lgtm/prometheus/prometheus.yml`（实施后）
- 应用指标实现：`platform/demo-app/telemetry.py`（复用现有实现，实施时复制）
- Health Exporter 源码与说明：`extensions/prometheus-health-exporter/exporter.py`、`extensions/prometheus-health-exporter/README.md`
- [Prometheus 数据模型](https://prometheus.io/docs/concepts/data_model/)
- [Prometheus 指标类型](https://prometheus.io/docs/concepts/metric_types/)
- [Prometheus Exposition Format](https://prometheus.io/docs/concepts/data_model/) 与 [Text 格式说明](https://prometheus.io/docs/instrumenting/exposition_formats/)
- [Prometheus 配置与 relabel](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)
- [Prometheus Python Client](https://github.com/prometheus/client_python)
- 下一课：[第 3 课：PromQL、Histogram、SLO 与规则](03-PromQL-Histogram-SLO与规则.md)

完成本课后，你不应只会"打开 Targets 看绿灯"，而应能证明：指标由谁生成、Prometheus 何时抓到、每个标签为什么存在、新增一个标签会让存储付出多少代价，以及当"失败"出现时，该先归到抓取、应用还是查询。

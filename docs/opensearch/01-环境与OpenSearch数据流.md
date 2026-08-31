# 第 1 课：认识环境并发出第一笔可检索请求

> 本课默认你第一次接触 OpenSearch。请按顺序完成，不要跳过「预期结果」和「看不到时怎么办」。
>
> 环境状态：本课属于 OpenSearch 选修课程，使用 `platform/` 环境（OTel → Collector → Data Prepper → OpenSearch）。该环境与 LGTM 核心课程环境（`platform-lgtm/`）**互斥运行**，课堂机器不要同时启动两套。所有实操步骤均可直接执行。

## 一、本课目标

完成本课后，你应该能够：

1. 启动并检查 OpenSearch 选修课程的实时演练环境。
2. 说清应用、Prometheus、Collector、Data Prepper、OpenSearch 在各自链路中的职责。
3. 证明 k6 正在持续制造实时业务流量。
4. 使用一个不会被 k6 使用的 SKU 发出自己的第一笔结算请求。
5. 在 OpenSearch 中检索到自己这笔请求的日志，并说清为什么 Prometheus 不能直接精确查到它。
6. 用同一个 `traceId` 在日志与 Trace 索引之间完成关联。
7. 认识索引、映射、分片三件套，并知道它们为什么不是「越多越快」。

## 二、预计时间

| 环节 | 时间 |
|---|---:|
| 理论阅读 | 25 分钟 |
| 环境启动与检查 | 30～60 分钟；第一次拉取镜像可能更久 |
| 第一笔请求与日志/Trace 验证 | 50 分钟 |
| 索引/映射/分片三件套 | 20 分钟 |
| 独立练习与复盘 | 25 分钟 |
| 合计 | 约 3～4 小时 |

## 三、前置条件

开始前请确认：

- 电脑已安装并启动 Docker Desktop。
- 终端中能执行 `docker`、`curl` 和 `git`。
- 本机以下端口没有被其他程序占用：`3001`、`5601`、`8080`、`8081`、`9090`、`9200`、`4317`、`4318`。
- 建议至少为 Docker Desktop 分配 8 核 CPU、12 GB 内存和 30 GB 可用磁盘。
- **本机没有同时运行 LGTM 核心课程环境（`platform-lgtm/`）**，否则内存不足。

所有命令都从仓库根目录执行，不要机械复制本文中的绝对路径。

## 四、环境状态说明

### 4.1 环境组件

| 组件 | 本课中的作用 | 本机地址 |
| --- | --- | --- |
| 订单前台 | 接收结算请求并调用库存服务 | <http://localhost:8080/docs> |
| 库存服务 | 返回库存，支持场景化故障注入 | <http://localhost:8081/docs> |
| traffic-generator | 使用 k6 持续发出结算请求 | 仅容器内运行 |
| OpenTelemetry Collector | 接收 OTLP，处理日志/Trace，转发给 Data Prepper 与 Prometheus | <http://localhost:4317>（OTLP/gRPC） |
| Data Prepper | 接收 Collector 的数据，路由、缓冲后写入 OpenSearch | <http://localhost:21893>（OTLP）、4900（metrics） |
| OpenSearch | 存储日志、Trace、服务地图三类索引 | <http://localhost:9200> |
| OpenSearch Dashboards | Trace Analytics、服务地图可视化 | <http://localhost:5601> |
| Prometheus | 拉取、存储并查询指标 | <http://localhost:9090> |
| Grafana | 查询数据源并展示数据 | <http://localhost:3001> |

Grafana 初始账号密码都是 `admin`（课堂弱口令，仅限本机学习环境）。

### 4.2 三条主线

```text
指标：应用 /metrics ──Prometheus 拉取并存储──> Grafana 发 PromQL 查询
日志：应用 OTel Logs ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch
Trace：应用 OTel Traces ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch
```

要点：

- 指标由 Prometheus 主动拉取；日志和 Trace 由应用推送，经 Collector 统一接收，再交给 Data Prepper 写入 OpenSearch。
- Collector 不是最终存储，它负责接收、限内存、批处理、转发。Data Prepper 负责按信号路由、缓冲，并写入 OpenSearch 的不同索引。
- OpenSearch 同时是日志、Trace、服务地图三类索引的存储，这是它与 Loki/Tempo 分工的最大区别。

### 4.3 实时流量不是录制好的静态数据

`platform/traffic/traffic.js` 中的 k6 场景会以约 6 次/秒的速率持续调用 `POST /api/checkout`，随机使用以下四个 SKU：

```text
BOOK-001
PHONE-002
LAPTOP-003
CABLE-004
```

因此本课手工请求使用 `TEAM01-BOOK`，它符合应用要求，且不会和 k6 的 SKU 混淆。

健康基线由场景控制器管理（`baseline`）：约 6 RPS、0% 人工失败、库存延迟 20—80 ms。制造异常用 `error-inventory`、`slow-inventory` 等场景，本课只在最后用 `data-prepper-down` 观察管道中断。

## 五、必要理论

### 5.1 三个信号与 OpenSearch 的分工

| 信号 | 擅长回答的问题 | OpenSearch 里的样子 |
| --- | --- | --- |
| Metric，指标 | 总体发生了多少、快不快、错多少 | 不存 OpenSearch，由 Prometheus 存 |
| Log，日志 | 某个时刻发生了什么业务/系统事件 | 一条 JSON 文档，进日志索引 |
| Trace，链路 | 一次请求经过哪些服务与步骤 | Span 文档，进 Trace 索引；聚合后进服务地图索引 |

### 5.2 索引、映射、分片三件套

- **索引（Index）**：存放一类 JSON 文档的逻辑集合。本课有三类：日志索引、Trace 索引、服务地图索引。
- **映射（Mapping）**：定义每个字段的类型、是否分词、是否建倒排索引。`keyword` 用于精确匹配和聚合，`text` 用于全文检索。
- **分片（Shard）**：索引分成 primary shards，每个 primary 可有 replica。一条文档根据 routing 定位到一个 primary shard。

主分片数是数据分布和并发的决策，**不是「越多越快」**。小分片爆炸会消耗 heap、cluster state、文件句柄和调度资源。

### 5.3 为什么 Prometheus 不能精确查到你那笔订单

请求 Counter 是 `demo_http_requests_total`，它只有 `service`、`route`、`method`、`status_code` 这些标签，**没有 `sku`、`order_id`**。这是有意的设计：SKU、订单号是高基数字段，把它们变成标签会制造海量时间序列。所以 Prometheus 只能证明「这段时间结算路由的聚合请求数变了」，具体哪一笔要靠日志和 Trace 检索。

## 六、逐步实操

### 步骤 1：确认基础命令

**操作**

```bash
pwd
docker --version
docker compose version
curl --version
```

**预期结果**

- `pwd` 最后一段是你自己的仓库根目录。
- Docker、Docker Compose、curl 都输出版本号。

**看不到时怎么办**

- `docker: command not found`：安装 Docker Desktop 后重新打开终端。
- `Cannot connect to the Docker daemon`：启动 Docker Desktop，等状态变成 Running。

### 步骤 2：阅读启动脚本，而不是盲目执行

**操作**

```bash
sed -n '1,120p' platform/scripts/start.sh
sed -n '1,80p' platform/scripts/verify-live-data.sh
```

找到 `start.sh` 里实际执行的 Compose 命令，以及 `verify-live-data.sh` 检查的七个项目。

**预期结果**

你能解释：启动脚本会检查 Docker、构建本地应用镜像、启动 Compose 服务，然后轮询等待 OpenSearch、Data Prepper、Prometheus、Grafana、Collector、两个应用就绪。实时性自检脚本检查七项：

1. Prometheus 最近 60 秒业务指标速率大于零；
2. OpenSearch 日志索引最近 60 秒有写入；
3. OpenSearch Trace 索引最近 2 分钟有 Span；
4. 从最新日志提取 `traceId` 后能在 Trace 索引查回同一条；
5. 服务地图索引有文档；
6. Collector/Data Prepper 被 Prometheus 抓取到、无发送失败、队列为空；
7. Grafana 三个数据源健康检查通过。

**看不到时怎么办**

- 文件不存在：确认在仓库根目录，路径是 `platform/scripts/`，不要自行从网上复制同名脚本。

### 步骤 3：启动环境

**操作**

```bash
bash platform/scripts/start.sh
```

命令返回后查看服务状态：

```bash
docker compose -f platform/compose.yaml ps
```

**预期结果**

- 启动脚本逐个打印「等待 … 就绪」后输出「环境就绪」。
- `ps` 中大部分服务为 `Up` 或 `running`，带健康检查的服务最终出现 `healthy`。

**看不到时怎么办**

- 首次下载慢：保持 Docker Desktop 和网络可用，稍后重新执行；Compose 会复用已下载层。
- 端口占用：从报错中找到端口，停止占用它的本地程序再重试。
- 容器反复重启：`docker compose -f platform/compose.yaml logs --tail=100 服务名`。
- 如果本机同时在跑 LGTM 环境（`platform-lgtm/`），先 `cd platform-lgtm && ./scripts/stop.sh` 停掉它，两套环境互斥运行。

### 步骤 4：运行实时性自检

**操作**

```bash
bash platform/scripts/verify-live-data.sh
```

**预期结果**

最终看到：

```text
自检通过：7/7 项实时性验收全部通过。
```

脚本不只检查网页可达，还验证七项「最近数据」证据。这是本课程每课开场标准动作：**不接受「历史上有数据」作为通过**。

**看不到时怎么办**

- 第一次启动后有一两项失败：等待 1～3 分钟再执行（Data Prepper 首次建索引需要时间）。
- 日志/ Trace 无数据：查看 `otel-collector` 与 `data-prepper` 日志。
- 通用排查命令（不会修改环境）：

```bash
docker compose -f platform/compose.yaml logs --tail=100 frontend
docker compose -f platform/compose.yaml logs --tail=100 data-prepper
docker compose -f platform/compose.yaml logs --tail=100 otel-collector
```

### 步骤 5：确认健康基线

**操作**

```bash
bash platform/scripts/scenario baseline
curl -sS http://localhost:8080/health
curl -sS http://localhost:8081/health
curl -sS http://localhost:8081/admin/chaos
```

**预期结果**

前两个命令分别返回包含「订单前台」「库存服务」「健康」的 JSON。第三个返回基线参数：

```json
{"failure_rate": 0.0, "min_delay_ms": 20, "max_delay_ms": 80}
```

基线的失败率是 **0%**。想要错误就用 `error-inventory` 场景，而不是把基线调坏。

**看不到时怎么办**

- `Connection refused`：容器尚未就绪，回到步骤 3 查看 `ps`。
- chaos 数值不是基线：有人在做场景实验，执行 `scenario baseline` 恢复后再查。

### 步骤 6：从 Prometheus 证明实时流量存在

**操作**

浏览器打开 <http://localhost:9090>，输入：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))
```

也可以在终端查询：

```bash
curl -sG --data-urlencode 'query=sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))' http://localhost:9090/api/v1/query
```

**预期结果**

- 查询结果大于 0，通常接近 k6 配置的每秒 6 次。
- API 返回 JSON，最外层 `status` 是 `success`。

**看不到时怎么办**

- 结果为 0：等 60 秒让 `[1m]` 窗口积累样本；再查 `docker compose -f platform/compose.yaml ps traffic-generator frontend`。
- 指标名错误：打开 <http://localhost:8080/metrics/> 搜 `demo_http_requests_total`。

### 步骤 7：认识 OpenSearch 的索引

**操作**

```bash
curl -s 'http://localhost:9200/_cat/indices?v'
curl -s 'http://localhost:9200/_cluster/health?pretty'
```

**预期结果**

- `_cat/indices` 列出若干索引，你能看到以 `logs-otel-v1`、`otel-v1-apm-span`、`otel-v2-apm-service-map` 为前缀的索引，以及它们的文档数、主分片数、副本数。
- 集群健康 `status` 为 `green` 或 `yellow`（单节点单副本通常为 `yellow`，因为副本无处分配，这是教学环境的正常状态）。

**看不到时怎么办**

- 没有 `logs-otel-v1` 索引：说明还没有日志写入，回到步骤 4 运行自检定位管道问题。

### 步骤 8：发出自己的第一笔请求

**操作**

先记录本机时间，再使用唯一 SKU：

```bash
date '+%Y-%m-%d %H:%M:%S %z'
curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM01-BOOK'
```

**预期结果**

基线下应返回：

```text
HTTP/1.1 201 Created
```

响应 JSON 包含 `order_id`、`sku`、`amount` 和 `status`。把时间、`order_id`、`sku` 复制到实验记录。持续 503 说明环境不在 `baseline` 场景，先 `scenario baseline` 再重试。

**看不到时怎么办**

- 返回 422：SKU 必须匹配 `[A-Z0-9-]{3,20}`，不能用中文、小写或下划线。
- 返回 503：先记录，再重试；持续 503 时执行 `scenario baseline`。
- 返回 404：确认用 `POST`，路径是 `/api/checkout`。

### 步骤 9：在 OpenSearch 检索到自己这笔请求的日志

**操作**

先看一条真实日志文档长什么样，确认字段路径（不要照搬字段名）：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":1,"sort":[{"time":"desc"}]}'
```

在返回的 `_source` 里找到你的 `order_id` 或 `sku` 所在的字段路径（例如 `attributes.sku` 或直接是 `sku`，以实际 mapping 为准），再用它查询：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"term":{"<替换为你核对的字段路径>":"<你的order_id或sku>"}},"sort":[{"time":"desc"}]}'
```

**预期结果**

- 能查到一条 `body` 为「订单创建成功」的日志，其中包含你的 `order_id` 和 `sku`。
- 日志文档里带有 `traceId`，把它复制下来。

**看不到时怎么办**

- 查询为空：先执行 `_mapping` 核对字段路径：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_mapping?pretty'
```

- 字段在 `attributes.*` 下：把查询里的字段路径改为 `attributes.sku` 或 `attributes.order_id`。
- 仍为空：确认请求真的成功了（步骤 8 返回 201），并等待几秒让日志经 Collector → Data Prepper 落库。

### 步骤 10：用 traceId 找到这笔请求的 Trace

**操作**

用步骤 9 拿到的 `traceId` 查询 Trace 索引：

```bash
curl -s 'http://localhost:9200/otel-v1-apm-span/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"term":{"traceId":"<你的TRACE_ID>"}},"sort":[{"startTime":"asc"}]}'
```

也可以在 OpenSearch Dashboards（<http://localhost:5601>）进入 Trace Analytics，按 `traceId` 或服务名检索。

**预期结果**

- 能看到同一 Trace 下的多个 Span，父子关系连续：订单前台服务端 → 检查库存 → HTTP 客户端 → 库存服务端。
- Span 属性中带有你的 `product.sku`（`TEAM01-BOOK`）。

**看不到时怎么办**

- 查询为空：Span 经 Data Prepper 处理略有延迟，等几秒再查；确认 `traceId` 没有复制错（32 位十六进制）。
- 找不到 `product.sku`：展开各 Span 的属性（attribute）查找。

### 步骤 11：认识映射与分片

**操作**

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_mapping?pretty' | head -60
curl -s 'http://localhost:9200/_cat/shards?v' | head -30
```

**预期结果**

- `_mapping` 显示 `time` 是日期类型（用于时间过滤与排序）、`body` 是 `text`（全文检索）、`traceId` 是 `keyword`（精确关联）、`severityText` 是带 `keyword` 子字段的文本。
- `_cat/shards` 显示每个索引有几个 primary shard、replica，以及它们落在哪些节点上。

**看不到时怎么办**

- 输出很长：用 `head` 只保留前几十行，或者只查一个字段。

### 步骤 12：建立第一份实验记录

**操作**

在你的学习笔记中记录（不需要修改仓库文件）：

```text
实验时间：
手工 SKU：TEAM01-BOOK
HTTP 状态：
order_id：
traceId：
日志证据（查询语句 + 命中）：
Trace 证据（Span 数量 + 父子关系）：
Prometheus 能证明：
Prometheus 不能证明：
```

**预期结果**

你的记录同时包含操作证据和证据边界，不只是一张截图。

## 七、独立练习

请在不看下一节答案的情况下完成：

1. 用另一个不在 k6 列表中的 SKU `TEAM01-PEN` 发出结算请求。
2. 在 OpenSearch 日志索引中找到 `TEAM01-PEN` 的日志，记录它的 `traceId`。
3. 在 Trace 索引中找到这条 Trace，数出它有几个 Span。
4. 写一句话说明 Collector 和 Data Prepper 各自负责什么。
5. 写一句话说明为什么 Prometheus 不能精确搜索 `TEAM01-PEN`。
6. 写出日志索引当前的主分片数与副本数。

## 八、参考答案

### 练习 1

```bash
curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM01-PEN'
```

### 练习 2

先核对字段路径，再按 `sku`（或 `attributes.sku`）查询：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"term":{"attributes.sku":"TEAM01-PEN"}},"sort":[{"time":"desc"}]}'
```

如果字段路径不是 `attributes.sku`，按步骤 9 用 `_mapping` 核对后的真实路径查询。

### 练习 3

用日志里的 `traceId` 查 Trace 索引，统计返回的文档数（每个 Span 一条文档）。通常包含订单前台服务端、检查库存、HTTPX 客户端、库存服务端等 Span。

### 练习 4

Collector 负责接收 OTLP、限内存、批处理、转发，把日志/Trace 交给 Data Prepper，把 Span 聚合指标交给 Prometheus；Data Prepper 负责按信号路由、缓冲，并写入 OpenSearch 的日志/Trace/服务地图三类索引。

### 练习 5

`demo_http_requests_total` 不含 `sku` 标签，且 k6 同时制造请求；Prometheus 只能显示按现有标签聚合后的变化，具体 SKU 要靠日志/Trace 检索。

### 练习 6

```bash
curl -s 'http://localhost:9200/_cat/indices?v'
```

看 `logs-otel-v1` 开头的索引对应的 `pri`（主分片）和 `rep`（副本）列。

## 九、过关清单

全部勾选后再进入下一课：

- [ ] 我能独立执行 `platform/scripts/start.sh`。
- [ ] `platform/scripts/verify-live-data.sh` 七项检查全部通过。
- [ ] 我知道应用、Prometheus、Collector、Data Prepper、OpenSearch 各自的职责。
- [ ] 我使用 `TEAM01-BOOK` 发出过一笔手工请求并保存结果。
- [ ] 我能在 OpenSearch 日志索引检索到这笔请求，并用 `traceId` 关联到 Trace。
- [ ] 我能说出日志索引当前的主分片数与副本数。
- [ ] 我能解释「映射」「分片」分别决定什么。
- [ ] 我能解释聚合指标为什么不能唯一证明某一笔订单。

## 十、恢复基线

本课结束前恢复基线：

```bash
bash platform/scripts/scenario baseline
bash platform/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate": 0.0, "min_delay_ms": 20, "max_delay_ms": 80}
```

如果准备继续下一课，请保持环境运行。只有当天学习结束、需要释放资源时才停止环境；停止不会删除命名卷中的历史数据，不要执行带 `-v` 的删除命令。

## 十一、延伸阅读

- 课程定位与环境：[OpenSearch 选修课程 README](README.md)
- Data Prepper 管道：[platform/data-prepper/pipelines/telemetry.yaml](../../platform/data-prepper/pipelines/telemetry.yaml)
- Collector 配置：[platform/otel-collector/config.yaml](../../platform/otel-collector/config.yaml)
- 应用埋点实现：[platform/demo-app/telemetry.py](../../platform/demo-app/telemetry.py)
- [OpenSearch 文档](https://docs.opensearch.org/latest/)
- [Data Prepper](https://docs.opensearch.org/latest/data-prepper/)
- 下一课：[第 2 课：日志检索与 Query DSL / PPL](02-日志检索与Query-DSL-PPL.md)

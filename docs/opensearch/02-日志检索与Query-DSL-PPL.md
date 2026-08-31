# 第 2 课：日志检索与 Query DSL / PPL

> 环境状态：本课属于 OpenSearch 选修课程，使用 `platform/` 环境（已建成）。所有实操步骤均可直接执行；理论部分现在就可以学。本课不涉及 Loki/LogQL——那是 LGTM 核心课程的日志主线。

## 一、本课目标

完成本课后，你应该能够：

1. 解释文档如何落到分片，以及「小分片爆炸」为什么有害。
2. 读懂一个索引的 mapping，说清 `keyword` 与 `text` 的区别。
3. 独立写 Query DSL：查最新错误日志、按 `traceId` 关联、聚合错误服务。
4. 用 PPL 完成同样的检索，并说清 DSL / SQL / PPL 各自的适用场景。
5. 查找慢 Span，并先核对延迟字段与单位再写 range 查询。
6. 说出写入雪崩的处理顺序。

## 二、预计时间

| 环节 | 时间 |
|---|---:|
| 理论阅读 | 30 分钟 |
| Data Prepper 管道阅读 | 20 分钟 |
| Query DSL 必做实验 | 2 小时 |
| PPL 对比实验 | 30 分钟 |
| 独立练习与复盘 | 40 分钟 |
| 合计 | 约 4～5 小时 |

## 三、前置条件

- 已完成[第 1 课](01-环境与OpenSearch数据流.md)。
- 环境处于运行状态，`platform/scripts/verify-live-data.sh` 七项通过。
- 会使用 `curl` 和 OpenSearch Dashboards 的 Dev Tools / Query Workbench。

## 四、必要理论

### 4.1 从文档到分片

OpenSearch 将 JSON 文档写入索引。索引分成 primary shards，每个 primary 可有 replica。一条文档根据 routing 定位到一个 primary shard。主分片数是数据分布和并发的重要决策，不是「越多越快」。

「每服务每天一个索引」在服务数量增长后很容易变成大量小分片。应按「大小 + 时间」rollover，按租户/数据类别合理合并，并设置 ISM 保留策略。

### 4.2 映射与高基数

| 字段 | 建议类型 | 原因 |
|---|---|---|
| `time` | `date_nanos` | 日志事件的时间过滤与排序 |
| `resource.attributes.service.name` | `keyword` | 服务精确过滤和聚合 |
| `severityText.keyword` | `keyword` | 日志级别精确筛选 |
| `body` | `text` | 全文检索；没有 keyword 子字段时不能直接做 terms 聚合 |
| `traceId` | `keyword` | 精确关联 |
| 动态业务对象 | 显式白名单/限制 dynamic mapping | 避免 mapping explosion |

上表是本课程 Data Prepper 2.16.0 实际生成的字段。**其他采集器可能使用不同字段路径，所有查询都应先通过 `_mapping` 或 `_field_caps` 核对，而不是照搬字段名。**

动态映射方便实验，但生产日志应使用 index template，控制字段数、类型、analyzer、refresh interval、分片数和 ISM。同名字段今天是字符串、明天是对象会造成 mapping conflict 与拒写。

### 4.3 Data Prepper 管道

本课使用统一 OTLP source（端口 21893）接收日志与 Trace，然后按信号路由：

- 日志 → `log-analytics-plain` → `logs-otel-v1-*`
- Trace → `otel_traces` → `trace-analytics-plain-raw` → `otel-v1-apm-span-*`
- Trace → `otel_apm_service_map` → `otel-v2-apm-service-map`

请阅读 `platform/data-prepper/pipelines/telemetry.yaml`，找出 source、route、buffer、processor、sink，并说明哪一段是有状态的。

### 4.4 Query DSL、SQL 与 PPL 如何选

- **Query DSL**：表达力最完整，适合 API、模板和精细调优。
- **SQL**：适合熟悉关系查询的使用者，但不要把分布式搜索引擎当作传统 OLTP 数据库。
- **PPL**：适合从数据源到过滤、统计、排序的管道式日志分析。

团队应选一种作为 Runbook 主语言，同时保留 Query DSL 排查能力。

## 五、逐步实操

### 步骤 1：阅读 Data Prepper 管道

**操作**

```bash
sed -n '1,120p' platform/data-prepper/pipelines/telemetry.yaml
```

**预期结果**

你能指出：`otlp-pipeline` 的 source 是 OTLP（21893），route 按 `getEventType()` 把日志和 Trace 分流；日志经 `bounded_blocking` buffer 后写入 `log-analytics-plain`；Trace 经 `otel_traces` 处理器后分别写入原始 Span 索引和服务地图。

**看不到时怎么办**

- 看不出哪段有状态：buffer 和 service-map 的有状态处理是重点，后面第 3 课的 `data-prepper-down` 演练会验证。

### 步骤 2：制造错误日志

**操作**

```bash
bash platform/scripts/scenario error-inventory
```

观察 1～2 分钟，让错误日志累积。

**预期结果**

库存服务 25% 的查询会返回 503，订单前台会记录「结算失败：库存服务异常」，库存服务会记录「库存查询被故障注入中断」。

**看不到时怎么办**

- 没有错误日志：等 30 秒再查；确认场景切换成功（脚本会打印「库存 25% 失败」）。

### 步骤 3：查最新错误日志（Query DSL）

**操作**

先核对字段路径（`severityText` 的 keyword 子字段）：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_mapping?pretty' | grep -A4 severityText
```

然后查询最近 15 分钟的错误日志：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":20,"query":{"bool":{"filter":[{"range":{"time":{"gte":"now-15m"}}},{"term":{"severityText.keyword":"ERROR"}}]}},"sort":[{"time":"desc"}]}'
```

**预期结果**

- 返回多条 `severityText` 为 ERROR 的日志，按时间倒序。
- `body` 是「结算失败：库存服务异常」或「库存查询被故障注入中断」。

**看不到时怎么办**

- 查询为空：确认场景仍是 `error-inventory`；确认字段是 `severityText.keyword`（用 `_mapping` 核对，可能不带 `.keyword` 后缀）。

### 步骤 4：按 traceId 关联同一请求的日志

**操作**

从步骤 3 的一条错误日志里复制 `traceId`，查询：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"term":{"traceId":"<替换为实际 trace ID>"}},"sort":[{"time":"asc"}]}'
```

**预期结果**

能看到同一 Trace 下的所有日志，按时间升序排列——先有前台结算日志，后有库存服务日志（或错误日志）。

**看不到时怎么办**

- 只返回一条：部分请求只产生一条日志是正常的；换一个 `traceId` 再试。
- 查询为空：`traceId` 是 `keyword`，用 `term` 精确匹配，不要用 `match`。

### 步骤 5：聚合错误服务（terms aggregation）

**操作**

对 `resource.attributes.service.name` 的 keyword 字段做 terms aggregation，统计错误日志下哪些服务出错最多：

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":0,"query":{"bool":{"filter":[{"range":{"time":{"gte":"now-15m"}}},{"term":{"severityText.keyword":"ERROR"}}]}},"aggs":{"by_service":{"terms":{"field":"resource.attributes.service.name","size":10}}}}'
```

**预期结果**

`aggregations.by_service.buckets` 里出现「订单前台」和「库存服务」两个 bucket（`size:0` 表示不返回命中的原始文档，只要聚合结果）。

**看不到时怎么办**

- 报 field 类型错误：先 `_mapping` 确认字段是 `keyword`（不是 `text`）。`text` 字段不能直接 terms 聚合，需要 `.keyword` 子字段。

### 步骤 6：用 PPL 完成同样的检索

**操作**

打开 OpenSearch Dashboards → Query Workbench（<http://localhost:5601> → 左侧「Query Workbench」），选择 PPL，执行：

```ppl
search source=logs-otel-v1 | where severityText = 'ERROR' | head 20
```

再做一次服务聚合：

```ppl
search source=logs-otel-v1 | where severityText = 'ERROR' | stats count() by resource.attributes.service.name
```

也可以在 API 侧执行（注意单引号转义）：

```bash
curl -s 'http://localhost:9200/_plugins/_ppl' -H 'Content-Type: application/json' \
  --data-binary '{"query": "search source=logs-otel-v1 | where severityText = '\''ERROR'\'' | head 20"}'
```

**预期结果**

- 第一条 PPL 返回与步骤 3 相同的错误日志。
- 第二条返回按服务分组的错误计数，与步骤 5 的 terms aggregation 结果对应。

**看不到时怎么办**

- Query Workbench 报错：确认数据源索引名是 `logs-otel-v1`；确认 `pplEnabled` 已开启（本课数据源已配置）。

### 步骤 7：查找慢 Span

**操作**

先切换慢延迟场景：

```bash
bash platform/scripts/scenario slow-inventory
```

等待 1 分钟，然后先看一条 Span 文档确认延迟字段与单位：

```bash
curl -s 'http://localhost:9200/otel-v1-apm-span/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":1,"sort":[{"startTime":"desc"}]}'
```

在返回的 `_source` 里找到表示耗时的字段（通常是 `durationInNanos`，单位纳秒）。确认后写 range 查询：

```bash
curl -s 'http://localhost:9200/otel-v1-apm-span/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":10,"query":{"range":{"durationInNanos":{"gte":900000000}}},"sort":[{"durationInNanos":"desc"}]}'
```

**预期结果**

- 返回库存服务中耗时超过 900 ms（9 亿纳秒）的 Span。
- 这些 Span 的 `serviceName`（或 `resource.attributes.service.name`）是「库存服务」。

**看不到时怎么办**

- 字段不是 `durationInNanos`：以你在文档里看到的实际字段为准，不要仅凭字段名猜单位。
- 没有慢 Span：确认场景是 `slow-inventory`，再等一个抓取周期。

### 步骤 8：恢复基线

**操作**

```bash
bash platform/scripts/scenario baseline
```

## 六、独立练习

请在不看下一节答案的情况下完成：

1. 用 Query DSL 查询最近 10 分钟日志总条数（用 `_count`）。
2. 用 Query DSL 查库存服务的错误日志（同时按服务名和错误级别过滤）。
3. 用 PPL 查 `TEAM01-BOOK` 相关日志（先核对 SKU 字段路径）。
4. 写一个 terms aggregation，统计日志里出现过的服务名与各自文档数。
5. 说明为什么 `body` 字段不能直接做 terms 聚合（提示：类型）。
6. 说出三种查询语言各自的适用场景。

## 七、参考答案

### 练习 1

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_count?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"range":{"time":{"gte":"now-10m"}}}}'
```

### 练习 2

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"query":{"bool":{"filter":[{"term":{"resource.attributes.service.name":"库存服务"}},{"term":{"severityText.keyword":"ERROR"}}]}}}'
```

### 练习 3

```ppl
search source=logs-otel-v1 | where attributes.sku = 'TEAM01-BOOK' | head 10
```

字段路径以 `_mapping` 核对结果为准（可能是 `sku` 而非 `attributes.sku`）。

### 练习 4

```bash
curl -s 'http://localhost:9200/logs-otel-v1/_search?pretty' -H 'Content-Type: application/json' \
  -d '{"size":0,"aggs":{"svc":{"terms":{"field":"resource.attributes.service.name"}}}}'
```

### 练习 5

`body` 是 `text` 类型，会先分词、建立倒排索引，不能直接做 terms 聚合；`keyword` 类型保存原始值，才能精确匹配和聚合。要用 `body.keyword` 子字段（如果存在）或改用已映射为 `keyword` 的字段。

### 练习 6

Query DSL 表达力最完整、适合 API 与调优；SQL 适合熟悉关系查询的使用者；PPL 适合管道式的日志分析（过滤→统计→排序）。团队应选一种作 Runbook 主语言，同时保留 DSL 排查能力。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能解释「从文档到分片」与「小分片爆炸」。
- [ ] 我能说清 `keyword` 与 `text` 的区别。
- [ ] 我独立写出过查错误日志、按 `traceId` 关联、聚合错误服务三个 DSL 查询。
- [ ] 我用 PPL 完成过同样的检索。
- [ ] 我先核对了延迟字段与单位，再写慢 Span 的 range 查询。
- [ ] 我完成了「恢复基线」步骤。

## 九、延伸阅读

- [Data Prepper 管道](https://docs.opensearch.org/latest/data-prepper/)
- [OpenSearch Query DSL](https://docs.opensearch.org/latest/query-dsl/)
- [OpenSearch PPL](https://docs.opensearch.org/latest/search-plugins/ppl/index/)
- [OpenSearch 索引与映射](https://docs.opensearch.org/latest/field-types/index/)
- 下一课：[第 3 课：Trace Analytics 与故障演练](03-Trace-Analytics与故障演练.md)

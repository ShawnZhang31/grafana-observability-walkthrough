# OpenSearch 日志链路与搜索

## 一、从文档到分片

OpenSearch 将 JSON 文档写入索引。索引分成 primary shards，每个 primary 可有 replica。一条文档根据 routing 定位到一个 primary shard。主分片数是数据分布和并发的重要决策，不是“越多越快”。

小分片爆炸会消耗 heap、cluster state、文件句柄和调度资源。“每服务每天一个索引”在服务数量增长后很容易变成大量小分片。应按大小+时间 rollover，以租户/数据类别合理合并，并设置 ISM 保留策略。

## 二、映射与高基数

| 字段 | 建议类型 | 原因 |
|---|---|---|
| `time` | `date_nanos` | 当前 Data Prepper 日志事件的时间过滤与排序 |
| `resource.attributes.service.name` | `keyword` | 当前日志文档的服务精确过滤和聚合 |
| `severityText.keyword` | `keyword` | 当前日志级别的精确筛选 |
| `body` | `text` | 全文检索；当前 Mapping 没有 keyword 子字段，不可直接做 terms 聚合 |
| `traceId` | `keyword` | 精确关联 |
| 动态业务对象 | 显式白名单/限制 dynamic mapping | 避免 mapping explosion |

动态映射方便实验，但生产日志应使用 index template，控制字段数、类型、analyzer、refresh interval、分片数和 ISM。同名字段今天是字符串、明天是对象会造成 mapping conflict 与拒写。

上表是本课程 Data Prepper 2.16.0 实际生成的字段。其他采集器可能使用 `@timestamp`、`service.name` 或其他字段路径，因此所有查询都应先通过 `_mapping` 或 `_field_caps` 核对，而不是照搬字段名。

## 三、Data Prepper 管道

本课使用统一 OTLP source（端口 21893）接收日志与 Trace，然后按信号路由：

- 日志 -> `log-analytics-plain` -> `logs-otel-v1-*`。
- Trace -> `otel_traces` -> `trace-analytics-plain-raw` -> `otel-v1-apm-span-*`。
- Trace -> `otel_apm_service_map` -> `otel-v2-apm-service-map`。

请阅读 `platform/data-prepper/pipelines/telemetry.yaml`，找出 source、route、buffer、processor、sink，并说明哪一段是有状态的。

## 四、Query DSL 必做实验

### 1. 查最新错误日志

```json
{
  "size": 20,
  "query": {
    "bool": {
      "filter": [
        {"range": {"time": {"gte": "now-15m"}}},
        {"term": {"severityText.keyword": "ERROR"}}
      ]
    }
  },
  "sort": [{"time": "desc"}]
}
```

### 2. 按 trace ID 关联日志

```json
{
  "query": {
    "term": {"traceId": "<替换为实际 trace ID>"}
  },
  "sort": [{"time": "asc"}]
}
```

### 3. 查找慢 Span

先在一条 Span 文档中确认延迟字段和单位，再写 range query。不要仅根据字段名猜测单位。

### 4. 聚合错误服务

对 `resource.attributes.service.name` 的 keyword 字段做 terms aggregation，在错误日志过滤下统计 top services。先查 mapping 确认字段路径：

```bash
curl -s 'http://localhost:9200/logs-otel-v1-*/_mapping?pretty'
```

## 五、Query DSL、SQL 与 PPL 如何选

- Query DSL 表达力最完整，适合 API、模板和精细调优。
- SQL 适合熟悉关系查询的使用者，但不要把分布式搜索引擎当作传统 OLTP 数据库。
- PPL 适合从数据源到过滤、统计、排序的管道式日志分析。

团队应选一种作为 Runbook 主语言，同时保留 Query DSL 排查能力。

## 六、写入雪崩与查询退化

症状：写入队列上升、bulk 拒绝、JVM heap/GC 上升、merge 繁忙、refresh 压力、磁盘 watermark、查询 P99 升高。

处理顺序：

1. 明确是写入、查询、merge、GC、磁盘还是 cluster state 瓶颈。
2. 限制非必要的重查询，降级 debug 日志，保留审计与核心业务日志。
3. 检查 bulk 大小与并发，过小增加开销，过大增加 heap 尖峰和单次重试成本。
4. 检查 mapping explosion、小分片数和过高副本数。
5. 扩容前先证明瓶颈资源；增加节点会触发分片迁移，恢复期可能进一步消耗 I/O 和网络。
6. 记录止血、根因、长期修复和量化回归结果。

## 七、容量估算

```text
每日原始日志 = events/s × avg_event_bytes × 86400
实际磁盘 ≈ 原始量 × 压缩系数 × (主分片+副本) × 保留天数
```

还要为 segment merge、watermark、节点故障恢复、重索引和增长峰值留出空间。压缩系数和每节点吞吐必须来自你们的数据模型与压测，不能使用一个通用常数。

## 八、安全提醒

课程环境禁用 OpenSearch Security 插件。生产必须启用 TLS、认证、细粒度权限、租户不可伪造的身份注入、字段/文档/索引级隔离、审计、脱敏和密钥轮换。只在 Dashboard 里隐藏租户不属于安全隔离。

## 九、官方参考

- [OpenSearch 文档](https://docs.opensearch.org/latest/)
- [Data Prepper](https://docs.opensearch.org/latest/data-prepper/)
- [Trace Analytics 管道](https://docs.opensearch.org/latest/data-prepper/common-use-cases/trace-analytics/)
- [OpenSearch APM 采集配置](https://docs.opensearch.org/latest/observing-your-data/apm/configuring-telemetry-ingestion/)

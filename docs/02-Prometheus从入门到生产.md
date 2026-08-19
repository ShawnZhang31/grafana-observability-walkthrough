# Prometheus 从入门到生产

## 一、先理解模型

Prometheus 把一条时间序列识别为“指标名 + 整组标签”。任何标签值改变都会产生新序列。因此，`user_id`、`request_id`、`order_id`、原始 URL 等无界字段不能成为指标标签，它们应进入日志或 Trace。

| 类型 | 语义 | 实例 | 查询要点 |
|---|---|---|---|
| Counter | 只增不减，重启可归零 | 请求数、错误数 | 用 `rate`/`increase`，不直接看累计值 |
| Gauge | 可增可减 | 队列长度、温度 | 直接查当前值或时间聚合 |
| Histogram | 累计 bucket + sum + count | 请求延迟、大小 | 先 `rate`，再按 `le` 聚合，最后算分位数 |
| Summary | 客户端计算 quantile | 单实例延迟 | quantile 不能跨实例正确聚合 |

## 二、抓取、重标记与入库顺序

1. 服务发现得到 target。
2. `relabel_configs` 处理 target 和 target labels，可在抓取前丢弃整个 target。
3. Prometheus 抓取 `/metrics`。
4. `metric_relabel_configs` 处理样本，发生在本地 TSDB 入库前。高基数止血应用这一层或源端回滚。
5. 样本写入 Head/WAL，后续压块成 block。
6. `write_relabel_configs` 只在 remote_write 发送前过滤，不能解决本地 Head/WAL 高基数。

## 三、PromQL 必做实验

### 1. 请求速率

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
```

### 2. 5xx 错误率

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum by (service) (rate(demo_http_requests_total[5m])), 0.001)
```

### 3. P95 延迟

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (
    rate(demo_http_request_duration_seconds_bucket[5m])
  )
)
```

### 4. 300ms 以内的好请求比例

```promql
sum by (service) (
  rate(demo_http_request_duration_seconds_bucket{le="0.3"}[5m])
)
/
sum by (service) (
  rate(demo_http_request_duration_seconds_count[5m])
)
```

### 5. 检测突增而不是绝对值

```promql
deriv(prometheus_tsdb_head_series[15m]) > 100
```

每个查询都要回答：窗口为什么是这个长度？聚合后保留了哪些标签？分母为 0 时怎么办？如果某个实例重启，Counter reset 是否被正确处理？

## 四、直方图、SLO 与燃烧率

假设月度 SLO 是“99.9% 请求在 300ms 内完成”，错误预算比例是 `0.001`。坏请求比例为：

```promql
1 - (
  sum by (service) (rate(demo_http_request_duration_seconds_bucket{le="0.3"}[5m]))
  /
  sum by (service) (rate(demo_http_request_duration_seconds_count[5m]))
)
```

`burn rate = 实际坏请求比例 / 0.001`。多窗口告警要求长窗口与短窗口同时超标，长窗口控制预算消耗，短窗口确认问题仍在持续。不能直接用 P99 `< 300ms` 代替这个 SLO，因为 SLO 定义的是阈值内的好事件比例，而分位数是根据 bucket 插值的分布位置。

## 五、规则与告警

课程已在 `platform/prometheus/rules/training.yml` 预置录制规则和告警。学员修改后先检查：

```bash
docker compose -f platform/compose.yaml exec prometheus \
  promtool check rules /etc/prometheus/rules/training.yml
```

好告警的标准：对用户或 SLO 有影响；有 owner 与 severity；描述当前值和影响；有可执行 Runbook；已考虑无流量、缺失序列、窗口和 `for`。

## 六、高基数与 WAL 故障演练（纸上+可选实操）

情景：发版后把 `user_id` 和 `request_id` 加到 HTTP 指标，20 分钟后 Head series 暴涨并 OOM，重启后 WAL replay 再次 OOM。

处置顺序：

1. 对齐发版时间，查 `prometheus_tsdb_head_series`、Head chunks、内存、GC、scrape samples。
2. 服务可用时查 `/api/v1/status/tsdb`；离线用 `promtool tsdb analyze`。
3. 回滚埋点或用 `metric_relabel_configs` 在本地入库前丢标签/序列。
4. 修配置只能阻止新坏样本，WAL 中旧样本重放仍可能 OOM。优先临时增加资源完成 replay。
5. 只有在业务接受数据缺口、且已备份后，才可考虑移走受影响 WAL/checkpoint。
6. 永久治理：基数预算、CI 检查、预发压测、增长率告警、有界标签字典和责任人。

## 七、remote_write 与 HA

- 两个 Prometheus HA 副本抓取相同 target 会产生双份样本，remote_write 本身不保证后端自动去重。
- 使用相同 cluster/region 标签和不同 replica 标签，由明确支持 HA 的远端存储或查询层去重。
- 监控 pending、failed、retried、dropped、shards、queue capacity 和“最新成功时间落后当前时间多少”。
- 增加 shard 提高并发，也同时增加内存、连接和中心压力；盲目扩大 capacity 可能把网络事故变成 OOM。
- 恢复时的可用写入能力必须大于“实时写入+追赶积压”，否则永远追不上。

## 八、课后作业

1. 为“99.9% 请求在 300ms 内”写 5m、30m、1h、6h 录制规则和两组多窗口告警。
2. 写一个检测“流量为零”与“指标序列缺失”的告警，解释两者差异。
3. 给现有直方图选新 bucket，保证 300ms SLO 的阈值精确对齐。
4. 估算 1000 targets、每 target 1200 series、15s 抓取、双副本时的 samples/s。

## 九、官方参考

- [Prometheus 官方文档](https://prometheus.io/docs/introduction/overview/)
- [Exporter 编写规范](https://prometheus.io/docs/instrumenting/writing_exporters/)
- [PromQL 函数](https://prometheus.io/docs/prometheus/latest/querying/functions/)
- [配置参考](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)

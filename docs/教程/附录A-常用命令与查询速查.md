# 附录 A：常用命令与查询速查

本附录用于已经理解原理后的快速回忆，不能代替正文课程。复制查询前先确认时间范围、标签和值是否符合自己的环境。

## 1. LGTM 环境管理

以下命令对应 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 的 `platform-lgtm/` 环境。OpenSearch 相关命令见[独立选修课程](../15-OpenSearch独立选修课程.md)，不在这里重复。

启动全部服务：

```bash
cd platform-lgtm
docker compose -f compose.yaml up -d
```

七项实时性自检：

```bash
./scripts/verify-live-data.sh
```

健康基线、注入 25% 错误、恢复：

```bash
./scripts/scenario baseline
./scripts/scenario error-inventory
./scripts/scenario baseline
```

查看服务：

```bash
docker compose -f compose.yaml ps
```

查看 Alloy 最近日志：

```bash
docker compose -f compose.yaml logs --tail=100 alloy
```

停止但保留数据：

```bash
./scripts/stop.sh
```

## 2. 手工业务请求

使用 k6 列表中不存在的 SKU，便于在日志和 Trace 中识别：

```bash
curl -fsS -X POST 'http://localhost:8080/api/checkout?sku=TEAM01-PEN'
```

查看服务健康：

```bash
curl -fsS 'http://localhost:8080/health'
curl -fsS 'http://localhost:8081/health'
```

查看故障参数：

```bash
curl -fsS 'http://localhost:8081/admin/chaos'
```

## 3. Prometheus API

健康：

```bash
curl -fsS 'http://localhost:9090/-/ready'
```

即时查询：

```bash
curl -fsSG \
  --data-urlencode 'query=sum(rate(demo_http_requests_total[1m]))' \
  'http://localhost:9090/api/v1/query'
```

Targets：

```bash
curl -fsS 'http://localhost:9090/api/v1/targets'
```

规则：

```bash
curl -fsS 'http://localhost:9090/api/v1/rules'
```

## 4. PromQL

所有 Target：

```promql
up
```

订单请求速率：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))
```

按服务请求速率：

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
```

按服务 5xx 比例：

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum by (service) (rate(demo_http_requests_total[5m])), 0.001)
```

按服务 P95：

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (
    rate(demo_http_request_duration_seconds_bucket[5m])
  )
)
```

300 ms 内好请求比例：

```promql
sum by (service) (
  rate(demo_http_request_duration_seconds_bucket{le="0.3"}[5m])
)
/
clamp_min(
  sum by (service) (rate(demo_http_request_duration_seconds_count[5m])),
  0.001
)
```

最近一分钟无流量：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m])) < 0.1
```

Alloy 接收 Span（OTel 组件指标沿用 `otelcol_` 前缀）：

```promql
sum(rate(otelcol_receiver_accepted_spans_total[1m]))
```

Alloy 发送失败：

```promql
sum(rate(otelcol_exporter_send_failed_spans_total[1m]))
```

注意：具体指标名会随 Alloy 版本变化，应先在 Prometheus 自动补全中搜索 `otelcol_`。

## 5. Loki 与 Tempo API

Loki 查询：

```bash
curl -fsSG \
  --data-urlencode 'query={service_name="订单前台"}' \
  'http://localhost:3100/loki/api/v1/query_range?limit=10'
```

Tempo Trace 搜索：

```bash
curl -fsSG \
  --data-urlencode 'q={ resource.service.name = "订单前台" }' \
  'http://localhost:3200/api/search?limit=10'
```

查询到数据只能证明写入过数据，不能证明现在仍实时——必须核对最新样本/日志的时间。OpenSearch 的集群健康、索引列表与 `_count` 查询属于[独立选修课程](../15-OpenSearch独立选修课程.md)附录范围，本课程不使用。

## 6. LogQL

按服务查看日志：

```logql
{service_name="订单前台"}
```

过滤错误文本：

```logql
{service_name="订单前台"} |= "失败"
```

按 Structured Metadata 中的 Trace ID 过滤：

```logql
{service_name="订单前台"} | trace_id = "<TRACE_ID>"
```

每分钟错误日志数量：

```logql
sum by (service_name) (
  count_over_time({service_name=~"订单前台|库存服务"} | severity_text = "ERROR" [1m])
)
```

这些查询在 Loki 部署、OTLP 属性映射与字段名实际一致后执行。

## 7. TraceQL

按服务：

```traceql
{ resource.service.name = "订单前台" }
```

错误 Trace：

```traceql
{ resource.service.name = "库存服务" && status = error }
```

慢 Span：

```traceql
{ resource.service.name = "库存服务" && duration > 800ms }
```

查询语法必须以锁定 Tempo 版本为准；属性名称还要与实际 OTel 语义约定一致。

## 8. Grafana 常用入口

| 功能 | 页面路径 |
|---|---|
| Explore | 左侧导航 → Explore |
| Dashboard | 左侧导航 → Dashboards |
| Data sources | Connections → Data sources |
| Alert rules | Alerting → Alert rules |
| Contact points | Alerting → Contact points |
| Notification policies | Alerting → Notification policies |
| Users/Teams | Administration → Users and access |
| Plugins | Administration/Connections → Plugins and data |

不同 Grafana 版本的导航名称可能略有变化，优先使用页面搜索，不要只依赖固定菜单层级。

## 9. Git 与配置检查

查看变更：

```bash
git status --short
```

检查 Prometheus 配置（在容器中）：

```bash
docker compose -f platform-lgtm/compose.yaml exec prometheus \
  promtool check config /etc/prometheus/prometheus.yml
```

如果当前目录已经是 `platform-lgtm`，命令中的 Compose 路径应改为 `compose.yaml`，不要混用工作目录。

## 10. 证据记录最小格式

```text
现象：
开始时间：
查询时间范围：
查询/命令：
结果：
解释：
替代解释：
下一步验证：
恢复证据：
```

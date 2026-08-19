# OpenTelemetry 从埋点到 Collector

## 一、OpenTelemetry 是什么

OpenTelemetry 定义 API、SDK、语义约定、OTLP 协议和 Collector。它的主要价值是生成和传输厂商中立的观测数据，不是自己提供一个通用长期存储。

### 三种信号与 Resource

- Metrics：窗口内聚合的数字，适合告警和趋势。
- Logs：离散事件和详细上下文，适合检索与审计。
- Traces：一次请求跨进程的因果路径，适合定位慢点和错误边界。
- Resource：产生信号的实体，如 `service.name`、`service.instance.id`、环境、地域、集群。它不是每次请求的属性。

## 二、埋点三层

1. 零代码/自动埋点：快速得到 HTTP、数据库、消息队列等通用 Span。
2. 手工埋点：补充“创建订单”等业务 Span、业务指标和有界属性。
3. 语义治理：统一属性名、单位、枚举值、数据所有者和基数预算。

课程代码同时使用 FastAPI/HTTPX 自动埋点和“检查库存”“创建订单”手工 Span。请阅读 `platform/demo-app/frontend.py`，说明哪些属性可以进指标，哪些只应留在 Trace/日志。

## 三、Trace 传播

W3C Trace Context 常用 `traceparent` 携带 trace ID、parent span ID 和采样标志。HTTPX 自动埋点负责注入，FastAPI 自动埋点负责提取。如果订单前台和库存服务的 Span 不在同一 Trace，优先检查传播，不是后端查询。

实验：用浏览器或 API 调用一次 `/api/checkout`，在 OpenSearch APM 中找到 Trace，验证根 Span -> HTTP 客户端 Span -> 库存服务端 Span 的父子关系。

## 四、Collector 五种组件

| 组件 | 作用 | 本课实例 |
|---|---|---|
| Receiver | 接收数据 | OTLP gRPC/HTTP |
| Processor | 限内存、补资源、过滤、批处理 | memory_limiter/resource/batch |
| Exporter | 发到后端 | OTLP -> Data Prepper，OTLP/HTTP -> Prometheus |
| Connector | 连接两条 pipeline，既是 exporter 又是 receiver | span_metrics |
| Extension | 非数据管道能力 | health_check |

管道顺序有意义：`memory_limiter` 应靠前，在数据继续扩张前拒绝；`batch` 通常靠后，提高导出效率。处理器是按列表顺序执行，不是同时执行。

## 五、实验：修改 Collector 管道

### 任务 A：过滤健康检查 Trace

在 traces pipeline 的 batch 前增加 filter processor，丢弃 `/health` Span。修改前后比较 Span 接收率、OpenSearch 写入量和业务 Trace 完整性。不要用宽泛正则把所有含 `health` 的业务操作丢弃。

### 任务 B：脱敏

用 transform/attributes processor 删除模拟的 `user.email`、`http.request.header.authorization`。验证脱敏发生在数据离开受信任边界之前。

### 任务 C：分析 Span Metrics

```promql
sum by (service_name, span_name, status_code) (
  rate(traces_span_metrics_calls_total[1m])
)
```

检查 span name 是否低基数。如果名称中出现订单 ID/SKU 的无界值，Span Metrics 会把 Trace 的高基数放大到时序数据库。

## 六、采样的正确问题

- Head sampling 在 Trace 刚开始时决定，成本低，但当时不知道后续是否慢/错。
- Tail sampling 在看到较完整 Trace 后决定，可保留错误和慢 Trace，但必须缓存未决策 Span，是有状态高成本处理。
- 水平扩展 tail sampling 前，必须按 trace ID 一致性路由，使同一 Trace 的 Span 到达同一实例。
- 按 `service.name` 路由可适用某些 span-to-metrics 聚合，但不能替代 tail sampling 所需的 trace ID 路由。
- 采样 Trace 不等于采样核心指标或审计日志。不同信号应有不同保留策略。

## 七、可靠性与扩展

监控至少包括 accepted/refused、sent/send_failed、queue size/capacity、retry、CPU、RSS、GC、batch size 和两端速率。“接收成功”只表示进了 Receiver，不表示已写入最终后端。

课程使用内存 sending queue。生产中若开启持久化队列，要明确磁盘容量、fsync/性能、本地磁盘损坏、容器重调度与 RPO 之间的关系；不能将“有一个文件队列”等同于零丢失。

## 八、官方参考

- [OpenTelemetry 概览](https://opentelemetry.io/docs/what-is-opentelemetry/)
- [Collector](https://opentelemetry.io/docs/collector/)
- [Collector 扩展](https://opentelemetry.io/docs/collector/extend/)
- [Collector 水平扩展](https://opentelemetry.io/docs/collector/scaling/)
- [OTLP 导出器配置](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/)

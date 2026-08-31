# OpenSearch 选修课程：日志检索与 Trace 分析

> 课程定位：这是 [LGTM 核心课程](../lgtm/README.md) 的一门**独立选修课**，围绕 OpenSearch / Data Prepper 讲授日志索引、Query DSL / PPL 检索、Trace Analytics 与服务地图。它不依赖 LGTM 核心课程的任何章节、场景或 Compose，使用仓库独立的 `platform/` 环境。

这套选修不是把 LGTM 的 Loki / Tempo 换成 OpenSearch 再讲一遍，而是专门讲 OpenSearch 那一套**不同心智模型**的能力：倒排索引、映射与分片、Query DSL / PPL、索引生命周期（ISM）、Trace Analytics 与服务地图。

## 1. 为什么单独开一门选修

Grafana 推荐的全栈是 Prometheus + Alloy + Loki + Tempo（LGTM）。但不少团队已经持有 Elasticsearch/OpenSearch 栈，或需要学习通用的大规模日志检索。把两条主线混在一门课里会混淆三件事：

1. **数据路径**：日志/Trace 一会儿进 Loki/Tempo，一会儿进 Data Prepper/OpenSearch，分不清主线与对比链路。
2. **心智模型**：OpenSearch 的索引、映射、分片、倒排索引、ISM 与 Loki 的 Stream/标签/TSDB 是两套模型。
3. **资源冲突**：两套日志/Trace 后端同时运行会占满课堂机器内存。

因此本课单独成册，与 LGTM 核心课程使用**两套独立环境、两套独立讲义**，可只选其一，也可先核心后选修。

## 2. 适合谁

- 团队现有或计划使用 Elasticsearch/OpenSearch 作为日志与 Trace 后端。
- 需要掌握 Query DSL、PPL、索引模板、分片与生命周期治理的开发、运维与平台人员。
- 已完成 LGTM 核心课程第 1—3 课（至少掌握 Prometheus 指标链路），想对比两种后端取舍的学员。

先修要求：会用终端、浏览器和 Docker；能阅读基本 HTTP、JSON 与 YAML。不要求提前掌握 DSL/PPL。

## 3. 课程内容

| 顺序 | 课程 | 建议时间 | 学完后的可验证能力 |
|---:|---|---:|---|
| 1 | [环境与 OpenSearch 数据流](01-环境与OpenSearch数据流.md) | 4—6 小时 | 启动环境、画清 OTel→Collector→Data Prepper→OpenSearch 链路、发出第一笔请求并检索到它 |
| 2 | [日志检索与 Query DSL / PPL](02-日志检索与Query-DSL-PPL.md) | 6 小时 | 读懂索引/映射/分片，独立写 DSL/PPL 查错误、按 traceId 关联、聚合 |
| 3 | [Trace Analytics 与故障演练](03-Trace-Analytics与故障演练.md) | 6 小时 | 用服务地图定位、在限定时间内完成发现→定位→恢复→复盘 |

辅助资料：

- [常用命令与查询速查](附录-命令与查询速查.md)

## 4. 环境启动方法

本课程环境在 `platform/` 目录，与 LGTM 核心课程环境（`platform-lgtm/`）**互斥运行**，课堂机器不要同时启动两套。

```bash
cd platform
./scripts/start.sh
```

首次启动会下载数个较大镜像，建议培训前提前完成。启动后运行七项实时性自检：

```bash
./scripts/verify-live-data.sh
```

场景控制与故障注入统一走 `scenario` 控制器（每次切换会在 Grafana 写入 Annotation）：

```bash
./scripts/scenario baseline           # 恢复基线：0% 失败、20—80ms 延迟
./scripts/scenario error-inventory    # 库存 25% 失败
./scripts/scenario slow-inventory     # 库存延迟 900—1500ms
./scripts/scenario data-prepper-down  # 停止 Data Prepper 3 分钟（自动恢复）
./scripts/scenario baseline           # 恢复
```

停止环境（保留数据卷）：

```bash
./scripts/stop.sh
```

## 5. 环境入口

| 页面/服务 | 地址 | 用途 |
|---|---|---|
| Grafana | <http://localhost:3001> | 指标、日志、Trace 三信号查询（`admin`/`admin`） |
| Prometheus | <http://localhost:9090> | 指标查询、Targets、Rules |
| OpenSearch API | <http://localhost:9200> | REST API、Query DSL、索引与分片实验 |
| OpenSearch Dashboards | <http://localhost:5601> | Trace Analytics、服务地图 |
| 订单前台 | <http://localhost:8080/docs> | 业务 API 与 `/metrics` |
| 库存服务 | <http://localhost:8081/docs> | 业务 API 与故障注入 `/admin/chaos` |
| Health Exporter | <http://localhost:9108/metrics> | 依赖健康探测指标 |

## 6. 数据路径

```text
指标：应用 /metrics ──Prometheus 拉取──> Grafana 发 PromQL 查询
日志：应用 OTel Logs ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch ──> Grafana / Dashboards 查询
Trace：应用 OTel Traces ──OTLP──> Collector ──OTLP──> Data Prepper ──> OpenSearch ──> Trace Analytics / 服务地图
```

指标以 Prometheus 主动拉取为主；Collector 还会把 Span 聚合出的 `span_metrics` 经 OTLP 推给 Prometheus。日志和 Trace 由应用推送，经 Collector 统一接收后交给 Data Prepper，再写入 OpenSearch 的日志、Trace、服务地图三类索引。

## 7. 安全边界

- 本环境使用弱口令、禁用 OpenSearch Security 插件并直接暴露端口，仅限本机隔离学习，不得对公网开放。
- 不把真实 Token、密码、Cookie 或用户数据写进仓库和截图。
- 不把 `request_id`、用户 ID 等高基数字段设计成指标标签或滥用索引字段。
- 实验中的「禁用安全配置」只是教学简化，不得直接照搬到生产。

准备好后，从[第 1 课：环境与 OpenSearch 数据流](01-环境与OpenSearch数据流.md)开始。

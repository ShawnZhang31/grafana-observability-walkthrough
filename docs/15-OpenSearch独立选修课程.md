# OpenSearch 独立选修课程：日志检索与 Trace 分析

> 课程定位：这是一门**完全独立**的选修课程，与 [Grafana 可观测全栈培训课程规划](14-Grafana可观测全栈培训课程规划.md)（LGTM 核心课程）互不包含、互不依赖。本课程围绕 OpenSearch/Data Prepper 讲授日志索引、Query DSL/PPL 检索、Trace Analytics 与后端对比。
> 课程状态：本课程使用仓库现有 `platform/` 环境，**今天即可完整运行**；LGTM 核心课程环境（`platform-lgtm/`）仍在建设中。

## 一、为什么把 OpenSearch 拆成独立课程

Grafana 推荐的全栈是 Prometheus + Alloy + Loki + Tempo（LGTM）。但不少团队已经持有 Elasticsearch/OpenSearch 技术栈，或者需要学习通用的大规模日志检索能力。把两条主线混在同一门课里会造成三方面混淆：

1. **数据路径混淆**：日志/Trace 一会儿进 Loki/Tempo，一会儿进 Data Prepper/OpenSearch，学员分不清主线与对比链路。
2. **能力边界混淆**：OpenSearch 的索引、映射、分片、ISM 治理与 Loki 的 Stream/标签/TSDB 是完全不同的心智模型，混合讲授容易形成"只会复制查询"的假熟练。
3. **资源冲突**：两套日志/Trace 后端同时运行会占满课堂机器内存，任何一边卡顿都会拖累整堂课。

因此本课程单独成册，与 LGTM 核心课程使用**两套独立环境、两套独立讲义**，学员可以只选其一，也可以先核心后选修。

## 二、适合谁

- 团队现有或计划使用 Elasticsearch/OpenSearch 作为日志与 Trace 后端。
- 需要掌握 Query DSL、PPL、索引模板、分片与生命周期治理的开发、运维与平台人员。
- 已经完成 LGTM 核心课程第 1—3 天（至少掌握 Prometheus 指标链路），希望对比两种后端取舍的学员。

先修要求：会使用终端、浏览器和 Docker；能阅读基本 HTTP、JSON 与 YAML。本课程不要求提前掌握 DSL/PPL。

## 三、课程内容与文档映射

本课程直接复用仓库现有讲义，不需要重写。建议选修为 **3 天 / 18 小时**，也可压缩为 [两天四场景演练方案](12-两天四场景培训演练方案.md)（12 小时）。

| 选修天 | 主题 | 使用文档 | 当天可验收产物 |
|---:|---|---|---|
| 1 | OpenSearch 环境、数据流与日志链路 | [实验环境与数据流](01-实验环境与数据流.md)、[OpenSearch 日志链路与搜索](05-OpenSearch日志链路与搜索.md) | 索引/映射/分片说明与一组 DSL/PPL 查询 |
| 2 | 端到端排障与 Trace Analytics | [端到端排障与故障演练](06-端到端排障与故障演练.md)、[OpenTelemetry 从埋点到 Collector](04-OpenTelemetry从埋点到Collector.md) | 含时间线、Trace ID 与日志证据的故障报告 |
| 3 | 生产架构治理与考核 | [生产架构治理与容量规划](08-生产架构治理与容量规划.md)、[学员考核题](10-学员考核题.md)、[参考答案与评分标准](11-参考答案与评分标准.md) | 容量/分片/ISM 治理方案与考核答卷 |

与核心课程重叠的基础内容（Prometheus、Grafana 面板）直接引用对应文档作为前置阅读，不在本课程内重复讲授：

- 指标基础：[Prometheus 从入门到生产](02-Prometheus从入门到生产.md)
- Grafana 基础：[Grafana 从可视化到扩展平台](03-Grafana从可视化到扩展平台.md)
- 零基础操作引导：[学员逐步操作手册](13-学员逐步操作手册.md)
- 讲师侧：[讲师手册](09-讲师手册.md)
- 课程总览：[课程总览与学习路线](00-课程总览与学习路线.md)

## 四、课程环境（今天就能运行）

本课程环境就是仓库现有的 `platform/` 目录，与 LGTM 核心课程的 `platform-lgtm/`（已实施）完全分离。

前置条件：Docker Desktop，建议至少分配 6 GB 内存、8 GB 可用磁盘。

```bash
cd platform
./scripts/start.sh
./scripts/check.sh
```

| 入口 | 地址 | 说明 |
|---|---|---|
| Grafana | <http://localhost:3001> | `admin/admin`，已预置中文仪表板 |
| Prometheus | <http://localhost:9090> | PromQL、Targets、Rules、Alerts |
| OpenSearch Dashboards | <http://localhost:5601> | 日志、Trace、APM 和服务地图 |
| OpenSearch API | <http://localhost:9200> | REST API、Query DSL、索引与分片实验 |
| 订单前台 | <http://localhost:8080/docs> | 业务 API 与实时 `/metrics` |
| 库存服务 | <http://localhost:8081/docs> | 业务 API 与故障注入接口 |
| Health Exporter | <http://localhost:9108/metrics> | 依赖健康探测指标 |

实时流量由 k6 持续产生（约 6 次结算请求/秒）；一键故障注入与恢复：

```bash
./scripts/chaos-on.sh    # 注入 35% 错误率与高延迟
./scripts/chaos-off.sh   # 恢复基线（3% 失败率、20-80ms 延迟）
./scripts/stop.sh        # 停止但保留数据
```

## 五、与 LGTM 核心课程的关系

| 维度 | LGTM 核心课程 | 本选修课程 |
|---|---|---|
| 日志/Trace 主线 | OTel → Alloy → Loki / Tempo | OTel → Collector → Data Prepper → OpenSearch |
| 查询语言 | LogQL / TraceQL | Query DSL / PPL |
| 心智模型 | Stream、标签、Structured Metadata、TSDB | 索引、映射、分片、倒排索引、ISM |
| 环境目录 | `platform-lgtm/`（已实施） | `platform/`（当前可运行） |
| 建议对象 | 全部学员 | 已有 ES/OS 栈或有检索需求的团队 |
| 相互关系 | 不含本课程任何内容 | 建议先修核心课程指标基础 |

两套环境**互斥运行**：课堂机器不要同时启动 `platform/` 与 `platform-lgtm/`，避免内存不足。核心课程的任何章节、场景、Compose 与讲义中都不再出现 OpenSearch；同样，本课程讲义也不假设 Loki/Tempo 存在。

## 六、什么时候选这门课

- 生产环境已经是 Elasticsearch/OpenSearch，短期内不会迁移到 Loki/Tempo。
- 需要深入学习倒排索引、映射、分片、副本、ISM 生命周期与大规模日志检索优化。
- 需要与 Loki 做真实的后端选型对比（成本、算子、运维负担、团队技能）。

如果团队从零搭建 Grafana 体系且没有历史包袱，直接选择 LGTM 核心课程即可，不需要先学本课程。

## 七、安全边界

- 当前环境使用弱口令、禁用 OpenSearch 安全插件并直接暴露端口，仅限本机隔离学习，不得对公网开放。
- 不把真实 Token、密码或用户数据写进仓库和截图。
- 不把 `request_id`、用户 ID 等高基数字段设计成指标标签或滥用索引字段。
- 实验中的"禁用安全配置"只是教学简化，不得直接照搬到生产。

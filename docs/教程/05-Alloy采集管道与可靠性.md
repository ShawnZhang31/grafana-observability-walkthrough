# 第 5 课：Alloy 采集管道与可靠性

> 本课解决的问题：Alloy 这条可观测数据管道由哪些组件组成、如何配置，以及当 Loki/Tempo 后端故障时管道会发生什么——积压、拒收、丢弃、数据缺口，以及为什么 Prometheus 指标不应该一起消失。
>
> 环境状态：本课属于 LGTM 核心课程，使用 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节；理论部分现在就可以学。本课不含 OpenSearch。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 Collector 数据面 receiver、processor、exporter、connector、extension 五类组件的职责。
2. 把 Alloy 的 `otelcol.*` 组件一一对应到标准 OTel Collector Pipeline 的组成部分。
3. 从应用 OTLP Endpoint 顺 Alloy 配置画出日志和 Trace 的完整组件图。
4. 证明日志只导向 Loki、Trace 只导向 Tempo，而 Prometheus 指标不经过这条管道。
5. 用 Resource 属性与 Transform 处理器补充属性、删除敏感字段，并重载验证。
6. 用 Alloy 自身指标观察 accepted、sent、failed、refused 与发送队列，并在 `log-storm` 下读出变化。
7. 执行 `loki-down` 和 `tempo-down` 故障实验，按"实测批速率 × 180 秒"核算队列容量，如实记录故障时间线与数据缺口。
8. 解释发送队列、重试、Backpressure、拒收与丢弃的边界，以及"默认内存队列 + 有限重试"为什么不构成零丢失承诺。
9. 从 Alloy UI、日志和自身指标定位一个错误的导出 Endpoint。
10. 给出生产 Agent/Gateway 拓扑及容量、HA、限流建议，并回答"Loki/Tempo 故障为什么不应该让 Prometheus 指标一起消失"。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 55 分钟 |
| 组件图与路径验证（步骤 1～3） | 45 分钟 |
| Resource 属性与敏感字段删除（步骤 4） | 30 分钟 |
| log-storm 与队列指标（步骤 5） | 30 分钟 |
| loki-down 故障时间线（步骤 6～9） | 75 分钟 |
| tempo-down 对比实验（步骤 10） | 40 分钟 |
| 错误 Endpoint 排障（步骤 11） | 30 分钟 |
| 生产拓扑建议与产物整理（步骤 12～13） | 35 分钟 |
| 独立练习与复盘 | 30 分钟 |
| 合计 | 约 6 小时 |

## 三、前置知识

开始前请确认你已经：

- 完成第 1 课，能运行 `platform-lgtm/scripts/verify-live-data.sh` 并读懂七项检查。
- 完成第 4 课，知道应用如何用 OTel SDK 产生日志和 Trace、`service.name` 等 Resource 字段的含义。
- 会写基本 PromQL（`rate`、`sum`、`by`）和基本 LogQL/TraceQL 查询，会用 `docker compose -f platform-lgtm/compose.yaml ps/logs` 查看容器状态与日志。

本课所有命令从仓库根目录（例如 `/Users/shawn/workspace/可观测培训`）执行。

## 四、必要理论

### 4.1 为什么应用不把日志和 Trace 直接发给 Loki/Tempo

直接发送也能工作，但每个应用都要各自解决一批相同的问题：后端地址变更、认证、批处理、重试、内存保护、字段清洗、采样策略。Collector 把这些横切关注点集中到一条可维护的管道上，应用只负责"把数据发到最近的采集点"。Alloy 就是本课程选用的 Collector 发行版（Grafana Labs 出品，内置 OTel Collector 组件体系）。注意边界：本课程的 Prometheus 指标走 `/metrics` Pull 主链路，**不经过** Alloy 的 OTLP 管道。

### 4.2 数据面五类组件

| 类别 | 职责 | 本课例子 |
|---|---|---|
| receiver | 接收数据、解码协议 | `otelcol.receiver.otlp`（4317/gRPC、4318/HTTP） |
| processor | 修改、过滤、抽样、攒批、限流 | Batch、Memory Limiter、Attributes、Transform、Tail Sampling |
| exporter | 把数据发送到后端 | `otelcol.exporter.otlphttp`（→ Loki、→ Tempo） |
| connector | 跨信号派生（收一种信号、产另一种） | servicegraph、spanmetrics（**本课默认关闭**，派生指标由 Tempo metrics-generator 承担） |
| extension | 不参与数据流的横切能力 | `otelcol.extension.auth`（集中认证） |

connector 默认关闭的原因：若 Alloy 与 Tempo metrics-generator 同时生成服务图/spanmetrics，Prometheus 里会出现两份重复且语义可能不同的序列，课程契约只保留 metrics-generator 一处派生。

### 4.3 Alloy 组件图与标准 OTel Collector Pipeline 的对应

Alloy 的 `otelcol.*` 组件与上游 OTel Collector 组件一一对应，另有 Alloy 原生的 `prometheus.*`、`loki.*` 等组件。本课环境的目标形态（实施后以 `platform-lgtm/alloy/config.alloy` 实际内容为准）：

```text
订单前台 ──OTLP/gRPC──┐
库存服务 ──OTLP/gRPC──┤
                      v
        otelcol.receiver.otlp (4317/4318)
                      │
                      v
  memory_limiter → batch → attributes/transform   (保护、攒批、补充属性、脱敏)
                      │
        ┌─────────────┴──────────────┐
        v                            v
otelcol.exporter.otlphttp "loki"   otelcol.exporter.otlphttp "tempo"
  endpoint=http://loki:3100/otlp     endpoint=http://tempo:3200
        │                            │
        v                            v
      Loki                         Tempo
```

要点：

- 日志和 Trace 从同一个 receiver 进入，在 exporter 处按信号分叉；OTLP metrics 信号在本课环境默认关闭；发送队列和重试是 exporter 的内建能力（`sending_queue`、`retry_on_failure`），不是单独的组件。
- Prometheus 不在图中：它直接抓取应用的 `/metrics`，同时抓取 Alloy、Loki、Tempo、Grafana 的自身指标（自监控）。

### 4.4 常用 Processor：为什么需要它们

| Processor | 做什么 | 为什么需要 |
|---|---|---|
| Batch | 把多条记录攒成一个请求发送 | 减少小包网络请求，提高后端吞吐；引入少量延迟 |
| Memory Limiter | 内存超限时拒收或丢弃 | 防止故障期间 Alloy 自身 OOM 拖垮整条管道 |
| Attributes / Resource | 增删改属性与 Resource 字段 | 统一补充稳定属性（如 `deployment.environment.name`） |
| Filter | 按条件丢弃或保留数据 | 去掉无价值的调试信号，控制成本 |
| Transform | 用 OTTL 语句改写、删除字段 | 数据脱敏、归一化、字段治理 |
| Tail Sampling | 观察完整 Trace 后按策略保留 | 错误/慢 Trace 优先保留（第 4 课 `tail-errors` Profile）；是**有状态**的 |

Tail Sampling 的有状态约束：采样决策需要看到一条 Trace 的所有 Span。若 Alloy 横向扩展为多实例，必须保证同一 Trace 的所有 Span 路由到同一实例（例如按 `trace_id` 一致性路由），否则每个实例只看到部分 Span，决策不完整。

### 4.5 发送队列、重试与可靠性边界

exporter 到后端之间隔着：

```text
处理完成的数据 ──> 发送队列(内存, queue_size/capacity) ──> 网络发送 ──> 后端
                        │                                    │
                    队列满: enqueue failed(拒收)        失败: 指数退避重试
                                                              │
                                              超过 max_elapsed_time: 丢弃该批次
```

- **发送队列**：默认是**内存队列**，解耦处理与发送，允许后端短暂故障时积压。容量由 `sending_queue.queue_size`（批次数）决定，用 `otelcol_exporter_queue_size` / `otelcol_exporter_queue_capacity` 观察。
- **Backpressure**：队列满后新批次被拒收（`otelcol_exporter_enqueue_failed_*` 增长），内存限制器也会拒收或丢弃——这是有边界的拒绝，压力不会无限堆积成 OOM。
- **重试**：`retry_on_failure` 默认指数退避（initial_interval 5s、max_interval 30s、max_elapsed_time 300s），失败计数为 `otelcol_exporter_send_failed_*`。
- **重放边界**：默认内存队列 + 有限重试**不构成零丢失承诺**。三种缺口来源：队列溢出被拒收；重试超时被丢弃；**Alloy 进程重启导致内存队列整体丢失**。要接近可靠投递需要外部持久队列（如 Kafka）。
- 本课做法：按**实测批速率 × 180 秒**配置 3 分钟队列容量，并用真实故障实验核对——溢出就是溢出，如实记录，不承诺"故障三分钟一定完整回放"。

### 4.6 OTLP gRPC/HTTP、TLS、认证与 Secret

| 环节 | 本课协议 | 说明 |
|---|---|---|
| 应用 → Alloy | OTLP/gRPC `http://alloy:4317` | gRPC 高效；防火墙受限时可用 4318 的 HTTP |
| Alloy → Loki | OTLP/HTTP `http://loki:3100/otlp` | 课程契约：Loki 原生 OTLP 日志入口，使用 `otelcol.exporter.otlphttp` |
| Alloy → Tempo | OTLP/HTTP `http://tempo:3200` | Tempo 的 OTLP/HTTP 入口 |

生产环境的差异（课堂为单机明文 HTTP，仅限教学）：跨网络传输必须启用 **TLS**（遥测数据往往含敏感字段）；exporter 可用 `auth` 头或 `otelcol.extension.auth` 集中**认证**；Alloy 通过 `secret` 类型或环境变量注入**密码/Token**，配置文件中不出现明文凭据，Secret 不进 Git；**数据脱敏**在 processor 层（Transform）完成，保证敏感字段根本不会到达后端，而不是查询时再遮挡。

### 4.7 Agent、Gateway 与混合部署

| 模式 | 形态 | 适用 |
|---|---|---|
| Agent | 每台机器/每个 Pod 一个 Alloy，就近采集，只做轻处理 | 大规模多节点、爆炸半径小 |
| Gateway | 中心化实例，集中路由、认证、凭据和全局策略 | 后端集中、策略统一 |
| 混合 | 边缘 Agent 收 + 中心 Gateway 处理路由 | 生产常见形态 |
| 课堂单体 | 单实例收两个应用的日志与 Trace | 教学环境，对应"小网关" |

水平扩展：无状态组件（receiver、batch、attributes 等）可任意复制并前置负载均衡；有状态能力（Tail Sampling、单实例队列）必须按一致性路由处理（见 4.4），且任何复制都不改变 4.5 的可靠性边界。

### 4.8 可观测系统必须监控自己

管道是观测别人的系统，但它自己也会坏。本课用到的自监控指标（由 Prometheus 抓取 Alloy，`otelcol_` 前缀，实施后以实际暴露为准）：

| 关注点 | 指标 |
|---|---|
| 接收 | `otelcol_receiver_accepted_log_records/spans`、`otelcol_receiver_refused_*` |
| 发送 | `otelcol_exporter_sent_*`、`otelcol_exporter_send_failed_*` |
| 队列 | `otelcol_exporter_queue_size`、`otelcol_exporter_queue_capacity`、`otelcol_exporter_enqueue_failed_*` |
| 攒批 | `otelcol_processor_batch_batch_send_size`（Histogram） |
| 丢弃 | `otelcol_processor_dropped_log_records/spans` |
| 资源 | `process_cpu_seconds_total`、`process_resident_memory_bytes` |
| 新鲜度 | 结合后端最新数据时间判断（`verify-live-data.sh` 第 6 项：Alloy 没有持续增长的 refused/failed，队列在故障恢复后回落） |

## 五、逐步实操

> 以下所有步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行。所有命令从仓库根目录执行。

### 步骤 1：恢复基线，确认 Alloy 的位置与自监控

**操作**

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
```

浏览器打开 Alloy UI（Alloy 内置 HTTP server，默认端口 `12345`，实施后以 config.alloy 中 `http` 块的实际端口为准），再打开 Prometheus Targets 页面 <http://localhost:9090/targets>。

**预期结果**

- 自检通过，其中第 6 项确认 Alloy 没有持续增长的 refused/failed 指标；Alloy UI 组件图与 4.3 一致：OTLP receiver、memory_limiter、batch、attributes/transform、两个 otlphttp exporter，全部健康。
- Prometheus Targets 中应用（8080/8081）与 `alloy` 均为 UP：业务指标由 Prometheus 直接抓取应用，Alloy 自监控也由 Prometheus 抓取，两者是并列的抓取目标，不互相依赖。

**看不到时怎么办**

- Alloy UI 打不开或 Targets 没有 `alloy`：确认 `alloy` 容器 Up；端口以 config.alloy 的 `http` 块为准；检查 `platform-lgtm/prometheus/prometheus.yml` 是否包含 Alloy 自监控抓取（课程契约要求）。
- 自检第 6 项失败：先查 `otelcol_exporter_send_failed_log_records` 与 `otelcol_exporter_queue_size`，定位是哪个 exporter 在失败。

### 步骤 2：从应用 OTLP Endpoint 顺 Alloy 配置画出组件图

**操作**

1. 确认应用导出方向（目标环境的环境变量）：`OTEL_EXPORTER_OTLP_ENDPOINT=http://alloy:4317`、`OTEL_EXPORTER_OTLP_PROTOCOL=grpc`。
2. 阅读主线配置：

```bash
sed -n '1,240p' platform-lgtm/alloy/config.alloy
```

3. 对照下面的目标形态示意（实施后以实际文件为准），在笔记上画出日志与 Trace 两条管道的组件图：

```alloy
// 结构示意，实施后以 platform-lgtm/alloy/config.alloy 实际内容为准
otelcol.receiver.otlp "default" {
  grpc { endpoint = "0.0.0.0:4317" }   // 应用 OTLP/gRPC 入口
  http { endpoint = "0.0.0.0:4318" }   // OTLP/HTTP 入口
  output {
    logs   = [otelcol.processor.memory_limiter "default".input]
    traces = [otelcol.processor.memory_limiter "default".input]
  }
}
otelcol.processor.memory_limiter "default" { /* 内存保护 */ }
otelcol.processor.batch "default"            { /* 攒批 */ }
otelcol.processor.attributes "add_resource"  { /* 补充 Resource 属性 */ }
otelcol.processor.transform "scrub"          { /* 删除敏感字段 */ }
otelcol.exporter.otlphttp "loki" {
  endpoint = "http://loki:3100/otlp"  // Loki 原生 OTLP 日志入口
  sending_queue    { /* queue_size 按 3 分钟实测批速率配置 */ }
  retry_on_failure { /* 有限重试 */ }
}
otelcol.exporter.otlphttp "tempo" {
  endpoint = "http://tempo:3200"      // Tempo OTLP/HTTP 入口
  sending_queue    { /* 同上 */ }
  retry_on_failure { /* 同上 */ }
}
```

4. 与 Alloy UI 的组件图逐项核对：组件名称、连接关系、signal 类型是否与你的图一致。

**预期结果**

- 你能指出：日志与 Trace 在 receiver 之后的哪一段共用管道、在哪个组件处分叉到 `loki` 和 `tempo` 两个 exporter。
- 你能回答：为什么图中没有 Prometheus，也没有 `otelcol.connector.servicegraph`（契约默认关闭，见 4.2）。

**看不到时怎么办**

- 文件不存在：环境已实施（`platform-lgtm/`），请确认在仓库根目录；不要从网上复制一份"差不多"的配置当作环境事实。
- 配置很长：用 `grep -n 'otelcol\.' platform-lgtm/alloy/config.alloy` 先列出全部组件声明，再逐段阅读；你的图与 Alloy UI 不一致时，以 UI 渲染的组件图为准逐项修正。

### 步骤 3：验证日志只导向 Loki、Trace 只导向 Tempo，指标不依赖该路径

**操作**

在 Prometheus 查询各 exporter 的发送计数（最近 5 分钟），再在 Grafana Explore 验证实时数据：

```promql
sum by (exporter) (rate(otelcol_exporter_sent_log_records[1m]))
sum by (exporter) (rate(otelcol_exporter_sent_spans[1m]))
# LogQL（Loki 数据源）
{service_name="订单前台"}
# TraceQL（Tempo 数据源）
{ resource.service.name = "订单前台" }
```

**预期结果**

- 日志记录只由 `exporter="otlphttp/loki"` 发送，Span 只由 `exporter="otlphttp/tempo"` 发送；没有任何把日志发给 Tempo、把 Trace 发给 Loki 的序列。
- Loki 最近 60 秒有新日志，Tempo 最近 2 分钟有新 Trace（与第 1 课自检一致）。
- Prometheus Targets 中应用直接 UP，`demo_http_requests_total` 速率约 6 RPS：这条指标链路上没有任何 otelcol 组件参与。

**看不到时怎么办**

- 某个 exporter 的序列为空：说明该信号没有配置走这个 exporter，回到步骤 2 检查 config.alloy 的 output 路由；"应该能发"不等于"配置了发送"。
- 两个 exporter 序列都存在，但 Loki/Tempo 查不到新数据：看 Alloy 日志与 `send_failed` 指标，区分"没发"和"发了但后端没收"；Prometheus 应用 Target DOWN 则是抓取问题，与本课管道无关。

### 步骤 4：增加 Resource 属性与敏感字段删除，重载并验证

**操作**

1. 备份配置：`cp platform-lgtm/alloy/config.alloy platform-lgtm/alloy/config.alloy.bak`
2. 在 `otelcol.processor.attributes` 中增加一条动作（示意）：

```alloy
actions {
  key    = "deployment.environment.name"
  value  = "培训环境"
  action = "upsert"
}
```

3. 在 `otelcol.processor.transform` 中增加删除语句。示例删除日志中的 `user.email` 字段（**以实施后应用日志的真实字段为准**）：

```alloy
log_statements {
  context = "log"
  statements = [
    `delete_key(attributes, "user.email")`,
  ]
}
```

4. 校验并重载（按实施后的实际路径/端口执行其一）：

```bash
alloy fmt platform-lgtm/alloy/config.alloy    # 本机装有 alloy CLI 时
# 或容器内校验：docker compose -f platform-lgtm/compose.yaml exec alloy alloy fmt /etc/alloy/config.alloy
# 重载：curl -X POST http://localhost:12345/-/reload
```

5. 等待 30 秒后，在 Loki 展开一条**新产生**的日志，在 Tempo 打开一条**新产生**的 Trace。

**预期结果**

- 重载后 Alloy UI 全部组件仍健康；`otelcol_receiver_refused_*` 没有持续增长。
- 新日志与新 Trace 的 Resource 中出现 `deployment.environment.name=培训环境`；新日志中不再出现 `user.email`。**旧数据不会被回改**，验证必须用新数据。
- 若语句写错导致重载失败：Alloy 日志会指出错误组件与行号，配置保持上一次成功的版本。

**看不到时怎么办**

- 新日志没有新属性：确认重载成功（Alloy 日志出现 reload 记录），再确认 attributes processor 位于日志管道路径上——组件声明了但没接进 output 链就不会生效。
- 敏感字段仍在：检查 transform 的 `context` 与语句语法；"语句没报错"不等于"匹配到了字段"，先在 Alloy 日志确认 processor 无报错。
- 重载后 UI 报组件不健康：回退到 `.bak` 配置再重载，先恢复服务再排查。

### 步骤 5：切换 log-storm，观察 accepted/sent/failed/refused 与队列指标

**操作**

```bash
bash platform-lgtm/scripts/scenario log-storm
```

在 Prometheus 打开最近 5 分钟视图（自动刷新 5 秒），依次执行并记录：

```promql
sum by (receiver) (rate(otelcol_receiver_accepted_log_records[1m]))
sum by (receiver) (rate(otelcol_receiver_refused_log_records[1m]))
sum by (exporter) (rate(otelcol_exporter_sent_log_records[1m]))
sum by (exporter) (rate(otelcol_exporter_send_failed_log_records[1m]))
otelcol_exporter_queue_size{exporter="otlphttp/loki"}
# 以下两条为步骤 6 准备（取 2 分钟平均）：记录发送速率（条/秒）与平均批次大小（条/批）
sum(rate(otelcol_exporter_sent_log_records{exporter="otlphttp/loki"}[2m]))
sum(rate(otelcol_processor_batch_batch_send_size_sum[2m])) / sum(rate(otelcol_processor_batch_batch_send_size_count[2m]))
```

观察 3 分钟后恢复：`bash platform-lgtm/scripts/scenario baseline`

**预期结果**

- Grafana 中自动出现两条 Annotation（进入、退出 log-storm），记录了 `scenario_id` 与时间。
- accepted 与 sent 同步明显上升（log-storm 使每个请求产生多条调试日志）；refused 与 send_failed 保持 0——Loki 健康时队列正常消化。
- queue_size 在 0 附近抖动，最多短暂大于 0（批次正在发送），不会单调增长；你得到了两个关键实测值：条/秒 与 条/批，两者相除即**批速率（批/秒）**。

**看不到时怎么办**

- accepted 没变化：场景可能没生效，查看 scenario 脚本输出与 Annotation，确认 k6 与场景控制器正常。
- queue_size 持续大于 0：Loki 摄入变慢，检查 Loki 容器与 `loki_distributor_lines_received_total` 速率，这是管道健康问题的早期信号。
- 指标名与本文不同：在 Prometheus 用 `otelcol_` 前缀浏览确认实际命名，课堂以实施后的真实指标名为准。

### 步骤 6：核算队列容量，启动 loki-down 故障实验

**操作**

1. 用步骤 5 的实测值核算：**批速率（批/秒）× 180 秒 = 3 分钟故障需要缓存的批数**，与队列容量对比：

```promql
otelcol_exporter_queue_capacity{exporter="otlphttp/loki"}
```

在笔记上写下预算结论：若"需要批数 ≤ 容量"，理论可完整缓存；若大于容量，预判故障中必然出现拒收/丢弃。

2. 记录时间并切换场景：

```bash
date '+%H:%M:%S'
bash platform-lgtm/scripts/scenario loki-down
```

3. 在 Grafana 找到 Annotation，记录 `scenario_id`、开始时间和预期恢复时间（3 分钟）。

**预期结果**

- 你得到一张"预测单"：例如 6 批/秒 × 180 秒 = 1080 批，容量 2000 批 → 理论无溢出；若实测 12 批/秒 × 180 秒 = 2160 批 > 2000 → 预判溢出。课堂容量按 P1 契约以实测批速率配置，但高峰场景下仍可能溢出——这正是本实验要核对的。切换后 Loki 容器被暂停，Alloy 的 exporter 开始收不到确认。

**看不到时怎么办**

- 队列容量指标为空：确认 exporter 标签名与实际一致（`otlphttp/loki`），或直接看 config.alloy 中 `sending_queue.queue_size` 的配置值；预算算不出批速率时，确认步骤 5 两个查询在同一时间窗口、`batch_send_size` 的标签过滤没有把两个 exporter 混在一起。
- Annotation 没有出现：场景控制器应自动写 Annotation（课程契约），缺失是实施缺陷，记入课堂问题清单；以 `scenario` 脚本输出为准。

### 步骤 7：故障窗口内记录错误、积压、拒收与丢弃

**操作**

在 3 分钟故障窗口内，每 30 秒记录一次以下查询（最近 1 分钟）：

```promql
otelcol_exporter_queue_size{exporter="otlphttp/loki"}
otelcol_exporter_queue_capacity{exporter="otlphttp/loki"}
sum by (exporter) (rate(otelcol_exporter_send_failed_log_records[1m]))
sum by (exporter) (rate(otelcol_exporter_enqueue_failed_log_records[1m]))
sum by (receiver) (rate(otelcol_receiver_refused_log_records[1m]))
sum by (receiver) (rate(otelcol_receiver_accepted_log_records[1m]))
```

同时查看 Alloy 日志：`docker compose -f platform-lgtm/compose.yaml logs --tail=50 alloy`

**预期结果**

- queue_size 单调增长直至接近 capacity（积压）；send_failed 持续增长（每次发送尝试失败都计数，重试期间不断累积）。
- 若队列溢出：enqueue_failed 增长（队列满拒收），可能伴随 receiver_refused 或内存限制器丢弃（`otelcol_processor_dropped_log_records`）；若未溢出：拒收/丢弃保持 0。
- accepted 仍大于 0：Alloy 依旧接收，故障表现为"入口正常、出口失败、中间积压/拒绝"；Alloy 日志出现对 Loki 的重试/超时信息（指数退避，注意首次失败时间）。
- 把实际值与"预测单"对照：溢出与否是你的实验结论，不是对错。

**看不到时怎么办**

- queue_size 一直为 0：Loki 可能没有被真正暂停（`docker compose ps` 确认），或数据没进这条 exporter；先看 send_failed 是否增长。
- 溢出发生得比预测早：说明故障期间批速率高于步骤 5 实测值（log-storm 或其他叠加流量），记录溢出时间点——这就是"拒收/丢弃"证据，不是实验失败。Alloy 日志刷屏时用 `--since 2m` 缩小窗口。

### 步骤 8：故障期间验证 Prometheus 仍能直接抓取业务指标

**操作**

在 Loki 仍处于故障的时间窗口内执行：

```promql
sum(rate(demo_http_requests_total{service="订单前台"}[1m]))
```

打开 <http://localhost:9090/targets> 查看两个应用的 UP 状态与最后抓取时间，再手工发一笔请求：

```bash
curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM05-LOKI'
```

**预期结果**

- 请求速率仍约 6 RPS；两个应用 Target UP，最后抓取时间在抓取间隔内；手工请求返回 201：业务完全正常，只有日志管道在积压。
- 结论：日志后端故障没有传染到 Prometheus Pull 链路——这正是"管道共同故障域"要避免的局面（课程规划风险第 5 条）。

**看不到时怎么办**

- 指标也消失了：先区分是业务停了（k6、应用容器）还是 Prometheus 抓取失败，不要立即归因于"管道传染"。
- 手工请求失败：记录状态码；若是 5xx，检查是否有人切了别的场景，与 loki-down 无关。

### 步骤 9：恢复 Loki——队列回落、最新日志时间与数据缺口

**操作**

1. 3 分钟窗口结束后场景自动恢复。记录恢复时间，等待 1 分钟后观察：

```promql
otelcol_exporter_queue_size{exporter="otlphttp/loki"}
sum by (exporter) (rate(otelcol_exporter_sent_log_records[1m]))
sum by (exporter) (rate(otelcol_exporter_send_failed_log_records[1m]))
```

2. 验证新鲜度恢复：`bash platform-lgtm/scripts/verify-live-data.sh`
3. 缺口核对：用覆盖故障窗口的 `increase` 对比三组计数（注意抓取延迟与窗口边界），并用 LogQL 检查故障窗口内日志时间连续性：

```promql
sum(increase(otelcol_receiver_accepted_log_records[10m]))
sum(increase(otelcol_exporter_sent_log_records{exporter="otlphttp/loki"}[10m]))
sum(increase(loki_distributor_lines_received_total[10m]))
# LogQL（在 Loki 数据源执行）
sum(count_over_time({service_name="订单前台"}[1m]))
```

**预期结果**

- queue_size 回落到 0；恢复初期 sent 速率高于 accepted（消化积压），随后二者重新对齐；send_failed 停止增长；自检通过，最新日志距当前时间重新回到 60 秒内。
- 缺口核对结论**以实测为准**：完整回放（未溢出、无重启，可能有少量重复）；部分缺口（溢出/拒收/丢弃的部分）；严重缺口（故障期间重启了 Alloy，内存队列整体丢失）。**不得预设"三分钟故障一定完整回放"**——把实际结论连同证据写进故障时间线，重复日志（at-least-once 语义）也如实记录条数。

**看不到时怎么办**

- 队列没有回落：Loki 已恢复但摄入慢，检查 Loki 自监控与日志；积压消化需要时间，先看 queue_size 是否持续下降。
- 三组 increase 数值对不上：确认窗口覆盖"故障前 1 分钟 + 故障 3 分钟 + 恢复后"，并注意 accepted/sent 的标签过滤；差异来源见 4.5（拒收、丢弃、重启）。
- 自检仍失败：按第 1 课步骤 4 的排查顺序处理，先看 Alloy 与 Loki 容器日志。

### 步骤 10：对 Tempo 重复同样实验，比较两条管道

**操作**

```bash
bash platform-lgtm/scripts/scenario tempo-down
```

用 Span 版本指标重复步骤 6～9 的观察（`otelcol_exporter_sent_spans`、`queue_size{exporter="otlphttp/tempo"}`、`send_failed_spans` 等）。故障期间同时验证 Loki 日志仍在接收（`{service_name="订单前台"}`）与业务指标速率仍为 6 RPS（步骤 8 的查询）。恢复后检查 Tempo 新 Trace 时间与缺口，并留意 Tempo metrics-generator 服务图数据在故障窗口的表现。

**预期结果**

- 故障期间：Loki 日志继续正常接收、Prometheus 指标继续正常——三条管道相互独立。
- Trace 管道出现与日志管道同构的失败/积压曲线，但数值不同（Trace 批速率与日志不同，溢出与否可能不同），在笔记中比较两侧。
- 恢复后：Tempo 重新出现新 Trace；故障窗口的 Trace 可能缺失（或部分回放）；服务图在该窗口无数据，但 `demo_http_requests_total` 完整——这为第 7 课"服务图不能替代原生 SLI"留下证据。最后再回答一次：为什么 Prometheus 指标没有跟着 Tempo 一起消失。

**看不到时怎么办**

- 同步骤 7/9 的排查方法，把指标名换成 spans 版本。
- 服务图窗口无数据是预期现象（后端故障期间 metrics-generator 收不到 Trace），不要当成额外故障；记录窗口起止时间。

### 步骤 11：修改一个错误 Endpoint，从 Alloy UI、日志和自身指标定位问题

**操作**

1. 备份后，把 `otelcol.exporter.otlphttp "tempo"` 的 endpoint 改成错误端口（例如 `http://tempo:3201`），用步骤 4 的方式校验并重载。随后在 2 分钟内收集三处证据：Alloy UI 中 tempo exporter 的健康状态；Alloy 日志中的连接拒绝/导出失败错误行；Prometheus 中 `otelcol_exporter_send_failed_spans{exporter="otlphttp/tempo"}` 持续增长与 `queue_size` 变化。
2. 同时验证 Loki 日志与 Prometheus 指标不受影响（管道隔离）。
3. 恢复正确 endpoint 并重载，观察：send_failed 停止增长、sent 恢复、Tempo 重新出现新 Trace。

**预期结果**

- 三处证据互相印证：UI 状态、日志报错、`send_failed` 增长指向同一个 exporter——这就是从"感觉不对"到"定位到组件"的标准排查路径。
- 错误 Endpoint 与后端停机有可区分的特征：错误端口是**立即连接拒绝**（send_failed 快速增长、队列迅速满）；后端停机是**重试与积压**（对比步骤 7 曲线）。恢复后 1 分钟内 Tempo 有新 Trace；`send_failed` 的增量归零（历史计数不回退）。

**看不到时怎么办**

- 重载后指标没变化：确认重载真的生效（Alloy 日志出现 reload 记录）；重载失败时日志会报配置错误，UI 保持旧配置。
- send_failed 不增长：检查是否改错了 exporter（两个 otlphttp exporter 名字不同），或重载失败。UI 与日志不一致时先相信日志与指标，并把现象记录为实施问题。

### 步骤 12：生产 Agent/Gateway 拓扑与容量、HA、限流建议

**操作**

基于本课实测数据（批速率、容量、溢出点、恢复曲线），小组完成一份不超过一页的建议文档，至少回答：

- **拓扑**：什么规模下用 Agent 就近采集、什么规模引入 Gateway；本课单体 Alloy 对应哪一档；集中认证与 Secret 放在哪一层。
- **容量与限流**：queue_size 如何按"实测批速率 × 故障容忍时长"计算；log-storm 峰值数据如何参与容量设计；memory_limiter 上限与容器内存的关系；接收端限流、队列满拒收、上游 SDK 重试边界如何配合，避免"无限缓冲"或"无限重试风暴"。
- **HA 与扩展**：哪些组件可无状态复制 + 负载均衡；Tail Sampling 多实例时必须怎样路由同一 Trace；后端多副本如何减少管道积压。
- **自监控**：把本课用到的 accepted/sent/failed/refused/queue 指标列入第 8 课的"观测管道页"检查项。

**预期结果**

文档能明确回答本课验收问题：**Loki/Tempo 故障为什么不应该让 Prometheus 指标一起消失**——指标走应用 `/metrics` + Prometheus 主动拉取的独立链路，不经 Alloy 的 OTLP 管道；日志/Trace 管道的故障边界被队列、重试和拒收限制在自身，不形成共同故障域。建议文档随步骤 13 一起提交。

**看不到时怎么办**

- 没有实测数据可用：先回到步骤 5～10 补齐记录；基于拍脑袋的容量数字不是本课产物。
- 小组意见分歧：把分歧写成"未确定事项"并给出各自的证据，这比强行统一更有价值。

### 步骤 13：整理故障时间线与提交产物

**操作**

为 loki-down 与 tempo-down 各整理一份时间线（不预设结果，以实测为准）：

| 时间点/事件 | 实测值或证据 |
|---|---|
| 故障开始 | 场景切换时间、Annotation 的 `scenario_id` |
| 首次失败 | send_failed 首次出现的时间 |
| 最大积压 | queue_size 峰值、达到峰值的时刻 |
| 拒收/丢弃 | enqueue_failed/refused/dropped 首次出现与累计量 |
| 恢复与最新数据恢复 | 场景恢复时间；最新数据回到 60 秒内的时刻 |
| 数据缺口核对 | accepted/sent/后端 received 三组 increase 对比结论 |
| Alloy 是否重启 | 若重启，记录时间与内存队列丢失的影响 |

**预期结果**

提交三件产物：

1. 一份**经过 `alloy fmt` 检查且重载成功**的 Alloy 主线配置（含步骤 4 的属性补充与脱敏规则）。
2. 两份故障时间线（loki-down、tempo-down），缺口结论有计数证据。
3. 步骤 12 的生产建议文档，含对"Prometheus 指标为何不受影响"的明确回答。

**看不到时怎么办**

- 时间线有空白格：说明观察频率不够；用 `increase` 回查窗口补齐，查不到就如实写"未记录"，不要编造。
- 配置被本课改乱：用 `.bak` 或 Git 版本恢复，重载后再提交；提交的必须是当前生效的配置。

## 六、独立练习

不看参考答案，完成以下任务：

1. 独立画出本课 Alloy 组件图，标注每个组件处理的信号类型（logs/traces），以及发送队列和重试挂在哪个组件上。
2. 在 log-storm 场景下，用 Alloy 接收速率除以业务 RPS，估算每个请求平均产生多少条日志。
3. 短暂停止 Alloy 容器 60 秒，验证 `demo_http_requests_total` 仍继续增长、Loki/Tempo 停止接收新数据，随后恢复容器并说明影响。
4. 在 loki-down 故障窗口内重启一次 Alloy，观察 `otelcol_exporter_queue_size` 是否清零，并解释这对数据缺口意味着什么。
5. 若实测批速率为 8 批/秒，要求 5 分钟后端故障不溢出，`sending_queue.queue_size` 至少应配置多少？还需同步检查哪个重试参数？
6. 设计一个"错误优先"Tail Sampling 策略（保留全部错误 Trace，抽样 10% 其他 Trace），并说明多实例部署时同一 Trace 的 Span 必须如何路由。
7. 用一句话回答：Loki/Tempo 故障为什么不应该让 Prometheus 指标一起消失？

## 七、参考答案

1. 组件图与 4.3 一致；receiver 接收 logs 与 traces，两个 otlphttp exporter 各自内建 `sending_queue` 与 `retry_on_failure`；Prometheus 不在图中。
2. 日志接收速率（条/秒）÷ 业务请求速率（RPS，约 6）≈ 每请求日志数；log-storm 下该值明显大于基线。
3. 停止 Alloy 后，应用 `/metrics` 仍由 Prometheus 直接抓取，`demo_http_requests_total` 持续增长；日志与 Trace 因 OTLP 端点不可达而停止进入后端（SDK 可能短暂重试），恢复后继续接收，停止窗口的数据可能缺失。
4. 内存队列随进程退出而清空，queue_size 归零：积压数据永久丢失，缺口扩大——这正是 4.5 所说"默认内存队列不构成零丢失承诺"的直接证据。
5. 8 批/秒 × 300 秒 = 2400 批，queue_size 至少 2400，并留安全余量（如 1.2～1.5 倍）；同时确认 `retry_on_failure.max_elapsed_time` 覆盖 5 分钟故障窗口。
6. SDK 使用 ParentBased + AlwaysOn；Alloy 的 Tail Sampling 策略先保留 Status 为 ERROR 的 Trace，再对剩余 Trace 按 10% 概率保留；多实例时按 `trace_id` 一致性路由，保证同一 Trace 全部 Span 到达同一实例。
7. 业务指标由应用 `/metrics` 暴露、Prometheus 主动拉取，与 Alloy 的 OTLP 管道是两条独立链路；日志/Trace 后端故障被 Alloy 的队列、重试与拒收边界限制在管道内部，不会阻断 Prometheus 的抓取。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能画出 receiver → processor → exporter 的完整组件图，并说明 connector 在本课默认关闭的原因。
- [ ] 我能用 `otelcol_exporter_sent_*` 指标证明日志只发往 Loki、Trace 只发往 Tempo。
- [ ] 我成功为数据补充了 Resource 属性并删除了一个敏感字段，用**新数据**验证生效。
- [ ] 我在 log-storm 下记录了 accepted/sent/failed/refused 与队列指标的变化，并按"实测批速率 × 180 秒"核算过队列容量。
- [ ] 我完成了 loki-down 故障实验，记录了首次失败、最大积压、拒收/丢弃和恢复时间，并在故障期间证明 Prometheus 仍能抓到业务指标。
- [ ] 我完成了 tempo-down 实验，并比较了两条管道的表现差异。
- [ ] 我能从 Alloy UI、日志和自身指标三处定位一个错误 Endpoint。
- [ ] 我的故障时间线如实记录了数据缺口结论与 Alloy 重启的影响，没有预设"完整回放"。
- [ ] 我能口述：默认内存队列 + 有限重试不构成零丢失承诺。
- [ ] 我能回答 Loki/Tempo 故障为什么不应该让 Prometheus 指标一起消失。

## 九、恢复基线

本课结束前恢复基线场景：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

同时确认：

- 自检七项全部通过（尤其第 6 项：Alloy 无持续增长的 refused/failed）；`otelcol_exporter_queue_size` 对两个 exporter 均为 0（积压已清空）。
- `platform-lgtm/alloy/config.alloy` 处于正确版本（步骤 4/11 的修改要么是正式改进、要么已回退），并已重载生效；`.bak` 备份文件可保留作对比，但不要提交错误配置为产物。
- Grafana 中出现本课最后一次场景切换的 Annotation，且当前场景为 baseline。

如果你准备继续下一课，请保持环境运行。只有当天学习结束、需要释放资源时才停止环境；停止不会删除命名卷中的历史数据，不要自行执行带 `-v` 的删除命令。

## 十、延伸阅读与下一课

- 课程规划与实施契约：`docs/14-Grafana可观测全栈培训课程规划.md`（第 5 天、4.4 节、5.3 节场景契约）；本课主线配置：`platform-lgtm/alloy/config.alloy`（实施后）
- [Grafana Alloy 如何工作](https://grafana.com/docs/alloy/latest/introduction/how-alloy-works/)
- [Alloy 组件选择：已有 Prometheus 指标无需改走 otelcol](https://grafana.com/docs/alloy/latest/collect/choose-component/)
- [Alloy OTLP/HTTP Exporter 的队列与重试](https://grafana.com/docs/alloy/latest/reference/components/otelcol/otelcol.exporter.otlphttp/)
- [Loki 原生 OTLP 接口与旧 Loki Exporter 的区别](https://grafana.com/docs/loki/latest/send-data/otel/native_otlp_vs_loki_exporter/)
- [OpenTelemetry Collector Components](https://opentelemetry.io/docs/collector/components/)
- 下一课：[第 6 课：Loki、原生 OTLP 日志与 LogQL](06-Loki日志与LogQL.md)——用 LogQL 查询本课管道送到 Loki 的日志，学习索引标签与 Structured Metadata 的治理。

完成本课后，你不应只把 Alloy 当成"一个转发的黑盒"，而应能证明：数据在管道里经过了哪些组件、哪些指标能反映管道的健康状况、故障时积压与丢弃发生在哪里，以及为什么 Prometheus 指标始终保持独立。

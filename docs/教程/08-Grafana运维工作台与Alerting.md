# 第 8 课：Grafana 运维工作台与 Alerting

> 本课不是“参观一个现成 Dashboard”。你会从实时 Prometheus 数据开始，亲手搭出值班首页，制造一次故障，观察告警状态，再给出恢复证据。

## 1. 学习目标

完成本课后，你应当能够：

1. 准确说明 Grafana、Prometheus、Loki、Tempo 各自负责什么。
2. 用 Grafana Explore 验证查询，再把稳定查询做成工作台面板。
3. 用实时流量建立 RED 视图：请求速率、错误率、延迟。
4. 区分 Grafana-managed Alerting 与 Prometheus 规则。
5. 配置一个可操作的 Grafana 托管告警，理解 Pending、Alerting、Normal、No Data 和 Error。
6. 完成“指标 → Trace → 日志”的调查路径。
7. 用故障前、故障中、恢复后三段证据完成一次演练记录。

## 2. 建议时间

| 环节 | 时间 |
|---|---:|
| 理论与架构边界 | 45 分钟 |
| Explore 与工作台搭建 | 90 分钟 |
| Grafana Alerting 实操 | 75 分钟 |
| 实时故障演练 | 60 分钟 |
| 练习、答案核对与复盘 | 30 分钟 |
| 合计 | 5 小时 |

## 3. 前置知识

- 已完成 Prometheus 基础和 PromQL 基础课程。
- 知道 Counter 只能通过 `rate()` 或 `increase()` 解释一段时间内的变化。
- 知道 Histogram 的分位数需要对 `_bucket` 使用 `histogram_quantile()`。
- 会在终端执行脚本，会使用浏览器打开 Grafana。

如果下面三条查询还完全看不懂，先复习 PromQL，再继续本课：

```promql
sum(rate(demo_http_requests_total[1m]))
```

```promql
sum(rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum(rate(demo_http_requests_total[5m])), 0.001)
```

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (
    rate(demo_http_request_duration_seconds_bucket[5m])
  )
)
```

## 4. 环境状态

本课属于 LGTM 核心课程，依赖 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana + 本地告警接收器）。该环境已建成，所有实操步骤均可直接执行；PromQL 理论、面板设计和告警规则阅读也可以先做。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。

环境已提供：

- Grafana：`http://localhost:3001`，课堂账号为 `admin/admin`（只适用于本地课堂，不得复制到共享或生产环境）。
- Prometheus：`http://localhost:9090`。
- 持续 k6 流量：默认约每秒 6 个结算请求，健康基线 0% 失败。
- 订单前台、库存服务和 Prometheus 指标。
- 预置“运维工作台：值班首页”骨架与课堂规则文件 `platform-lgtm/prometheus/rules/training.yml`。
- 本地 Webhook 接收器（`9080`）与 Mailpit（`8025`），用于通知闭环。

不要凭空执行一个不存在的脚本或 URL。

## 5. 理论：Grafana 到底做什么

### 5.1 数据不存进 Grafana

本课程中的数据职责是：

| 信号 | 采集与存储 | Grafana 的动作 | 查询语言 |
|---|---|---|---|
| 指标 | Prometheus 抓取并写入 TSDB | 通过 Prometheus 数据源查询、展示、告警 | PromQL |
| 日志 | OTel → Alloy → Loki | 通过 Loki 数据源查询、展示、关联、告警 | LogQL |
| Trace | OTel → Alloy → Tempo | 通过 Tempo 数据源搜索、展示、关联 | TraceQL |

因此，“把 Prometheus 数据直接送到 Grafana”是不准确的。Grafana 是查询、关联、展示和告警层，不是本课三类遥测数据的持久化后端。

### 5.2 工作台不是一张塞满图的 Dashboard

值班人员首先要回答四个问题：

1. 用户是否正在受到影响？
2. 哪个服务、接口或依赖异常？
3. 异常何时开始，是否与变更重合？
4. 下一步应该打开 Trace、日志还是 Runbook？

推荐把工作台拆成三层：

- 第一层“值班首页”：整体流量、错误、延迟、正在触发的告警。
- 第二层“服务排障页”：按 `service` 和 `route` 下钻，观察实例与依赖。
- 第三层“证据页”：Explore、Tempo Trace、Loki 日志和 Runbook。

首页只放需要在 30 秒内做出判断的信息。高基数明细和原始日志不应铺满首页。

### 5.3 Grafana 托管规则与 Prometheus 规则

| 维度 | Grafana-managed | Prometheus 文件规则 |
|---|---|---|
| 规则保存位置 | Grafana 数据库/配置 | Prometheus 规则文件 |
| 规则评估者 | Grafana | Prometheus |
| 可查询数据 | 支持告警的后端数据源，可组合表达式 | Prometheus 自己的时间序列 |
| No Data/Error 策略 | 可逐规则配置 | 依赖 PromQL 与 Prometheus 行为 |
| 通知 | Grafana 内置 Alertmanager、联系点、通知策略 | 通常发送给独立 Alertmanager |
| 本课环境 | 可在 UI 新建并观察状态 | 已经有三条课堂规则 |

不要在两边长期维护同一个生产告警。重复评估会产生两份事件、两套静默和难以解释的通知。

课堂 `platform-lgtm/prometheus/rules/training.yml` 中的规则由 Prometheus 评估。Grafana 即使展示这些规则，也不会因此成为它们的评估者。核心栈 Compose 没有独立 Alertmanager，所以这些 Prometheus 规则不会自动完成生产式通知路由；本课的通知闭环使用 Grafana-managed Alerting 与本地接收器完成。

## 6. 逐步实操 A：启动并确认实时数据

### 步骤 A1：启动环境并运行实时性自检

操作：

```bash
bash platform-lgtm/scripts/start.sh
```

首次启动可能需要下载镜像。等待一到三分钟，然后执行：

```bash
bash platform-lgtm/scripts/verify-live-data.sh
```

预期结果：

- 七项实时性自检全部通过：Prometheus 有 60 秒内的新指标、Loki 有 60 秒内的新日志、Tempo 两分钟内能搜到订单前台 Trace、跨信号跳转可用。
- “全部检查通过，实时实训环境可用”。

排错：

- 出现“Docker 当前未运行”：启动 Docker Desktop 后重试。
- Grafana 不可访问：执行 `docker compose -f platform-lgtm/compose.yaml logs --tail=100 grafana`。
- Prometheus 尚未查到指标：检查 `docker compose -f platform-lgtm/compose.yaml ps traffic-generator frontend inventory prometheus`，再等待一分钟。
- 首次启动不要用反复删除数据卷来“修复”，先读日志定位问题。

### 步骤 A2：从 Prometheus 证明流量是实时的

操作：打开 `http://localhost:9090/graph`，执行：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))
```

点击 Execute，连续观察 15 秒。

预期结果：查询值大于 0，并在实时请求到来时小幅波动。默认值通常接近 6 req/s，但不要求恰好为 6。

排错：

- 结果为空：在 Prometheus 的 Status → Target health 查看应用 Target 是否为 UP。
- 结果为 0：查看 `docker compose logs --tail=50 traffic-generator`。
- 标签不匹配：先执行 `demo_http_requests_total`，以实际标签为准，不要猜标签名。

### 步骤 A3：登录 Grafana 并检查数据源

操作：

1. 打开 `http://localhost:3001`。
2. 使用 `admin/admin` 登录；如首次登录提示改密码，课堂可跳过或按讲师要求修改。
3. 进入 Connections → Data sources → Prometheus。
4. 点击 Save & test。

预期结果：出现数据源查询成功的绿色提示。数据源 UID 应为 `prometheus`。

排错：

- 浏览器能打开 Prometheus，但 Grafana 测试失败：数据源 URL 应是容器网络地址 `http://prometheus:9090`，不是 Grafana 容器内的 `localhost:9090`。
- 页面菜单名称因版本略有变化：使用左侧搜索框查找 Data sources。

## 7. 逐步实操 B：用 Explore 先验证查询

### 步骤 B1：验证 RED 三条查询

操作：进入 Explore，选择 Prometheus，时间范围设为 Last 15 minutes，依次执行：

请求速率：

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
```

5xx 错误率：

```promql
sum by (service) (
  rate(demo_http_requests_total{status_code=~"5.."}[5m])
)
/
clamp_min(
  sum by (service) (rate(demo_http_requests_total[5m])),
  0.001
)
```

P95 延迟：

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (
    rate(demo_http_request_duration_seconds_bucket[5m])
  )
)
```

预期结果：

- 订单前台和库存服务都有持续曲线。
- 基线错误率应为 0：健康基线不注入人工错误，持续非零说明环境不在 `baseline` 场景。
- P95 以秒为单位，基线明显低于故障注入时。

排错：

- 错误率超过 1：分子分母的聚合维度不一致，检查两个 `sum by`。
- P95 出现多条 `le` 曲线：`le` 必须保留在桶聚合中，不能保留在最终展示标签里。
- 短暂 `NaN`：扩大时间范围或等待窗口中出现足够样本。

### 步骤 B2：先问问题，再选择可视化

对每条查询写下一句“这个面板帮助谁做什么决定”。参考：

- 请求速率：值班人员判断是否有流量中断或突增。
- 错误率：判断用户请求是否正在失败。
- P95：判断大部分慢请求是否已影响用户体验。

如果一句话说不清，就不要急着把查询加入首页。

## 8. 逐步实操 C：建立值班首页

### 步骤 C1：创建文件夹和 Dashboard

操作：

1. 进入 Dashboards，创建文件夹 `课堂-运维工作台`。
2. 在该文件夹中新建 Dashboard，名称为 `课堂-值班首页-你的姓名`。
3. 时间范围设为 Last 15 minutes。
4. 自动刷新设为 5s。
5. 保存 Dashboard。

预期结果：空 Dashboard 每 5 秒刷新，且位于指定文件夹。

排错：如果无法创建文件夹，确认当前使用的是 Admin；权限课程中会改用最小权限账号。

### 步骤 C2：添加“结算请求速率”Stat

操作：新增 Visualization，选择 Prometheus，输入：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m]))
```

设置：

- 标题：`结算请求速率`
- Visualization：Stat
- Unit：requests/sec 或 req/s
- Reduce：Last not null
- 绿色阈值：大于等于 0.1
- 红色阈值：低于 0.1

预期结果：面板值持续大于 0，Sparkline 随实时流量变化。

排错：Stat 显示多值时，确认查询已用 `sum()` 聚合掉多余标签。

### 步骤 C3：添加“全局 5xx 错误率”Stat

使用：

```promql
sum(rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum(rate(demo_http_requests_total[5m])), 0.001)
```

设置：

- Unit：Percent (0.0-1.0)。
- 黄色阈值：0.05。
- 红色阈值：0.10。
- 标题：`全局 5xx 错误率`。

预期结果：基线通常在几个百分点，执行故障注入后超过 10%。

排错：如果设置了 Percent (0-100)，Grafana 会把 0.1 显示成 0.1%，这是单位选错，应选择 0.0-1.0 版本。

### 步骤 C4：添加“各服务 P95 延迟”Time series

使用：

```promql
histogram_quantile(
  0.95,
  sum by (service, le) (
    rate(demo_http_request_duration_seconds_bucket[5m])
  )
)
```

设置：

- Unit：seconds。
- Legend：`{{service}} P95`。
- 阈值线：0.8 秒。
- 标题：`各服务 P95 延迟`。

预期结果：每个服务一条曲线，图例能明确区分服务。

### 步骤 C5：添加服务变量

操作：

1. 打开 Dashboard settings → Variables → New variable。
2. 名称填 `service`，类型选择 Query。
3. 数据源选择 Prometheus。
4. 使用标签值查询 `label_values(demo_http_requests_total, service)`；若新版 UI 分开选择 Query type，则选择 Label values、标签 `service`。
5. 启用 Multi-value 和 Include All。
6. 把服务级面板中的选择条件改为 `service=~"$service"`。

预期结果：切换变量后，相关面板只显示选中的服务；选择 All 时显示全部。

排错：多选变量必须使用 `=~`，使用 `=` 会得到空结果或只匹配字面字符串。

### 步骤 C6：加入 Runbook 和下钻入口

操作：

1. 在 Dashboard 顶部加入 Text 面板。
2. 写明负责人、SLO 口径、故障恢复命令和调查顺序。
3. 给错误率面板添加 Data link，先链接到 Grafana Explore 的 Prometheus 查询。
4. 目标 Tempo 环境实施后，再把 Exemplar 配置为跳到 Tempo。

预期结果：接手值班的人不需要询问作者，就能知道异常时先做什么。

## 9. 逐步实操 D：认识当前 Prometheus 规则

### 步骤 D1：查看规则源文件

操作：在仓库根目录执行：

```bash
sed -n '1,240p' platform-lgtm/prometheus/rules/training.yml
```

找到：

- `service:http_requests:rate1m` 等录制规则。
- `服务错误率过高`。
- `服务P95延迟过高`。
- `实时流量中断`。

预期结果：能够指出 `expr`、`for`、labels 与 annotations 的作用。

排错：不要在本课直接编辑该文件；本步骤是阅读现状。规则变更应配套 `promtool check rules` 和变更流程。

### 步骤 D2：查看 Prometheus 实际加载状态

操作：打开 `http://localhost:9090/rules`。

预期结果：能看到课堂录制规则和告警规则；正常时 Alert 状态为 Inactive，故障持续后会经过 Pending 到 Firing。

排错：如果规则页为空，检查 Prometheus 日志以及 Compose 中的规则目录挂载，不要只看本地文件存在。

## 10. 逐步实操 E：创建临时 Grafana-managed 告警

### 步骤 E1：创建规则

操作：

1. 进入 Alerts & IRM → Alerting → Alert rules。
2. 点击 New alert rule。
3. 名称填 `课堂-Grafana托管-高错误率-你的姓名`。
4. Rule type 保持 Grafana-managed。
5. Query A 选择 Prometheus，查询：

```promql
service:http_errors:ratio5m{service="订单前台"}
```

6. 添加 Reduce 表达式 B：对 A 取 Last。
7. 添加 Threshold 表达式 C：B is above `0.10`。
8. 把 C 设置为 Alert condition。
9. Evaluation group 新建 `课堂-10s`，间隔 10s；Pending period 设为 30s。
10. 添加标签：`team=sre`、`severity=critical`、`lesson=08`。
11. 添加 Summary、Description 和 Runbook URL；Runbook URL 课堂可先指向本课文档在代码仓库中的页面。
12. No Data 先设为 Alerting，Error 设为 Error。
13. 保存。

预期结果：规则出现在 Grafana-managed 分组中，基线下通常为 Normal。

排错：

- 查询预览为空：先在 Explore 验证录制规则是否存在。
- 提示数据源不支持告警：确认选择的是服务器端可查询的 Prometheus 数据源。
- 规则一直 Pending：等待完整 pending period；每次低于阈值都会重置计时。
- UI 字段名称略有变化时，以 Query → Reduce → Threshold → Condition 的数据流为准。

### 步骤 E2：理解 No Data 不是“正常”

本规则把 No Data 设为 Alerting，是因为订单前台完全无数据可能代表流量生成器或采集链路中断。不同业务要做不同选择：

- “当前队列长度”没有序列可能是监控失联，应告警。
- “过去五分钟错误事件”无数据可能代表没有错误，可以设计成 Normal。
- 数据源查询超时是 Error，不应被静默解释成业务健康。

不要机械地把所有 No Data 和 Error 都设置成 Normal。

## 11. 逐步实操 F：实时故障与恢复

### 步骤 F1：记录故障前基线

操作：截图或记录当前时间、请求速率、错误率、P95 和两类规则状态。

预期结果：形成一条可复核的基线，而不是只写“故障前正常”。

### 步骤 F2：注入错误

操作：

```bash
bash platform-lgtm/scripts/scenario error-inventory
```

预期结果：库存服务 25% 请求失败。约几十秒内：

- 5xx 错误率明显上升。
- Prometheus 规则与临时 Grafana 规则依次进入 Pending/Firing 或 Alerting。
- Grafana 中出现本次场景切换的 Annotation。

排错：

- 指标不变：调用 `curl -s http://localhost:8081/admin/chaos` 验证服务内状态。
- 告警不触发：检查查询值是否超过阈值、评估间隔、Pending period 和时间窗口。
- 页面不刷新：确认 Dashboard 自动刷新为 5s，浏览器标签页没有休眠。

### 步骤 F3：区分检测延迟

记录四个时间：

1. 执行 `scenario error-inventory` 的时间。
2. 面板首次越过阈值的时间。
3. 规则进入 Pending 的时间。
4. 规则进入 Alerting/Firing 的时间。

检测延迟由采集间隔、查询窗口、评估间隔和 Pending period 共同决定。它不是 Grafana 页面“反应慢”这么简单。

### 步骤 F4：恢复服务

操作：

```bash
bash platform-lgtm/scripts/scenario baseline
```

预期结果：恢复到 0% 错误率、20-80ms 延迟。等待查询窗口逐步淘汰故障样本后：

- P95 和错误率回落。
- 告警恢复到 Normal/Inactive。
- 恢复速度不会与执行脚本同时发生，因为五分钟窗口仍包含故障样本。

排错：如果十分钟后仍未恢复，检查 `/admin/chaos` 当前状态、PromQL 当前值和是否还有手工流量制造大量错误。

## 12. Loki、Tempo 与通知闭环

在环境建成并通过 `verify-live-data.sh` 后执行本节。

### 步骤 G1：验证三个数据源

操作：在 Connections → Data sources 分别对 Prometheus、Loki、Tempo 执行 Save & test。

预期结果：三者都成功。成功只证明连接可用，还要继续验证最近一分钟确实有新数据。

### 步骤 G2：从指标下钻到 Trace

操作：

1. 在错误率或延迟 Histogram 面板打开 Exemplar。
2. 制造一次慢请求或错误。
3. 点击时间序列上的 Exemplar 标记。
4. 跳转到 Tempo，并检查订单前台 → 库存服务父子 Span。

预期结果：跳转携带同一个 `trace_id`，慢 Span 或错误 Span 能解释指标异常。

排错：

- 没有 Exemplar：检查 Prometheus 是否启用 exemplar storage、应用是否给 Histogram 示例附加 `trace_id`。
- 跳错数据源：检查 Prometheus 数据源中目标 Tempo UID，不要只写显示名称。
- 找不到 Trace：确认 Trace 未被采样丢弃，核心验证应使用 100% 采样 Profile。

### 步骤 G3：从 Trace 下钻到 Loki 日志

操作：在 Tempo Trace 详情中点击 Logs for this span。

预期结果：Loki 查询同时按 `service_name`、时间范围和 Trace ID 限定，能看到相同调用的结构化日志。

排错：

- 日志为空：检查 `service.name` 到 Loki `service_name` 的映射和 Trace ID 过滤。
- 查询非常慢：确认 `trace_id` 是 Structured Metadata/字段，不要为“加速”把它变成索引标签。

### 步骤 G4：验证通知与恢复通知

操作：

1. 在 Contact points 新建 `课堂-webhook-你的姓名`。
2. 使用环境状态页提供的本地 Webhook URL，不要猜测地址。
3. 先点击 Test 验证接收器。
4. 在 Notification policies 新建子策略，匹配 `lesson=08`，路由到该联系点。
5. 再次执行故障注入并恢复。

预期结果：接收器先收到 firing 通知，再收到 resolved 通知；通知包含 `service`、`severity`、Summary 和 Runbook。

排错：测试通知成功但实际无通知时，检查规则是否选择“通过通知策略路由”、标签是否匹配以及分组等待时间。

## 13. 练习题

### 练习 1：修正一个错误率查询

下面的查询为什么可能产生错误结果？请修正：

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
sum(rate(demo_http_requests_total[5m]))
```

### 练习 2：设计 No Data 策略

为以下两类告警分别选择 No Data 行为，并说明理由：

1. 订单前台实时流量中断。
2. 最近五分钟支付拒绝事件数量。

### 练习 3：找出重复告警风险

如果 `服务错误率过高` 同时存在于 `training.yml` 和 Grafana-managed 规则中，会产生哪些治理问题？至少写三条。

### 练习 4：完成证据链

制造一次故障并提交：

- 故障前 RED 数值。
- 故障中告警状态和一个异常时间点。
- 故障后的恢复数值。
- 你判断根因所依赖的查询或 Trace/日志证据。

## 14. 参考答案

### 答案 1

分子按 `service` 聚合，分母却聚合成全局单值，语义不一致。修正为：

```promql
sum by (service) (
  rate(demo_http_requests_total{status_code=~"5.."}[5m])
)
/
clamp_min(
  sum by (service) (rate(demo_http_requests_total[5m])),
  0.001
)
```

### 答案 2

1. 实时流量中断：No Data 应视为 Alerting，或另建 `absent()`/低速率规则，因为“看不见流量”本身就是要调查的症状。
2. 支付拒绝事件：如果事件指标只在事件发生时创建，无数据可以按业务语义视为 Normal；更稳妥的做法是让指标常驻并返回 0，减少歧义。

### 答案 3

- 同一故障出现两条通知。
- 两边标签、阈值或 pending 时间逐渐漂移。
- 静默一个规则不能静默另一个规则。
- 值班人员难以判断哪个是权威状态。
- 规则审计、版本回滚和负责人不统一。

### 答案 4

答案不是固定截图。合格提交必须包含准确时间、实际查询、数值变化、根因判断和恢复验证；只有“告警响了、后来好了”不合格。

## 15. 过关标准

你需要同时满足：

- [ ] 能口述 Grafana 不存储 Prometheus/Loki/Tempo 数据。
- [ ] Dashboard 使用最近 15 分钟和 5 秒刷新，至少包含速率、错误率、P95。
- [ ] PromQL 聚合维度正确，单位设置正确。
- [ ] 能说明当前三条文件规则由 Prometheus 而不是 Grafana 评估。
- [ ] 创建并触发一条临时 Grafana-managed 规则。
- [ ] 能解释 Pending 和查询窗口共同造成的检测延迟。
- [ ] 有故障前、故障中、恢复后三段证据。
- [ ] 目标叠加层启用后，能够完成指标 → Trace → 日志跳转。

任意一项做不到，都应回到对应步骤重做，而不是只看参考答案。

## 16. 恢复环境

先确保故障恢复：

```bash
bash platform-lgtm/scripts/scenario baseline
curl -s http://localhost:8081/admin/chaos
```

确认输出为 0% 错误率、20-80ms 延迟。

然后：

1. 删除你创建的临时 Grafana-managed 告警，避免和后续课程冲突。
2. 保留个人 Dashboard 作为作业；如果是共用环境，请在名称中保留姓名。
3. 不要删除 Prometheus 规则文件或共享 Dashboard。
4. 如果本日课程结束，可执行 `bash platform-lgtm/scripts/stop.sh`；继续下一课则保持环境运行。

## 17. 延伸阅读与下一步

- [Grafana Alerting 规则基础](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rules/)
- [Grafana-managed 与数据源托管规则](https://grafana.com/docs/grafana/latest/alerting/alerting-rules/create-data-source-managed-rule/)
- [No Data 与 Error 状态](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rule-evaluation/nodata-and-error-states/)
- [通知策略](https://grafana.com/docs/grafana/latest/alerting/configure-notifications/)
- [Dashboard 设计最佳实践](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/best-practices/)

- 下一课：[第 9 课：Grafana Panel 插件开发](09-Grafana-Panel插件开发.md)——把实时 Prometheus DataFrame 交给一个自定义 Panel。注意：Panel 的任务是显示 Grafana 已查询到的数据，不应该自己藏密钥或绕过数据源直接轮询后端。

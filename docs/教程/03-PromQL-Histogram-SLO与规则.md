# 第 3 课：PromQL、Histogram、SLO 与规则

> 本课解决的问题：拿到一个单调递增的 Counter 和一组分桶样本之后，如何写出能回答"每秒多少、错多少、慢多少"的 PromQL；如何把"99.9% 可用性"从一句口号变成可测量的 SLI、错误预算与告警规则；以及为什么"规则进入 firing"不等于"有人收到通知"。
>
> 环境状态：本课属于 LGTM 核心课程，使用 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus + Alloy + Loki + Tempo + Grafana）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节；理论部分现在就可以学。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。
>
> 本课数据契约：指标 `demo_http_requests_total`（标签 service/route/method/status_code）与 `demo_http_request_duration_seconds_bucket`（Histogram，Exemplar 携带 trace_id）；服务名 `订单前台`/`库存服务`；健康基线 0% 人工失败，错误统一用 `error-inventory` 场景制造。

## 一、学习目标

完成本课后，你应该能够：

1. 说清 Instant Vector、Range Vector、Selector、Offset、聚合、向量匹配和 Subquery 的用途。
2. 解释 rate/irate/increase 的差异，以及 Counter 重启为什么不会产生负速率。
3. 从裸 Counter 逐步写出按服务聚合的每秒请求速率，并在 baseline 与 burst 下验证数量级。
4. 写出 5xx 比例，用 clamp_min 处理分母为零，并在 no-traffic 下区分"健康零错误"与"无请求"。
5. 用 histogram_quantile 计算各服务 P50/P95/P99，说明分位数为什么必须先按 le 聚合、平均值与 P95 为什么回答不同问题。
6. 为 99.9% 可用性定义 SLI、好事件、总事件、错误预算与燃烧率。
7. 建立三条有注释的录制规则与两条可行动的 Prometheus 原生告警规则，并完成语法检查与加载。
8. 观察 inactive → pending → firing，能区分 Prometheus 原生与 Grafana-managed 两套状态机，并知道原生通知需要 Alertmanager、通知链路在第 8 课接入。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 90 分钟 |
| 步骤 1～6：PromQL、Histogram 与 SLO 定义 | 150 分钟 |
| 步骤 7～10：录制规则、告警规则与场景验证 | 120 分钟 |
| 独立练习与复盘 | 60 分钟 |
| 合计 | 约 7 小时 |

## 三、前置知识

- 已完成[第 1 课](01-环境与第一笔请求.md)：能启动环境、运行 `platform-lgtm/scripts/scenario` 与 `platform-lgtm/scripts/verify-live-data.sh`。
- 已完成[第 2 课](02-Prometheus采集与指标设计.md)：知道 Prometheus 从应用 `/metrics` 拉取指标，见过 Counter、Gauge、Histogram 与 le 标签，知道 `up == 0` 与业务 5xx 的区别。
- 知道"没有数据"与"值为零"是两种不同状态；会使用 Prometheus 查询页（http://localhost:9090）执行 PromQL。

## 四、必要理论

### 4.1 PromQL 核心概念速查

| 概念 | 示例 | 说明 |
|---|---|---|
| Instant Vector 瞬时向量 | `demo_http_requests_total` | 每条匹配序列在查询时刻各取一个值 |
| Range Vector 区间向量 | `demo_http_requests_total[5m]` | 每条序列最近 5 分钟的全部样本；只能作函数参数或子查询输入 |
| Selector 选择器 | `{service="订单前台", route=~"/api/.*"}` | `=`、`!=`、`=~`（正则匹配）、`!~` |
| Offset 时间偏移 | `rate(demo_http_requests_total[5m] offset 1h)` | 计算一小时前同一窗口的速率，做同比 |
| 聚合 | `sum by (service) (...)`、`sum without(route) (...)` | by 保留指定标签，without 丢弃指定标签 |
| 向量匹配 | `A / on(service) B`、`group_left` | 两表达式按标签对齐运算；标签不一致时用 on()/ignoring() 指定 |
| Subquery 子查询 | `max_over_time(rate(x[5m])[1h:1m])` | 先按 1m 步长算 rate，再取 1h 窗口的最大值 |

要点：区间向量不能直接显示，必须交给 rate、increase、max_over_time 这类函数；本课 5xx 比例的分子分母就是一对按 service 对齐的向量相除，两边都 `sum by (service)` 后按共同标签自然匹配，`group_left` 常用于并上元数据标签（如 `up * on(instance) group_left(version) app_version`）；Subquery 适合"最近一小时最高速率"这类两层窗口问题。

### 4.2 rate、irate、increase 与 Counter 重启

| 函数 | 含义 | 适用场景 |
|---|---|---|
| `rate(v[5m])` | 窗口内每秒平均增长率，自动处理 Counter 重启 | 告警、SLO、稳定速率 |
| `irate(v[5m])` | 只用窗口内最后两个样本计算瞬时速率 | 观察突变、画细节图 |
| `increase(v[5m])` | 窗口内总增长量（含外推，可为小数） | 统计一段时间内的数量 |

样本值比前一次小时，Prometheus 按"计数器重置"处理、从 0 重新累加，因此不会出现负速率；只有 Counter 享受该处理，对 Gauge 使用 rate 是常见误用。其他误用：窗口太短（少于两个抓取间隔）结果为空；用 irate 做告警抖动大、容易闪断；把 increase 的小数当成"半次请求"（那是窗口边界外推的产物）；窗口越长越平滑但会把突发平均掉，窗口要匹配你关心的故障时长。

### 4.3 Histogram 分位数

`demo_http_request_duration_seconds_bucket{le="0.01"}` 记录"耗时不超过 le 的请求数"，另有 `_sum`（总耗时）与 `_count`（总次数）。三条铁律：

1. **分位数必须先按 le 聚合**：`histogram_quantile(0.95, sum by (service, le) (rate(..._bucket[5m])))`。`sum by` 漏掉 le 会把所有桶加成一个数、无法计算分位；不聚合直接传给 histogram_quantile，会得到每个标签组合各自算出的分位数，数值失真。
2. **分位值是桶间线性插值的估计值**，精度受桶划分影响；`le="+Inf"` 桶必须存在。
3. **平均值与 P95 回答不同问题**：平均值 = `rate(_sum[5m]) / rate(_count[5m])` 回答"平均体验"，P95 回答"最差 5% 的体验"——慢库存场景下均值被快请求稀释，P95 更能反映真实影响。

本环境 Histogram 样本携带 Exemplar（trace_id），Grafana 据此从延迟面板跳到 Tempo（第 7 课）。

### 4.4 录制规则

录制规则把常用表达式预计算成新时间序列，供仪表板和其他规则复用：

- **命名约定** `<级别>:<指标>:<操作>`，本课使用 `demo:http_requests:rate1m_by_service`、`demo:http_requests:error_ratio5m_by_service`、`demo:http_request_duration:p95_5m_by_service`。
- **维度保留**：表达式没有聚合掉的标签会原样保留并产生对应数量的序列；用 `sum by` 明确维度以控制基数。
- **计算成本**：每个评估周期都会重算全部规则；大窗口、高基数聚合是查询负载的主要来源，要克制。
- **测试**：`promtool check rules <file>` 检查语法；`promtool test rules <test.yaml>` 用模拟样本验证输出。录制规则没有告警状态，只有评估成功或错误。

### 4.5 SLI、SLO、错误预算与燃烧率

- **SLI**：可测量的服务水平指标，例如"结算请求中非 5xx 的比例"，定义时必须说清好事件与总事件的口径。
- **SLO 与错误预算**：SLO 是 SLI 在一段时间内的达标目标（"30 天窗口 ≥ 99.9%"）；错误预算 = 1 - SLO = 0.1% 的请求，约合每月 43.2 分钟不可用。
- **燃烧率**：实际消耗预算的速度 = 当前错误率 ÷ 预算份额。25% 错误率即 250 倍燃烧率，约 2.9 小时耗尽整月预算。
- **症状告警优先于根因猜测**：告"错误比例过高"（用户正在受伤），而不是"库存服务可能宕机"（猜测，易误报漏报）；症状告警加 Runbook 引导根因定位。生产用多窗口快慢燃烧率（如 1 小时 14.4 倍、6 小时 1 倍）；本课为课堂可观察性缩短窗口：2m 窗口、5% 阈值、持续 2 分钟。

### 4.6 两套告警状态机不能混用

| | Prometheus 原生规则 | Grafana-managed Alerting |
|---|---|---|
| 触发状态 | inactive → pending → firing | Normal → Pending → Alerting → Recovering |
| 健康状态 | 无独立健康态 | 另有 No Data / Error 健康状态 |
| 通知 | 必须搭配 Alertmanager，否则只评估不通知 | 内建 Contact Point 与 Notification Policy |
| 本课关系 | 本课只学规则评估与状态观察 | 第 8 课用 Grafana-managed Alerting 完成通知链路 |

Prometheus 的 pending 表示条件已满足但未持续满 `for` 时长，firing 表示已持续满；本课规则进入 firing 后**不会发送任何通知**（未部署 Alertmanager），这是预期行为，不是故障。

## 五、逐步实操

> 以下步骤依赖 `platform-lgtm/` 环境（已建成）。环境已建成，以下步骤可直接执行。所有场景切换都会在 Grafana 写入 Annotation（含 scenario_id、开始时间、操作者与预期恢复时间），本课用它对齐时间线。

### 步骤 1：开场：确认基线并运行实时性自检

**操作**

```bash
cd /Users/shawn/workspace/可观测培训
bash platform-lgtm/scripts/start.sh            # 环境尚未启动时执行
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

在 Prometheus 记下本课基准查询：

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
```

**预期结果**

- 自检脚本输出"全部检查通过"，其中第 1 项就是"最近 60 秒请求速率大于零"。
- chaos 返回 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`——健康基线 0% 失败。
- 基准查询得到两条序列：`订单前台` 与 `库存服务` 各约 6 RPS（每笔结算调用一次库存）。

**看不到时怎么办**

- `platform-lgtm/` 目录不存在：环境已实施（`platform-lgtm/`），请确认自己在仓库根目录执行。
- chaos 参数不是基线：有人正在做场景实验，重新执行 `scenario baseline`；自检某项失败则查看对应组件日志，不接受"历史上有数据"作为通过。

### 步骤 2：从裸 Counter 逐步写出按服务聚合的每秒请求速率

**操作**

在 Prometheus 查询页依次执行并观察每一步的输出：

```promql
# 1) 裸 Counter：多条序列、值单调递增且很大
demo_http_requests_total
# 2) 加选择器缩小范围
demo_http_requests_total{service="订单前台"}
# 3) 转成每秒速率
rate(demo_http_requests_total[1m])
# 4) 按服务聚合（本课核心 PromQL 之一）
sum by (service) (rate(demo_http_requests_total[1m]))
```

可选：用本组 SKU 发一笔手工请求（`curl -sS -i -X POST 'http://localhost:8080/api/checkout?sku=TEAM03-SLO'`），再回头看第一条查询。

**预期结果**

- 裸 Counter 只回答"累计多少"；手工请求后对应序列加 1，但 k6 同时在发请求，无法单独归因（第 1 课已证明）。
- `rate(...[1m])` 变成每秒值，约 6 RPS 分散在多条序列上；最后一条只剩两条序列，各约 6 RPS——`sum by (service)` 保留 service 维度、丢弃 route/method/status_code 维度。

**看不到时怎么办**

- Empty query result：刚启动的环境等 60 秒，让 `[1m]` 窗口积累样本。
- 序列数远多于预期：逐个列出标签组合，这正是第 2 课"标签预算"的意义。
- 只有一条服务序列：到 Targets 页面确认库存服务抓取正常（`up == 1`）。

### 步骤 3：在 baseline 与 burst 下验证数量级

**操作**

先在 Grafana（http://localhost:3001）任意面板确认能看到场景 Annotation，然后切换并观察约 5 分钟，记录峰值后恢复：

```bash
bash platform-lgtm/scripts/scenario burst
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- 速率从约 6 RPS 上升到约 30 RPS，两个服务同步变化；约 5 分钟后自动回落，曲线是斜坡而非瞬变（窗口内新旧样本混合）。
- Grafana 时间轴出现 burst 场景 Annotation（含 scenario_id、开始时间与预期恢复时间）。

**看不到时怎么办**

- 速率无变化：查看场景脚本输出与 traffic-generator 容器状态；峰值明显小于 30 则检查查询窗口——长窗口会稀释突发。
- Annotation 未出现：检查 Grafana Annotation 配置与场景脚本日志，这本身就是一次有价值的观察。

### 步骤 4：写出 5xx 比例，处理分母为零

**操作**

```promql
# 分子：各服务 5xx 速率（基线应为 0）
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))

# 朴素比例：有流量时与标准形式一致；分母为零时得到 NaN
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
sum by (service) (rate(demo_http_requests_total[5m]))

# 标准形式（本课核心 PromQL 之二）：clamp_min 钳住分母下限
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
/
clamp_min(sum by (service) (rate(demo_http_requests_total[5m])), 0.001)
```

**预期结果**

- `status_code=~"5.."` 用正则匹配 500—599；基线分子为 0，朴素比例等于 0（0 ÷ 6）。
- 分母为零发生在 no-traffic：分子 0、分母 0，朴素比例得到 NaN（图形上是断点），无法与阈值比较；标准形式把分母钳到每秒 ≥ 0.001 个请求，于是 0 ÷ 0.001 = 0——本课 SLO 口径即**无流量时错误比例为 0**，健康零错误而不是"没有数据"。

**看不到时怎么办**

- 结果为空：先单独执行分母确认有值、时间范围覆盖最近 5 分钟；想看"分母为零"的现场，等步骤 9 的 no-traffic——届时朴素比例返回 NaN、标准形式返回 0。
- 0.001 不是错误率阈值，只是让除法有意义的分母下限；不要随意改大。

### 步骤 5：切换 slow-inventory，计算 P50/P95/P99

**操作**

先在基线执行并记录（P50/P99 把 0.95 换成 0.50、0.99）：

```promql
# 分位数（本课核心 PromQL 之三）
histogram_quantile(0.95, sum by (service, le) (rate(demo_http_request_duration_seconds_bucket[5m])))

# 平均值：回答"平均体验"，与 P95 对比
sum by (service) (rate(demo_http_request_duration_seconds_sum[5m]))
/
sum by (service) (rate(demo_http_request_duration_seconds_count[5m]))

# 错误写法：按每个标签组合分别算分位，序列多且数值失真
histogram_quantile(0.95, rate(demo_http_request_duration_seconds_bucket[5m]))
```

注入慢库存，等待 2—5 分钟（5m 窗口填充得越满，分位数越接近稳定值）后重新执行并记录对比值：

```bash
bash platform-lgtm/scripts/scenario slow-inventory
```

**预期结果**

- 基线：库存服务 P50/P95 与注入延迟区间（20—80ms）同量级；订单前台略高（含调用库存的等待时间）。
- slow-inventory：库存服务 P50/P95/P99 全部升入 900—1500ms 区间，且 P50 < P95 ≤ P99；订单前台分位数同步升高（每笔结算都等库存）。
- 平均值明显低于 P95：慢请求集中在小比例尾部，均值被快请求稀释——这就是"平均值与 P95 回答不同问题"；错误写法返回每个标签组合各自算出的分位数，正确做法是先 `sum by (service, le)` 聚合出整体分布。

**看不到时怎么办**

- 查询为空：核对指标名与 le 标签是否存在；分位数为 +Inf 说明桶样本缺失，先查原始 bucket 样本。
- 两个服务分位数完全一样：检查 sum by 是否漏掉了 service。

### 步骤 6：定义 99.9% 可用性的 SLI 与错误预算

**操作**

在你的笔记中完成 SLO 定义卡：

| 项目 | 内容 |
|---|---|
| SLI 名称 | 结算链路可用性 |
| 定义 | `订单前台` 的 `/api/checkout` 请求中非 5xx 的比例 |
| 好事件 | `demo_http_requests_total` 中 `status_code` 不匹配 5xx 的样本 |
| 总事件 | 同一指标的全部样本（不限状态码） |
| SLO 目标 | 99.9%（30 天滚动窗口，生产口径） |
| 错误预算 | 0.1% × 总请求 ≈ 每月 43.2 分钟不可用 |
| 课堂检测规则 | 2m 窗口错误比例 > 5%（50 倍燃烧率）持续 2 分钟（步骤 8） |
| 责任人 | 你的小组（TEAM03） |
| 恢复验证 | 错误比例回到 0，对应规则回到 inactive |

在 Prometheus 验证 SLI（基线应为 1）：

```promql
1 - sum(rate(demo_http_requests_total{service="订单前台", route="/api/checkout", status_code=~"5.."}[5m]))
    / clamp_min(sum(rate(demo_http_requests_total{service="订单前台", route="/api/checkout"}[5m])), 0.001)
```

计算并写进卡片：25% 错误率时预算耗尽时间 = 0.1% ÷ 25% × 30 天 ≈ **2.9 小时**；5% 阈值对应 0.1% ÷ 5% × 30 天 = **14.4 小时**。

**预期结果**

- 基线 SLI = 1（100% 可用）。基线不含人工错误；制造错误必须用 `error-inventory`。
- 你能解释口径决策：4xx 是客户端错误，本课约定不计入坏事件；好/坏事件口径是业务决策，必须写进定义卡，不能藏在查询里。

**看不到时怎么办**

- SLI 不是 1：先查 `/admin/chaos` 确认是否仍处基线；与同伴口径不一致时把分歧写进定义卡备注，课堂讨论后统一。

### 步骤 7：建立三条有注释的录制规则

**操作**

创建 `platform-lgtm/prometheus/rules/demo_recording.yaml`（环境实施后以实际挂载路径为准）：

```yaml
# demo_recording.yaml —— 第 3 课录制规则（TEAM03）
# 责任人：TEAM03 值班组；严重级别：informational（只预计算，不告警）
# 影响与恢复验证：供仪表板与告警规则复用，失效会导致依赖查询变慢或告警无法评估；
#   promtool check rules 通过、demo:* 指标与直接表达式一致、Rules 页持续评估无错误
groups:
  - name: demo-recording-rules
    rules:
      # 1) 各服务每秒请求速率（1m 窗口）
      - record: demo:http_requests:rate1m_by_service
        expr: sum by (service) (rate(demo_http_requests_total[1m]))

      # 2) 各服务 5xx 错误比例（5m 窗口，clamp_min 防止无流量时分母为零）
      - record: demo:http_requests:error_ratio5m_by_service
        expr: |
          sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[5m]))
          /
          clamp_min(sum by (service) (rate(demo_http_requests_total[5m])), 0.001)

      # 3) 各服务 P95 延迟（5m 窗口，必须先按 service、le 聚合）
      - record: demo:http_request_duration:p95_5m_by_service
        expr: histogram_quantile(
                0.95,
                sum by (service, le) (rate(demo_http_request_duration_seconds_bucket[5m]))
              )
```

确认 `prometheus.yml` 的 `rule_files` 包含该目录，然后检查语法并加载：

```bash
docker compose -f platform-lgtm/compose.yaml exec prometheus promtool check rules /etc/prometheus/rules/demo_recording.yaml
curl -sS -X POST http://localhost:9090/-/reload
```

在 Prometheus UI 的 Status → Rules 确认规则组出现，再查询录制结果并对照直接表达式：

```promql
demo:http_requests:rate1m_by_service
demo:http_requests:error_ratio5m_by_service
demo:http_request_duration:p95_5m_by_service
```

**预期结果**

- `promtool check rules` 无报错；reload 成功；三条规则出现在 Rules 页面，每轮评估刷新时间戳、无评估错误。
- 录制指标与直接表达式数值一致（评估时刻不同允许秒级差异）。你能解释三件事：命名（级别:指标:操作）、维度保留（sum by 只保留 service）、计算成本（每条规则每轮评估都执行，窗口与聚合要克制）。

**看不到时怎么办**

- check rules 报错：按行号修正缩进或括号；`expr: |` 之后必须是合法 PromQL。
- `/-/reload` 返回 404：Prometheus 未启用 `--web.enable-lifecycle`，改用 `docker compose -f platform-lgtm/compose.yaml restart prometheus`。
- Rules 页面没有新组：确认 `rule_files` 通配符覆盖该目录；录制指标为空则等待 1—2 个评估周期再看。

### 步骤 8：建立快速燃烧率告警，注入 error-inventory

**操作**

创建 `platform-lgtm/prometheus/rules/demo_alerts.yaml`：

```yaml
# demo_alerts.yaml —— 第 3 课 Prometheus 原生告警规则（课堂缩短窗口版，TEAM03）
# 说明：本环境未部署 Alertmanager，Prometheus 只评估不通知；通知链路在第 8 课用 Grafana-managed Alerting 完成。
groups:
  - name: demo-slo-alerts
    rules:
      # 快速燃烧率：2m 窗口 5xx 比例 > 5%（99.9% SLO 的 50 倍燃烧率），持续 2 分钟
      - alert: DemoSLOFastBurn
        expr: |
          sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[2m]))
          /
          clamp_min(sum by (service) (rate(demo_http_requests_total[2m])), 0.001)
          > 0.05
        for: 2m
        labels:
          severity: critical
          owner: TEAM03
        annotations:
          summary: "服务 {{ $labels.service }} 错误比例超过课堂快速燃烧阈值"
          description: "2 分钟窗口 5xx 比例 {{ $value | humanizePercentage }}，超过 5%；25% 失败率下整月错误预算约 2.9 小时耗尽。"
          impact: "结算链路可用性下降，用户正在收到失败响应"
          runbook: "核对 Grafana Annotation 与 /admin/chaos；检查库存服务日志与 Trace；scenario baseline 止损；恢复验证：错误比例回到 0、本规则回到 inactive。"

      # 流量中断：结算路由速率低于 1 RPS，持续 2 分钟；or vector(0) 兜底"序列完全消失"
      - alert: DemoCheckoutNoTraffic
        expr: |
          (
            sum(rate(demo_http_requests_total{service="订单前台", route="/api/checkout"}[2m]))
            or vector(0)
          ) < 1
        for: 2m
        labels:
          severity: warning
          owner: TEAM03
        annotations:
          summary: "订单前台结算路由流量中断或低于 1 RPS"
          description: "2 分钟窗口结算速率 {{ $value }} RPS。本规则只说明没有请求，不说明服务出错；若错误比例规则仍为 inactive，则是流量中断而非失败率上升。"
          impact: "无法获得真实用户流量证据；若上游仍在运行，用户可能无法访问"
          runbook: "检查 traffic-generator 容器与 Grafana Annotation；scenario baseline 恢复流量；恢复验证：速率回到约 6 RPS、本规则回到 inactive。"
```

用步骤 7 相同方式执行 `promtool check rules` 并 reload，在 Prometheus UI 的 Alerts 页确认两条规则都是 **inactive**（评估节奏由 `prometheus.yml` 的 `global.evaluation_interval` 决定，课堂环境为快速观察把该值设得很短，实施后核对实际配置）。然后注入并观察约 5 分钟，同时执行错误比例查询：

```bash
date '+%H:%M:%S'
bash platform-lgtm/scripts/scenario error-inventory
```

```promql
sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[2m]))
/ clamp_min(sum by (service) (rate(demo_http_requests_total[2m])), 0.001)
```

**预期结果**

- 注入后错误比例在 2m 窗口内快速爬升到约 0.25 并稳定在 25% 附近——库存 25% 失败传导为前台 503，**两个服务**同时升高；`DemoSLOFastBurn` 经历 inactive → pending（条件满足但未满 2 分钟）→ firing（持续满 2 分钟），总检测时间 ≈ 窗口填充时间 + 2 分钟 `for`，课堂环境约 2.5—3 分钟，记录实际值。
- Alerts 页显示 firing，但**没有任何通知发出**——没有 Alertmanager 时 Prometheus 只评估不通知，这是本课预期。Grafana 出现 error-inventory 场景 Annotation。

**看不到时怎么办**

- 规则一直 inactive：直接执行 expr 看当前值，确认 Rules 页无评估错误、`for: 2m` 与评估间隔配置正确；pending 后又回 inactive 说明注入未生效（查 `/admin/chaos`）或错误率卡在阈值边缘。
- 想看"两套状态机"的现场：打开 Grafana Alerting 页面对比——Grafana-managed 规则是 Normal/Pending/Alerting/Recovering，另有 No Data/Error 健康状态，与 Prometheus 原生状态机不是一回事。

随后执行 `bash platform-lgtm/scripts/scenario baseline` 恢复，观察该规则在下一个评估周期回到 inactive（通常几十秒内），记录恢复时间。为什么不用录制规则 `demo:http_requests:error_ratio5m_by_service` 当告警——它是 5m 平滑窗口，告警需要更灵敏的 2m 窗口；实践中若告警也走 2m，可另录一条短窗口比例供复用。

### 步骤 9：验证流量中断规则，切换 no-traffic

**操作**

先确认 `DemoCheckoutNoTraffic` 处于 inactive，并执行（理解"序列仍在"）：

```promql
# no-traffic 前：速率约 6 RPS；absent 返回空（Counter 序列存在）
demo_http_requests_total{service="订单前台", route="/api/checkout"}
absent(demo_http_requests_total{service="订单前台", route="/api/checkout"})
```

然后切换并观察约 5 分钟：

```bash
date '+%H:%M:%S'
bash platform-lgtm/scripts/scenario no-traffic
```

```promql
# 观察速率滑落；再执行一次 absent，并查看错误比例的录制结果
sum(rate(demo_http_requests_total{service="订单前台", route="/api/checkout"}[2m]))
absent(demo_http_requests_total{service="订单前台", route="/api/checkout"})
demo:http_requests:error_ratio5m_by_service
```

**预期结果**

- no-traffic 后速率在 2m 窗口内线性滑落到 0；`DemoCheckoutNoTraffic` 进入 pending，持续满 2 分钟后 firing（全程约 3.5—4 分钟，记录实际值）。
- **关键对照**：`DemoSLOFastBurn` 保持 inactive——clamp_min 使错误比例恒为 0。两条规则组合才能区分"健康零错误"（有流量、零错误）与"无请求"（零流量）：单看错误规则会把后者误判成健康。再次执行 `absent(...)` 仍是空——no-traffic 只让 Counter 冻结、序列没有消失；`absent` 适用的是目标下线、指标改名这类"整个序列消失"的情形。

**看不到时怎么办**

- 流量规则不 firing：直接查速率是否已低于 1，确认阈值与 `for: 2m`。
- 错误规则反而 firing：切换前仍在 error-inventory 且 5xx 样本尚未滑出窗口；等待窗口滑过或先恢复 baseline 再重做。
- 想验证 `or vector(0)` 的价值：临时删掉它重载规则，在 no-traffic 下规则仍会 firing（序列还在）；它兜底的是序列彻底消失时表达式为空、静默不触发的情形。

### 步骤 10：恢复 baseline，核对规则状态并记录时间线

**操作**

```bash
date '+%H:%M:%S'
bash platform-lgtm/scripts/scenario baseline
```

观察流量规则 firing → inactive；再核对：

```promql
sum by (service) (rate(demo_http_requests_total[1m]))
demo:http_requests:error_ratio5m_by_service
```

在 Grafana 打开面板的 Annotation 列表，把本课全部场景切换（含 scenario_id 与时间）填入时间线表：

| 事件 | 时间 | 证据来源 |
|---|---|---|
| T0 注入 error-inventory | | Grafana Annotation |
| T1 DemoSLOFastBurn 进入 firing | | Prometheus Alerts 页 |
| T2 恢复 baseline，该规则回到 inactive | | Prometheus Alerts 页 |
| T3 注入 no-traffic | | Grafana Annotation |
| T4 DemoCheckoutNoTraffic 进入 firing | | Prometheus Alerts 页 |
| T5 恢复 baseline，该规则回到 inactive | | Prometheus Alerts 页 |

**预期结果**

- 速率回到约 6 RPS、错误比例回到 0，两条规则都回到 inactive；时间线完整：发现（注入）→ 触发（firing）→ 恢复（inactive），Annotation 时间比手工记忆可靠。
- 最后运行一次 `platform-lgtm/scripts/verify-live-data.sh`，确认环境回到可交付状态。

**看不到时怎么办**

- 规则仍 firing：场景未生效或窗口内仍有旧样本，查 `/admin/chaos` 与场景脚本输出；恢复时间缺失时以 Grafana Annotation 时间为准回填。
- 时间线里出现"通知已发送"：删掉——本课没有 Alertmanager，firing 不等于已通知。

## 六、独立练习

1. 在 burst 期间比较录制规则 `demo:http_requests:rate1m_by_service` 与直接表达式的结果，验证一致性并解释允许的差异。
2. 写出库存服务 P50 查询，并在 slow-inventory 下与 P95 对比，说明差距的业务含义。
3. 若错误率稳定在 10%，99.9% SLO 的整月错误预算多少小时耗尽？写出算式。
4. 设计一条用 `absent()` 检测"订单前台指标序列消失"的告警表达式，并说明它与流量中断规则的区别。
5. 解释为什么 no-traffic 下错误比例规则保持 inactive 是正确行为而不是漏报。
6. 为同一 SLI 起草一条"慢燃烧率"规则（10m 窗口、1% 阈值、持续 10 分钟），说明它在生产中的作用。
7. 若把请求速率录制规则改为保留 route 维度，写出表达式并估算序列数变化。
8. 重启库存服务容器（Counter 归零），验证 rate/increase 不会出现负值并解释原因；同时观察重启是否触发快速燃烧率规则，说明为什么触发或不触发是合理行为。

## 七、参考答案

### 练习 1

两条查询在 burst 期间都应显示约 30 RPS；录制指标与直接表达式允许秒级差异（评估与查询时刻不同）。数值长期不一致时检查规则文件是否被正确加载。

### 练习 2

```promql
histogram_quantile(0.50, sum by (service, le) (rate(demo_http_request_duration_seconds_bucket[5m])))
```

slow-inventory 下库存服务 P95 远高于 P50，说明慢请求集中在尾部分布；P50 会让"一半用户"看起来很好，P95 才能暴露尾部体验。

### 练习 3

0.1% ÷ 10% × 30 天 = 0.3 天 = **7.2 小时**。错误率越低预算耗尽越慢，这正是需要慢燃烧率规则的原因。

### 练习 4

```promql
absent(demo_http_requests_total{service="订单前台"})
```

`absent` 检测"最近 5 分钟完全没有该序列的样本"（目标下线、指标改名），而低速率规则检测"序列存在但速率接近零"（流量中断）。no-traffic 下 Counter 冻结但序列仍在，因此只有后者触发。

### 练习 5

SLO 口径约定"无流量时错误比例为 0"：clamp_min 使 0 ÷ 0.001 = 0，规则安静；无请求由流量中断规则负责检测，两条规则各管一种症状。

### 练习 6

```yaml
- alert: DemoSLOSlowBurn
  expr: sum by (service) (rate(demo_http_requests_total{status_code=~"5.."}[10m])) / clamp_min(sum by (service) (rate(demo_http_requests_total[10m])), 0.001) > 0.01
  for: 10m
  labels:
    severity: warning
    owner: TEAM03
  annotations:
    summary: "服务 {{ $labels.service }} 错误比例缓慢消耗错误预算"
    runbook: "核对 Annotation 与错误日志；恢复验证：错误比例回到 0。"
```

1% 错误率是 10 倍燃烧率，约 3 天耗尽整月预算。快慢两条规则分别捕捉"急性事故"与"慢性漏预算"。

### 练习 7

```promql
sum by (service, route) (rate(demo_http_requests_total[1m]))
```

序列数变为服务 × 路由的组合数，比按服务聚合多几倍；保留 route 的代价是更多序列与更高查询成本，只在需要按路由排障时使用。

### 练习 8

重启后 Counter 归零，rate/increase 不会出现负值（Prometheus 检测到样本变小即按计数器重置处理）；重启期间若 5xx 比例持续超过 5% 达 2 分钟，快燃规则会 firing——这是正确的症状告警行为，恢复后应自行回到 inactive。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能解释 Instant/Range Vector、Selector、Offset、聚合、向量匹配与 Subquery。
- [ ] 我能在 baseline 与 burst 下验证按服务请求速率的数量级（约 6 与约 30 RPS）。
- [ ] 我能写出带 clamp_min 的 5xx 比例，并解释无流量时结果为 0 而不是 NaN。
- [ ] 我在 slow-inventory 下得到各服务 P50/P95/P99，并能解释平均值与 P95 的差异。
- [ ] 我完成了 SLO 定义卡：SLI、好事件、总事件、错误预算、燃烧率阈值与责任人。
- [ ] 我有三条可用的录制规则和两条可行动的告警规则，均含责任人、严重级别、影响、Runbook 与恢复验证方法，promtool check 通过。
- [ ] 我观察到 inactive → pending → firing 与恢复全过程并记录了时间；能区分"健康零错误"与"无请求"、两套告警状态机、absent 与低速率检测的适用场景，且没有声称本课 firing 的规则发出了通知。

## 九、恢复基线

本课结束前恢复基线并验收：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

同时确认：Prometheus Alerts 页两条规则回到 inactive、三条录制规则持续评估无错误、请求速率约 6 RPS 且错误比例 0。如果准备继续下一课，请保持环境运行；不要自行执行带 `-v` 的删除命令。

## 十、延伸阅读与下一课

- [Prometheus 查询基础](https://prometheus.io/docs/prometheus/latest/querying/basics/)
- [Prometheus 查询函数](https://prometheus.io/docs/prometheus/latest/querying/functions/)
- [Prometheus 录制规则](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/)
- [Prometheus 告警规则](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)
- [Grafana Alerting 规则状态与健康](https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rule-evaluation/alert-rule-state-and-health/)
- [Google SRE 工作手册：基于 SLO 的告警](https://sre.google/workbook/alerting-on-slos/)
- 下一课：[第 4 课：OpenTelemetry 日志与 Trace 埋点](04-OpenTelemetry日志与Trace埋点.md)

完成本课后，你不应只会"复制一条 PromQL"，而应能证明：每个查询回答什么问题、分位数为什么必须先按 le 聚合、SLO 的预算还剩多少，以及规则状态与通知之间的真实边界。

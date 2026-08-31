# 第 3 课：Trace Analytics 与故障演练

> 环境状态：本课属于 OpenSearch 选修课程，使用 `platform/` 环境（已建成）。本课的四场演练（业务错误、管道中断、库存宕机、高基数评审）都可直接执行。本课不含 Loki/Tempo——那是 LGTM 核心课程的排障主线。

## 一、本课目标

完成本课后，你应该能够：

1. 用同一套「排障证据链」结构完成发现、影响、时间线、假设、验证、止血、根因、修复、回归九步。
2. 用 OpenSearch Trace Analytics 与服务地图定位错误和慢请求。
3. 区分「业务故障」「采集管道故障」和「查询错误」三类问题。
4. 量化管道中断造成的数据缺口（RPO），并说明为什么内存队列会丢数据。
5. 识别高基数设计错误，并给出替代方案。

## 二、预计时间

| 环节 | 时间 |
|---|---:|
| 理论阅读（排障证据链） | 20 分钟 |
| 演练 A：业务错误率与延迟 | 1.5 小时 |
| 演练 B：管道后端中断 | 1.5 小时 |
| 演练 C：库存服务宕机 | 40 分钟 |
| 演练 D：高基数设计评审 | 30 分钟 |
| 复盘与报告 | 40 分钟 |
| 合计 | 约 5～6 小时 |

## 三、前置条件

- 已完成[第 1 课](01-环境与OpenSearch数据流.md)与[第 2 课](02-日志检索与Query-DSL-PPL.md)。
- 环境处于运行状态，`platform/scripts/verify-live-data.sh` 七项通过。
- 每场演练开始前先切回 `baseline`，结束前恢复 `baseline`。

## 四、必要理论：排障证据链

每场演练都用同一个结构，不要跳过任何一步：

1. **发现**：哪个 SLI/告警首先变化？
2. **影响**：哪个用户旅程、服务、地域或租户受影响？
3. **时间线**：从什么时候开始，与发版/配置/流量是否对齐？
4. **假设**：最多同时保留 2～3 个可验证假设。
5. **验证**：每个假设用哪个指标、Trace、日志或配置证伪？
6. **止血**：如何在可逆的前提下缩小影响？
7. **根因**：什么机制导致了问题，不只是「CPU 高」。
8. **永久修复**：代码、配置、容量、流程与护栏分别改什么？
9. **回归**：用哪些量化指标证明真正恢复？

## 五、演练 A：业务错误率与延迟

### 注入

```bash
bash platform/scripts/scenario error-inventory
```

注入后库存服务 25% 的查询失败，返回 503。

### 学员任务

1. 在 Grafana 记录错误率和 P95 开始变化的时间。
2. 在 Prometheus 查看错误率与延迟相关指标和 Alerts。
3. 在 OpenSearch Dashboards → Trace Analytics 筛选错误 Trace，找到最早进入 ERROR 状态的 Span。
4. 复制 `traceId`，在日志中查同一 Trace 的所有日志，按时间升序排列。
5. 说明为什么订单前台返回 503，但根因在库存服务。
6. 对比业务错误与 Collector/OpenSearch 管道指标，证明观测管道本身正常。

### 恢复

```bash
bash platform/scripts/scenario baseline
```

不要在指标瞬间下降时就结束，要等待告警恢复、P95 回到基线、Collector 无队列堆积，并且新请求成功。

## 六、演练 B：管道后端中断

这个演练**不中断业务**，只停止 Data Prepper：

```bash
bash platform/scripts/scenario data-prepper-down
```

### 观察（逐条记录证据）

- 业务指标（Prometheus 拉取）是否继续？
- 日志/Trace 的新增是否停止？
- Collector 的 exporter queue 和 retry 如何变化？
- 当队列满时，哪个指标表明数据开始被拒绝或丢失？

> Data Prepper 会在 3 分钟后自动恢复（`scenario` 脚本内置自动拉起）。你也可以手动提前恢复：`docker compose -f platform/compose.yaml start data-prepper`。

### 恢复与追赶

恢复后：

```bash
bash platform/scripts/scenario baseline
```

计算恢复后的追赶速度，证明积压最终归零。课堂配置使用**内存队列**，Collector 容器在中断期重启会丢队列中数据——这是设计上的 RPO 差异，不是界面问题。

### 学员任务

写清：这个故障下，哪部分可观测数据有缺口？缺口有多大？生产环境用持久化队列（如 Kafka 或持久缓冲）能解决到什么程度、代价是什么？

## 七、演练 C：库存服务宕机

```bash
bash platform/scripts/scenario dependency-down
```

### 观察

- `up{job="库存服务"}` 变为 0。
- 订单前台 503 升高。
- 库存服务新指标序列变 stale。
- 该服务不再生成新 Span/日志。

注意：「无新库存 Trace」**不能单独证明**库存服务宕机——也可能是没有流量或埋点管道断了。要用 `up` 指标、错误日志、服务地图三者交叉验证。

### 恢复

```bash
bash platform/scripts/scenario baseline
```

## 八、演练 D：高基数设计评审

不在共享课堂中真实生成数百万序列。请对如下变更做代码评审：

```python
REQUESTS.labels(
    service=SERVICE_NAME,
    route=request.url.path,
    user_id=current_user.id,
    request_id=request.headers["x-request-id"],
).inc()
```

### 要求

找出三个问题，并给出替代方案：

1. 原始 URL 可能包含路径 ID（如 `/api/stock/{sku}` 未用 route template）。
2. `user_id`、`request_id` 无界。
3. 基数乘法会同时作用，放大时间序列数量。

替代方案：使用 route template；用有界 `tenant/region/status_class`；请求级 ID 进 Trace/日志，而不是指标标签。

## 九、演练报告模板

每场演练至少写一份报告：

```text
演练名称：
参与人：
开始/结束时间：
预期影响：
实际影响：
第一发现信号：
时间线：
假设与验证证据：
止血动作：
根因机制：
数据缺口/RPO：
永久改进：
回归指标：
新的 Runbook/告警/仪表板改动：
```

## 十、独立练习

1. 完成演练 A，并写出「为什么前台 503 但根因在库存服务」的证据链。
2. 在演练 B 中量化数据缺口：记录中断时长、队列峰值、恢复后追赶耗时。
3. 在演练 C 中用三种独立证据证明库存服务宕机。
4. 完成演练 D 的代码评审，写出三个问题与替代方案。

## 十一、参考答案（评分要点）

- **只重启、不验证假设**：不合格。
- **只有指标截图，没有 Trace/日志关联**：最高 60%。
- **能区分业务故障和管道故障，并量化数据缺口**：合格。
- **能提出限流、降级、持久队列、容量和回归的权衡**：优秀。

### 演练 A 关键结论

订单前台收到库存服务 503 后向上抛 503，属于「业务故障沿调用链传播」；根因在库存服务的故障注入。证据链：Grafana 错误率上升 → Prometheus `demo_http_requests_total` 中 `status_code=503` 增长 → Trace Analytics 中库存服务 Span 进入 ERROR → 日志中「库存查询被故障注入中断」。同时 Collector/Data Prepper 管道指标正常，证明观测管道没有说谎。

### 演练 B 关键结论

业务指标走 Prometheus 拉取，不受 Data Prepper 影响；日志/Trace 走 Collector → Data Prepper，Data Prepper 停止后新增停止，Collector 队列上升直至拒绝。内存队列在 Collector 重启时丢数据，RPO 取决于中断时长与队列容量；生产用持久化队列可缩小缺口但引入磁盘、fsync 与重调度成本。

## 十二、过关清单

- [ ] 我用同一套证据链完成了至少三场演练。
- [ ] 我能区分业务故障、管道故障和查询错误。
- [ ] 我量化过演练 B 的数据缺口与追赶耗时。
- [ ] 我在演练 C 中用三种独立证据证明库存宕机。
- [ ] 我找出了演练 D 的高基数问题并给出替代方案。
- [ ] 每场演练结束都恢复了 `baseline` 并重新通过自检。

## 十三、恢复基线

```bash
bash platform/scripts/scenario baseline
bash platform/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate": 0.0, "min_delay_ms": 20, "max_delay_ms": 80}
```

## 十四、延伸阅读

- [OpenSearch Trace Analytics](https://docs.opensearch.org/latest/observing-your-data/trace/)
- [Data Prepper Trace Analytics 管道](https://docs.opensearch.org/latest/data-prepper/common-use-cases/trace-analytics/)
- [OpenSearch ISM 生命周期策略](https://docs.opensearch.org/latest/im-plugin/ism/index/)
- 课程速查：[常用命令与查询速查](附录-命令与查询速查.md)

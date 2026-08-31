# Grafana 可观测全栈中文自学教程（LGTM 核心课程）

这套教程不是课程大纲，也不是讲师演示提词器。它按照“先理解、再跟做、再独立完成、最后验收”的顺序编写，目标是让第一次接触可观测技术栈的学习者能够从第 1 课一直学到综合演练。

课程采用两条明确的数据链路：

```text
指标：应用/Exporter /metrics → Prometheus 拉取和存储 → Grafana 查询
日志：应用 OTel Logs → Alloy → Loki → Grafana 查询
Trace：应用 OTel Traces → Alloy → Tempo → Grafana 查询
```

Grafana 不存储指标、日志或 Trace。OpenTelemetry 主要负责日志和 Trace 的标准化埋点、上下文传播与采集；已有 Prometheus 指标不必强制绕进 OTel 管道。

本教程集只覆盖 **LGTM 核心课程**。OpenSearch/Data Prepper 属于[独立选修课程](../15-OpenSearch独立选修课程.md)，有自己的讲义与环境，不出现在本教程任何章节。

## 1. 开始前先看环境状态

本课程依赖 [课程规划与实施规范](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 环境（Prometheus 原生指标 + Alloy + Loki + Tempo + Grafana 三信号关联 + Keycloak/插件叠加层）。**该环境已实施并通过冒烟验证**（verify-live-data.sh 七项验收 7/7），各课命令可直接执行。

环境落地情况：

- **核心栈与叠加层已实施**：对应 Compose Service、配置和脚本均已落地并冒烟验证，可直接操作。
- **插件源码工程课堂现场生成**：教程 09/12 的插件工程由学员现场脚手架生成，仓库已提供空目录占位（`extensions/grafana-ops-panel/`）与开发叠加层。

Alloy、Loki、Tempo、Keycloak 均已落地；插件工程由教程 09/12 课堂现场生成。环境实施边界与验收标准见[课程规划](../14-Grafana可观测全栈培训课程规划.md)。

## 2. 课程顺序

不要按产品名称随意跳课。后面的课程会使用前面建立的查询、数据契约和排障方法。

| 顺序 | 课程 | 建议时间 | 执行状态 | 学完后的可验证能力 |
|---:|---|---:|---|---|
| 1 | [环境与第一笔请求](01-环境与第一笔请求.md) | 4—6 小时 | 环境已实施 | 证明数据是刚产生的，画清数据路径 |
| 2 | [Prometheus 采集与指标设计](02-Prometheus采集与指标设计.md) | 6 小时 | 环境已实施 | 配置抓取、选择指标类型、控制标签基数 |
| 3 | [PromQL、Histogram、SLO 与规则](03-PromQL-Histogram-SLO与规则.md) | 6—8 小时 | 环境已实施 | 独立写 RED、P95、错误率和告警规则 |
| 4 | [OpenTelemetry 日志与 Trace 埋点](04-OpenTelemetry日志与Trace埋点.md) | 6—8 小时 | 环境已实施 | 解释 SDK、Context、Resource、Span 与关联日志 |
| 5 | [Alloy 采集管道与可靠性](05-Alloy采集管道与可靠性.md) | 6 小时 | 环境已实施 | 判断接收、队列、失败、重试和数据缺口 |
| 6 | [Loki 日志与 LogQL](06-Loki日志与LogQL.md) | 6 小时 | 环境已实施 | 使用 LogQL 查实时日志并控制 Stream 基数 |
| 7 | [Tempo 链路与 TraceQL](07-Tempo链路与TraceQL.md) | 6 小时 | 环境已实施 | 搜索慢/错 Trace，完成三信号关联 |
| 8 | [Grafana 运维工作台与 Alerting](08-Grafana运维工作台与Alerting.md) | 8 小时 | 环境已实施 | 建立值班、排障、管道和治理四页工作台 |
| 9 | [Grafana Panel 插件开发](09-Grafana-Panel插件开发.md) | 6—8 小时 | 环境已实施 | 开发读取 DataFrame 的错误预算 Panel |
| 10 | [Grafana 用户权限与 Keycloak OIDC](10-Grafana用户权限与Keycloak-OIDC.md) | 6—8 小时 | 环境已实施 | 验证 OIDC、Team、Folder、Service Account 和 403 |
| 11 | [综合故障演练与结业考核](11-综合故障演练与结业考核.md) | 6 小时 | 环境已实施 | 在限定时间内完成发现、定位、恢复和复盘 |
| 12 | [Grafana Data source 与 App 插件进阶](12-Grafana-DataSource与App插件进阶.md) | 12 小时 | 环境已实施 | 理解 Backend、App、签名、测试和发布 |

辅助资料：

- [常用命令与查询速查](附录A-常用命令与查询速查.md)
- [故障排查决策树与术语表](附录B-故障排查决策树与术语表.md)
- [课程规划与实施规范](../14-Grafana可观测全栈培训课程规划.md)

## 3. 建议学习节奏

### 集中学习

按照 10 天必修执行，每天净学习 6 小时：

1. 90 分钟阅读理论并回答“为什么”。
2. 45 分钟跟随文档做一遍。
3. 105 分钟不跳步完成引导实操。
4. 90 分钟关闭参考答案，完成独立任务。
5. 30 分钟执行过关清单和恢复基线。

第 9、10 课完成后执行第 11 课。第 12 课是插件研发人员的两天进阶内容。

### 业余自学

建议每周 3 次，每次 2 小时：

- 第一次：理论、术语和架构图。
- 第二次：跟随式实操，保留命令输出。
- 第三次：独立任务、故障恢复和学习记录。

不要在一次晚上同时学习 PromQL、LogQL 和 TraceQL。三种查询语言的数据模型不同，混在一起容易形成“只会复制查询”的假熟练。

## 4. 环境的启动方法

以下命令对应 `platform-lgtm/` 环境的实施契约，目前尚未落地：

```bash
cd platform-lgtm
./scripts/start.sh
```

首次启动等待 1—3 分钟，然后运行七项实时性自检：

```bash
./scripts/verify-live-data.sh
```

健康基线与故障注入（场景控制器）：

```bash
./scripts/scenario baseline          # 0% 错误率基线
./scripts/scenario error-inventory  # 库存 25% 失败 + 延迟
./scripts/scenario baseline          # 恢复
```

停止环境但保留数据：

```bash
./scripts/stop.sh
```

环境已实施：教程中的命令可直接执行（对应文件、Compose Service 和配置均已落地并冒烟验证）。

## 5. 环境入口（实施契约）

| 页面/服务 | 地址 | 用途 |
|---|---|---|
| Grafana | <http://localhost:3001> | 三信号查询、工作台、告警、插件 |
| Prometheus | <http://localhost:9090> | Targets、Graph、Rules、Alerts |
| Loki API | <http://localhost:3100> | 日志后端查询 |
| Tempo API | <http://localhost:3200> | Trace 后端查询 |
| Alloy | <http://localhost:4318>（HTTP）/ 4317（gRPC） | OTLP 接收、管道组件 |
| 订单前台 | <http://localhost:8080/docs> | 手工请求和 `/metrics` |
| 库存服务 | <http://localhost:8081/docs> | 健康检查和故障参数 |
| Keycloak | <http://localhost:8085> | OIDC 身份叠加层 |
| Mailpit | <http://localhost:8025>（SMTP 1025） | 告警邮件观察 |
| Webhook Sink | <http://localhost:9080> | 告警通知接收观察 |

这些入口在环境实施前不编造地址、不声称可用。

## 6. 每一课的固定使用方法

### 第一步：做前置检查

先运行课程开头列出的检查。检查未通过时停止，不要继续积累错误状态。

### 第二步：自己预测

执行每个操作前，先写下你认为哪些信号会变化。例如停止 Loki 时：

- Prometheus 原生指标应继续增长。
- Loki 日志会停止变新，Tempo Trace 继续变新。
- Alloy 可能出现发送失败或队列变化。

先预测再观察，才能区分理解和事后解释。

### 第三步：保留证据

每个结论至少保留以下三项中的两项：

- 查询及其时间范围。
- API/命令输出。
- Dashboard/Explore 链接或截图。

只写“我看到错误”不算证据。应写“14:32—14:37，订单前台 5xx 比例从 0 升到 24%，查询为……”。

### 第四步：独立完成

引导步骤完成后关闭答案，再做独立练习。若仍需逐字复制，说明尚未过关。

### 第五步：恢复基线

每课结束必须：

1. 恢复故障开关（`scenario baseline`）。
2. 启动被停止的容器。
3. 再次执行实时性检查。
4. 确认告警和队列回到预期状态。

## 7. 学习记录模板

每课复制一份：

```text
课程：
日期：
环境版本：

我能用一句话解释的三个概念：
1.
2.
3.

我亲手执行的关键操作：
1.
2.
3.

实时数据证据：
- 查询：
- 时间范围：
- 结果：

遇到的故障：
- 现象：
- 原因：
- 修复：
- 如何证明已恢复：

仍不理解的问题：
1.

本课过关：是 / 否
```

## 8. 什么时候算学会

满足以下条件才进入下一课：

- 不看答案也能解释当前数据路径。
- 能指出查询使用了什么数据模型和时间窗口。
- 能让实时流量产生可见变化，而不是依赖历史截图。
- 能区分业务故障、采集故障、后端故障和查询错误。
- 能恢复环境，并证明数据重新变新。

课程结束时，你应能在 45 分钟内完成：发现用户影响、判断数据可信度、形成指标/Trace/日志证据链、执行恢复、验证回归、提交事故时间线。

## 9. 安全边界

- LGTM 环境使用弱口令并关闭了部分安全能力，只能在本机隔离网络学习。
- 不把环境暴露到公网。
- 不把真实 Token、密码、Cookie 或用户数据写进仓库和截图。
- 不把订单号、用户 ID、Trace ID 设计成 Prometheus 标签或 Loki 索引标签。
- 不在默认环境允许未签名插件；只能在明确的插件开发叠加层中使用。
- Folder/Dashboard 权限不是数据源隔离；OSS Viewer 仍可能直接查询所在 Organization 的数据源。

准备好后，从[第 1 课：环境与第一笔请求](01-环境与第一笔请求.md)开始。

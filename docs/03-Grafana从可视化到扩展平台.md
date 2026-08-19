# Grafana 从可视化到扩展平台

## 一、Grafana 在架构中的位置

Grafana 是查询、可视化、告警和导航层，不是 Prometheus/OpenSearch 原始数据的替代存储。因此 Grafana 挂了通常影响“看”，不应直接影响 Prometheus 抓取或 OpenSearch 写入。

课程预置三个数据源：Prometheus、OpenSearch 日志和 OpenSearch 链路。请在“连接 -> 数据源”检查 URL、索引模式和时间字段。

OpenSearch 两个数据源使用 Data Prepper 的 rollover 别名 `logs-otel-v1` 和 `otel-v1-apm-span`，避免固定在已经停止写入的 `000001` 索引。Grafana OpenSearch 插件 2.34.0 的连接健康检查可能对通配符/别名返回 `Index not found`，因此不能把 Save & test 当作唯一证据；本课同时用实际查询和 OpenSearch 最新时间验证。Grafana 官方插件仓库已记录[通配符导致 REST 健康检查失败的问题](https://github.com/grafana/opensearch-datasource/issues/903)。

## 二、仪表板设计顺序

1. 明确使用者：值班、服务 owner、管理层的问题不同。
2. 先定义决策：看到这个面板后要做什么。
3. 再定义查询：单位、时间窗口、标签与空值语义。
4. 最后选图：Stat 表示当前状态，Time series 看变化，Table 看明细，Heatmap 看分布。

反例：一页 30 个面板、所有线同色、无单位、默认查 30 天、每个面板都重复发出重查询。

## 三、实验：从预置仪表板到排障仪表板

1. 复制“实时流量总览”，命名为“学员-服务排障”。
2. 新建数据源变量 `$service`，查询：`label_values(demo_http_requests_total, service)`。
3. 所有业务面板加上 `{service=~"$service"}`。
4. 增加四个面板：请求率、错误率、P95、当前 firing 告警。
5. 增加 Collector 拒绝数、导出队列和 sent 速率，使业务故障与管道故障在同屏可区分。
6. 为 Histogram 面板开启 exemplar，用 `trace_id` 跳转到 OpenSearch 链路数据源。

验收：只选“库存服务”时图表过滤正确；注入故障后 30-90 秒内能看到错误率、延迟和告警同时变化；能从 exemplar 进入具体 Trace。

## 四、变量、Transform 与 Data Frame

- 变量用于交互式过滤，但不是租户安全边界。用户仍可直接访问数据源。
- Grafana 把数据源结果规范成 Data Frame，面板插件通常处理 frame/field，不应把自己绑定到 Prometheus JSON 原始格式。
- Transform 在 Grafana 侧做 join、reduce、rename 等处理。当数据量大或逻辑需要复用时，应优先放到 recording rule 或存储查询层，不要让每个浏览器重复计算。

## 五、Grafana Alerting

注意区分 Prometheus rule 与 Grafana-managed rule。前者贴近指标源、易于代码化和独立于 Grafana；后者可跨多数据源并有统一界面。生产中要明确规则所有权和唯一真实源，避免两处各维护一份逻辑。

## 六、Provisioning 与版本管理

本项目中数据源和仪表板都使用文件 provisioning。实验：

1. 在 UI 中修改仪表板并导出 JSON。
2. 去除实例特定的 `id`，保留稳定 `uid`。
3. 将 JSON 写回 `platform/grafana/dashboards`，通过代码评审后发布。
4. 用一个测试账号验证 RBAC、文件夹和数据源权限。

## 七、插件类型预览

| 类型 | 解决问题 | 主要技术 |
|---|---|---|
| Panel | 新的可视化方式 | React + TypeScript + `@grafana/data/ui` |
| Data source | 连接新存储或 API | TypeScript，可选 Go backend |
| App | 集成一组页面、数据源和面板 | React + TypeScript，可选 backend |

开发与签名详见第 07 章。

## 八、官方参考

- [Grafana 文档](https://grafana.com/docs/grafana/latest/)
- [Grafana 插件工具](https://grafana.com/developers/plugin-tools)
- [OpenSearch 数据源插件](https://grafana.com/docs/plugins/grafana-opensearch-datasource/latest/)
- [Provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)

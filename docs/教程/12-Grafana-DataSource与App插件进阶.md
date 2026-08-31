# 第 12 课：Grafana Data source 与 App 插件进阶

> 本课解决的问题：当 Prometheus、Loki、Tempo 之外还有一个"库存健康 API"要接入 Grafana 时，如何开发生产级 Data source 插件；以及如何把 Panel、数据源、页面、事件入口和 Runbook 组装成"业务运维入口"App，并走完测试、签名、发布分类、升级与回滚的完整治理。
>
> 环境状态：本课属于两天 12 小时的 Grafana 插件工程深化选修（课程规划第八节，对应第 11 天与第 12 天），依赖 `platform-lgtm/` 环境（已建成）与插件开发叠加层（`compose.plugin-dev.yaml`，已落地）。插件源码工程在本课现场脚手架生成，仓库只提供空目录占位与中文 README。本课不含 OpenSearch——OpenSearch 属于独立的[选修课程](../15-OpenSearch独立选修课程.md)。
>
> 本课以第 9 课"Grafana 插件开发入门"为必修前置：第 9 课的 `extensions/grafana-ops-panel` 工程、开发叠加层与测试习惯直接复用。第 9 课教"做一个能跑的插件"，本课教"做一个能进生产流程的插件"。

## 第一天：Data source 插件与 Go Backend

第一天回答：一个 Data source 插件由哪些部分组成，什么时候需要 Go Backend，以及怎样让自研数据源同时服务于 Dashboard、Explore、变量和 Alerting。理论覆盖 Query/Config Editor、Query Model、DataFrame 返回与 Variable 支持、Data Proxy 与 Backend 的选择标准、`jsonData` 与 `secureJsonData`（Secret 永不回传浏览器）、Go SDK 的实例管理/`QueryData`/`CheckHealth`/`CallResource`，以及缓存、超时、取消、并发、错误语义和自身指标。实操为课堂"库存健康 API"（库存服务 `/health`、`/admin/chaos`、`/api/stock/{sku}`）开发 `grafana-inventory-datasource`，实时查询健康与库存数据。验收：Dashboard、Explore、变量和 Alerting 均可使用；凭据不出现在浏览器网络响应和日志中。

## 第二天：App 插件、测试、签名与发布治理

第二天回答：插件写完只是起点，怎样把它变成可信、可交付、可回滚的工程资产。理论覆盖 App Page、导航、Scenes、UI Extension、内置 Panel/Data source/Dashboard，以及单元、E2E、兼容矩阵、签名、`MANIFEST.txt`、SBOM、依赖许可与漏洞检查。实操建立"业务运维入口"App（`grafana-ops-app`），嵌入服务概览、事件入口和 Runbook。治理部分完成发布分类决策（依据四、4.9 的发布边界表）、签名命令与 `MANIFEST.txt` 验证、升级回归报告和回滚演示。真实 Private signing 只在具备统一 Grafana Cloud 签名账户、`plugins:write` Access Policy Token 和固定 `rootUrls` 时进行，否则不承诺每位学员完成真实签名。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 Config Editor、Query Editor、Query Model、DataFrame 与变量的职责和持久化边界。
2. 依据 Data Proxy 与 Backend 的选择标准，为真实需求选择正确架构。
3. 说明 `jsonData` 与 `secureJsonData` 的差异，并用证据证明 Secret 不落地浏览器与日志。
4. 使用 Go SDK 实现实例管理、`QueryData`、`CheckHealth`、`CallResource`。
5. 解释缓存、超时、取消、并发与错误语义，并为自研数据源暴露自身指标。
6. 让自研数据源同时可用于 Dashboard、Explore、变量与 Grafana Alerting。
7. 使用 App Page、导航、Scenes 与 UI Extension 建立业务运维入口，捆绑内置 Panel/Data source/Dashboard。
8. 完成单元与 E2E 测试、兼容矩阵、签名与 `MANIFEST.txt` 验证、SBOM、依赖许可和漏洞检查。
9. 依据发布边界表完成发布分类决策，并演示升级回归与回滚。

## 二、建议时间

两天共 12 小时，每天净授课 6 小时：

| 天 | 环节 | 时间 |
|---|---|---:|
| 第一天 | 必要理论（Data source 结构与 Backend 选择） | 90 分钟 |
| 第一天 | Config Editor、Query Editor 与 Query Model | 60 分钟 |
| 第一天 | Go Backend：实例管理、`CheckHealth`、`QueryData` | 90 分钟 |
| 第一天 | Dashboard/变量/Alerting 验证与凭据防护验收 | 90 分钟 |
| 第一天 | 复盘与当日证据归档 | 30 分钟 |
| 第二天 | 必要理论（App、测试与发布治理） | 60 分钟 |
| 第二天 | App Page、导航、Scenes 与内置资源 | 90 分钟 |
| 第二天 | 单元、E2E 与兼容矩阵 | 60 分钟 |
| 第二天 | 签名、`MANIFEST.txt`、SBOM 与发布分类决策 | 90 分钟 |
| 第二天 | 升级回归、回滚演示与结课复盘 | 60 分钟 |
| 合计 | | 12 小时 |

## 三、前置知识

- 完成第 9 课：会用 `create-plugin` 脚手架，理解 `plugin.json`、`src/module.ts`、DataFrame 读取、Panel Options，跑过单元与 E2E 测试，知道未签名插件开关只存在于开发叠加层。
- 能阅读 Go：本课 Go 代码由讲师提供骨架，学员读懂并修改，不要求零基础独立写出全部代码。
- 会用第 8 课的 Dashboard、变量与 Grafana Alerting 概念（Normal/Pending/Alerting/Recovering 状态与 No Data/Error 健康）。
- 工具：Node.js、npm、Go、Docker（版本随 `.env.training` 锁定，与课程规划的 Grafana 13.2.0 基线配套）。
- 工程位置：`extensions/grafana-ops-panel`（第 9 课）、`extensions/grafana-inventory-datasource`（本课第一天新建）、`extensions/grafana-ops-app`（本课第二天新建）。

## 四、必要理论

### 4.1 Data source 前端的四块结构

| 结构 | 职责 | 持久化位置 |
|---|---|---|
| Config Editor | 数据源级连接配置：URL、认证 | 数据源 settings（Grafana 数据库） |
| Query Editor | 面板/告警里每一条查询的编辑 UI | 面板或告警的 Query Model JSON |
| 前端 Data source 类 | 接收前端查询调用；有 Backend 时只是转发到 `/api/ds/query` | 无 |
| DataFrame | 查询结果的统一数据格式 | 内存 |

数据源设置与查询是两层配置：URL 和 Token 属于"这台数据源"，查询类型和 SKU 属于"这一条查询"。把两者混在一起是常见误用——例如把 API 地址写进 Query Model，换环境时每个面板都要改。

### 4.2 Query Model：每条查询都是一个持久化对象

每条查询被序列化进 Dashboard/告警 JSON，`refId` 唯一标识它。规则：

- Query Model 字段是持久化契约：改名、改类型必须兼容读取旧值，否则存量面板直接坏。
- 不要写入易变的 UI 状态（当前 tab、折叠状态），否则每次点击都产生无谓的 Dashboard 版本变更。
- 变量引用（`$var`）在发送查询前由 Grafana 插值完成，插件后端看到的是已替换的值。
- 前端与后端共享同一份 Model 定义：前端在 `types.ts` 声明，后端在 Go struct 中解析同一 JSON。

### 4.3 DataFrame 返回与 Variable 支持

DataFrame 由若干 Field 组成：name、type（time/number/string…）、values、labels、config；一次响应可带多个 Frame（多结果集）；时间序列 Frame 以 time Field 为首，这是告警和趋势面板的基础。Variable 支持走同一查询通道：前端-only 数据源用 `metricFindQuery`，有 Backend 时变量查询同样经过 `QueryData`，Grafana 把返回 Frame 的字段值作为变量选项。常见误用：把高基数集合做成全量下拉变量——变量服务于筛选，不是重新发明索引。

### 4.4 Data Proxy 与 Backend 的选择标准

请求路径：浏览器 → Grafana 服务端 → 数据源。Data Proxy 是 Grafana 服务端代为转发（路径 `/api/datasources/proxy/uid/{id}/...`）；Backend 则是插件自带的 Go 子进程，经 gRPC 被 Grafana 调用：

```mermaid
flowchart LR
    B["浏览器（Config/Query Editor）"] -->|"Query Model + 面板/告警请求"| G["Grafana 服务端"]
    G -->|"gRPC，按需启动独立子进程"| P["插件 Backend（Go SDK）"]
    P -->|"HTTP + X-API-Token"| I["库存服务 8081"]
    G -.->|"Data Proxy（无 Backend 时）"| I
    A["Grafana Alerting 评估器"] -->|"QueryData"| P
```

| 需求 | 前端 Data Proxy | Go Backend |
|---|---|---|
| 简单 HTTP API、避免浏览器 CORS | 合适 | 也可以但更重 |
| 密钥仅服务端使用（固定 Header） | `secureJsonData` 支持有限形式 | 任意认证逻辑 |
| Grafana Alerting | 不支持 | 需要（见 4.7） |
| 服务端聚合、转换、缓存 | 不支持 | 支持 |
| 访问仅内网可达的服务 | 取决于 Grafana 部署位置 | 支持 |
| 开发与运维成本 | 低 | 需要 Go 工程与子进程治理 |

选择标准不是"高级就用 Backend"，而是"需求里有没有只能服务端完成的动作"：Alerting、Secret、聚合、内网访问，命中任一项通常就要 Backend。

### 4.5 `jsonData` 与 `secureJsonData`：Secret 永不回传浏览器

- `jsonData`：明文存储，编辑数据源时会返回浏览器；放连接参数（URL、开关），绝不放 Secret。
- `secureJsonData`：加密存储（Grafana 数据库字段级加密/Secret 存储），**永不回传**。读取数据源时 API 只返回 `secureJsonFields` 布尔标记；只有保存时才写入，且只能覆盖、不能读回原值。
- Backend 通过 `DataSourceInstanceSettings.DecryptedSecureJSONData` 拿到解密值；Data Proxy 用它注入认证头。
- 常见误用：把 Token 放进 `jsonData`（任何能读数据源配置的人可见，也出现在网络响应）；在日志中打印解密后的 settings 或 `http.Header`；把 Secret 放进 Panel——Panel 插件没有安全存储通道，生产密钥不能进浏览器代码。

### 4.6 Go SDK：实例管理、`QueryData`、`CheckHealth`、`CallResource`

Backend 是独立子进程，与 Grafana 服务端通过 gRPC 通信，由 Grafana 按需启动、随配置更新重建。要点：

- **实例管理**：`NewInstanceFunc` 为每个数据源实例（每个 Organization 的每台数据源）构造一次状态（HTTP Client 连接池、缓存句柄），`Dispose` 负责清理。不要在实例构造里做耗时网络调用；实例会被并发访问，共享状态必须加锁。
- **`CheckHealth`**：Save & test 与后台健康检查都走它；返回 ok/error 加可行动的 message，错误信息不含 Secret。
- **`QueryData(ctx, req)`**：`req.PluginContext` 含 OrgID、User、解密后的数据源设置；`req.Queries` 含 `RefID`、`QueryType`、Model JSON；响应按 `RefID` 返回 Frame 或错误。错误用 `backend.DataSourceError` 标注来源（见 4.7）。
- **`CallResource`**：暴露自定义 HTTP 路由 `/api/plugins/{pluginId}/resources/**`，用于 ConfigEditor 动态选项、文件下载等；通过 `sender` 回写响应。
- **自身指标与日志**：SDK 提供 prometheus registry，插件进程的 `/metrics` 被 Grafana 定期抓取并合并进 Grafana 自身 `/metrics`（`grafana_plugin_` 前缀，以锁定版本为准）；日志用 `backend.Logger`，不打 Secret。

### 4.7 Alerting 兼容、缓存、超时、取消、并发与错误语义

- **Alerting 兼容**：Grafana-managed 告警规则由 Grafana 服务端按 evaluation interval 调度评估，必须能在服务端调用数据源的 `QueryData`。因此**自研数据源要参与 Grafana Alerting，通常需要 Backend `QueryData`**，前端-only 数据源无法进入告警。规则状态是 Normal/Pending/Alerting/Recovering，另有 No Data/Error 健康：空 Frame 产生 No Data，下游错误产生 Error 健康——两者与 Alerting 状态是两个维度，处置策略不同。
- **缓存**：`backend.DataSourceCache`（Grafana 缓存后端，默认内存、可配 Redis）只缓存无用户差异、可容忍短暂过期的数据（如健康参数），带 TTL；用户级数据不能共享缓存。
- **超时**：Grafana 数据源查询超时默认 30 秒（`datasource_timeout` 可调）；插件 HTTP Client 还要设置更紧的 deadline，否则下游卡死时查询会先耗尽上层超时。
- **取消**：`ctx` 取消（用户取消、超时、并发上限）必须传播到下游请求并终止工作，不能继续打满下游。
- **并发**：Grafana 会并发下发多条查询；实例必须并发安全，`QueryData` 内的临时状态不要写回实例。
- **错误语义**：`ErrorSourcePlugin`（插件 bug/配置错）与 `ErrorSourceDownstream`（目标系统故障）要分开标注，前端展示与告警健康依赖它；错误文本要可行动，但不得含凭据。

### 4.8 App 插件：App Page、导航、Scenes、UI Extension 与内置资源

App（`type: "app"`）用 `plugin.json` 的 `includes` 声明：自定义页面（`page`，路由 `/a/{pluginId}/{path}`）、随插件安装的 Dashboard（`dashboard`）、捆绑的 Panel/Data source（`panel`/`datasource`）。导航入口通过 `configureAppNavigation` 或 UI Extensions 挂到既有页面的扩展点（以锁定版本 API 为准）。`@grafana/scenes` 用于在 App 页面里嵌入真正的数据驱动面板（`SceneApp`/`EmbeddedScene`/`SceneQueryRunner` 查询既有数据源），而不是静态 HTML。常见误用：把 App 当权限边界（它不是 RBAC）；把所有逻辑堆进一个页面组件；在页面里绕开数据源直连 HTTP API，破坏统一查询通道。

### 4.9 测试与发布治理

- **测试**：单元（前端 jest + testing-library，后端 go test + httptest 模拟下游）；E2E（`@grafana/plugin-e2e` + Playwright 对着运行中的 Grafana 完整走"建数据源→查询→面板→App 页面"）。
- **兼容矩阵**：`plugin.json` 的 `dependencies.grafanaVersion` 声明支持范围，CI 按"Grafana 版本 × OS × 浏览器"矩阵回归；课堂锁定版本 13.2.0 与声明下限都要跑过。
- **签名**：`@grafana/sign-plugin` 生成签名与 `MANIFEST.txt`（逐文件 SHA256 + PGP 签名块）；Private 签名绑定 `rootUrls`；Grafana 默认拒绝未签名插件。真实签名前提：统一 Grafana Cloud 签名账户、`plugins:write` Access Policy Token、固定 `rootUrls`。
- **SBOM、许可与漏洞**：`npm audit`、`govulncheck`、许可证扫描并生成 SBOM 随包交付；商业交付尤其要核查依赖许可证。
- **发布边界**（本课验收必背）：

| 类型/渠道 | 适用范围 | 关键限制 |
|---|---|---|
| Private | 自己控制的 self-hosted Grafana | 免费签名，绑定 `rootUrls`；不进 Catalog、不能用于 Grafana Cloud，也不作为面向多客户的商业交付方式 |
| Community | 非商业、开放技术的公共插件 | 免费，评审进入 Catalog 后可供 Grafana Cloud 使用 |
| Commercial | 与商业产品/服务关联的公共插件 | 需要 Commercial Plugin Subscription，评审进入 Catalog 后可供 Cloud 使用；该订阅不等于 Grafana Enterprise 许可证 |
| Grafana / Enterprise | Grafana Labs 自有类别 | 只能由 Grafana Labs 签发 |
| Marketplace | 商业分发渠道 | 还需要 Marketplace Partner Agreement |

Grafana Cloud 只能安装 Catalog 中可用的插件，不能上传 Private、自定义或手工安装包。

- **灰度、回滚、升级与迁移**：自托管灰度 = 先在小范围实例安装验证再推广；回滚 = 保留旧版本包，恢复插件目录后重启并逐项验证；Grafana 升级前必须跑兼容回归；停用插件会使引用它的面板/告警进入错误状态，删除数据源前先导出关联清单；Query Model 变更要做版本化兼容读取。

## 五、逐步实操

> 以下步骤依赖 `platform-lgtm/` 环境与插件开发叠加层 `compose.plugin-dev.yaml` 建成。Grafana 入口 `http://localhost:3001`（admin/admin），Prometheus 9090，库存服务 8081。每次切换场景控制器都会写 Grafana Annotation。工程全部位于 `extensions/` 下。

### 第一天实操：Data source 插件与 Go Backend

**步骤 1：确认基线环境与库存健康 API 契约**

**操作**

```bash
cd /Users/shawn/workspace/可观测培训
bash platform-lgtm/scripts/start.sh
bash platform-lgtm/scripts/verify-live-data.sh
bash platform-lgtm/scripts/scenario baseline
curl -sS http://localhost:8081/health
curl -sS http://localhost:8081/admin/chaos
curl -sS http://localhost:8081/api/stock/BOOK-001
```

**预期结果**

- `/health` 返回 `{"status":"健康","service":"库存服务"}`。
- `/admin/chaos` 返回 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`——健康基线失败率 0%，错误只通过 `error-inventory` 场景制造。
- `/api/stock/BOOK-001` 返回 `available` 与 `quantity`（带 20—80ms 延迟）。
- 实施契约：`/admin/chaos` 与 `/api/stock/{sku}` 增加 `X-API-Token` 课堂令牌校验（令牌写入 `.env.training`），使本课 Secret 实践真实可信。

**看不到时怎么办**

- `verify-live-data.sh` 有失败项：按脚本输出逐项查容器日志，不带着坏环境写插件。
- chaos 数值不是 0.0/20/80：有人在做场景实验，执行 `scenario baseline` 再查。
- 令牌校验未实施：对照实施契约检查库存服务环境变量与中间件，本课后续步骤依赖它。

**步骤 2：生成 Data source 工程并接入开发叠加层**

**操作**

```bash
cd /Users/shawn/workspace/可观测培训/extensions
npx @grafana/create-plugin@latest grafana-inventory-datasource \
  --pluginType datasource --hasBackend --orgName training --pluginName "库存健康"
```

阅读生成结构：`plugin.json`（`type: "datasource"`、`backend: true`、`executable`）、`src/components/ConfigEditor.tsx`、`src/components/QueryEditor.tsx`、`src/types.ts`、`pkg/main.go` 与 `pkg/plugin/*.go`。确认 `compose.plugin-dev.yaml` 将该目录挂载进 Grafana 插件目录并允许未签名加载，然后启动叠加层：

```bash
docker compose -f platform-lgtm/compose.yaml -f platform-lgtm/compose.plugin-dev.yaml up -d grafana
```

**预期结果**

- 插件出现在 Administration → Plugins 列表，标记为开发/未签名（仅叠加层允许）。
- `pkg/` 下能看到 `datasource.Manage` 骨架与 mage 构建脚本。

**看不到时怎么办**

- 列表里没有插件：Grafana 重启后才扫描插件目录；检查 `GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS` 是否含插件 ID、挂载路径是否正确。
- 脚手架参数报错：以锁定版本 CLI 的 `--help` 为准，不要照抄网上旧参数。

**步骤 3：实现 Config Editor（`jsonData` 与 `secureJsonData`）**

**操作**

修改 `ConfigEditor.tsx`：URL 输入写 `options.jsonData.url`；API Token 输入写 `options.secureJsonData.apiToken`（使用 `@grafana/ui` 的 `SecretFormField`）；`onChange` 只更新对应字段，不改动其他字段。

**预期结果**

- 保存后重新打开数据源：URL 可见，Token 输入框显示"已设置"占位而非明文。
- 浏览器 DevTools Network 中，读取数据源配置的响应只有 `jsonData`（无 Token）与 `secureJsonFields: {apiToken: true}`。

**看不到时怎么办**

- Token 出现在响应里：说明写进了 `jsonData`，立即改正——`secureJsonData` 读回永远为空是预期行为，不是 bug。
- `SecretFormField` 找不到：以锁定版本 `@grafana/ui` 的导出为准。
- 不要在 Config Editor 里为了"方便调试"打印 options。

**步骤 4：实现 Query Editor 与 Query Model**

**操作**

`types.ts` 定义 `InventoryQuery { refId: string; queryType: 'health' | 'chaos' | 'stock'; skus: string[] }`；`QueryEditor.tsx` 提供查询类型下拉，`stock` 类型显示 SKU 输入框；每次变更调用 `onChange({ ...query, queryType, skus })`。

**预期结果**

- 面板 JSON 中每条查询持久化为 `{refId, queryType, skus}`；`refId` 由 Grafana 生成。
- 切换查询类型时旧字段保留（例如 `skus` 留在 JSON 里但不被 health 使用），为兼容存量面板做准备。

**看不到时怎么办**

- 变更不生效：`onChange` 必须返回新对象，不能就地修改后不调用。
- 保存后 diff 出现大量无关变动：说明把 UI 状态写进了 Query Model，拆出去。
- 不要用 `refId` 当业务键；业务字段（SKU）必须是显式字段。

**步骤 5：实现 Go Backend 核心**

**操作**

在 `pkg/` 中实现（讲师提供骨架，学员补齐）：

1. `NewInstanceFunc`：构造带 `Timeout` 的 `http.Client` 与缓存句柄；`Dispose` 释放。
2. `CheckHealth`：`GET {url}/health`，2xx 返回 ok，否则 error 带状态码（不含 Token）。
3. `QueryData`：解析 Model 后按 `queryType` 请求 `/health`、`/admin/chaos`、`/api/stock/{sku}`（带 `X-API-Token` 头），把结果转成时间序列 Frame（time + 数值字段，labels 含 `sku`、`service`）；错误用 `backend.DataSourceError` + `ErrorSourceDownstream`；`ctx` 传入请求。
4. 缓存：health/chaos 用 `backend.DataSourceCache`（TTL 10 秒），stock 不缓存。
5. 指标：注册 `query_duration_seconds`、`query_errors_total` 并打点。

**预期结果**

- `cd pkg && go test ./...` 通过（测试用 `httptest` 模拟库存服务）。
- `mage -v` 构建出 `dist/gpx_grafana-inventory-datasource`。

**看不到时怎么办**

- 编译错误：先 `gofmt` 与 `go vet`；SDK API 以锁定版本模块文档为准。
- 测试 hang：检查是否真的在 select `ctx.Done()`。
- 日志里出现认证头：立即从日志语句中移除——这是步骤 9 的验收项。

**步骤 6：在 Explore 中实时查询验证**

**操作**

Grafana → Connections → Data sources → 新增"库存健康"：URL 填 `http://inventory:8081`（容器网络名，不是 localhost），UID 设为 `inventory`，Token 填课堂令牌，Save & test。随后在 Explore 分别执行三种查询；再切场景观察变化：

```bash
bash platform-lgtm/scripts/scenario error-inventory
bash platform-lgtm/scripts/scenario slow-inventory
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- Save & test 成功；health 查询值为 1，chaos 查询的 `failure_rate` 随场景 0 → 0.25 → 0 变化，stock 的 `quantity` 每笔刷新都变化。
- 每次场景切换在 Grafana 出现 Annotation，可对齐变更与查询结果。

**看不到时怎么办**

- Save & test 失败：看 Grafana 日志中 `plugin.grafana-inventory-datasource` 前缀的插件日志；URL 用错 localhost 是最高频原因。
- 查询报错：根据错误的 ErrorSource 区分"配置错"（Plugin）还是"下游故障"（Downstream），不要一律重试。

**步骤 7：在 Dashboard 与变量中使用**

**操作**

新建 Dashboard：先建变量（类型为数据源查询，数据源选"库存健康"，queryType=skus，多选），再建面板，stock 查询的 SKU 引用 `$skus`；保存并切换变量值，观察面板刷新。

**预期结果**

- 变量下拉出现 SKU 选项；面板随变量切换更新；Dashboard JSON 里持久化了变量查询。
- 多值变量展开为并发查询，后端仍稳定返回（并发安全验证）。

**看不到时怎么办**

- 变量无选项：查看插件日志确认收到变量请求；变量查询同样走 `QueryData`，后端要处理空/异常 Model。
- 变量选项过多：控制 SKU 集合规模，高基数集合不适合全量下拉——这是治理点，不是功能缺失。

**步骤 8：接入 Grafana Alerting**

**操作**

Alerting → Alert rules → 新建规则：查询 A 用"库存健康" chaos 查询，条件 `last() > 0`，评估 1 分钟、持续 1 分钟，通知到第 8 课的 Webhook/Mailpit。然后依次执行：

```bash
bash platform-lgtm/scripts/scenario error-inventory   # 观察 Pending → Alerting
bash platform-lgtm/scripts/scenario baseline          # 观察 Recovering → Normal
bash platform-lgtm/scripts/scenario dependency-down   # 观察规则健康 Error
bash platform-lgtm/scripts/scenario baseline
```

**预期结果**

- 状态机完整走一遍：Alerting 状态与 No Data/Error 健康是两个维度，分别可见。
- 空 Frame 表现为 No Data；库存服务不可达表现为 Error 健康（可按规则配置是否因此告警）。
- 恢复 baseline 后规则回到 Normal。

**看不到时怎么办**

- 规则报"数据源不支持"：说明用了前端-only 实现——本课 Backend `QueryData` 是 Alerting 的前提。
- 只看到 No Data 不见 Error：区分"查询返回空"与"查询失败"，两者处置策略不同。
- 不要把 Error 健康自动等同已发通知；按第 8 课的通知链路核对。

**步骤 9：凭据防护验收**

**操作**

三处检查：

1. 浏览器 DevTools Network：读取数据源配置的响应中只有 `secureJsonFields`，无 Token 明文。
2. `docker compose -f platform-lgtm/compose.yaml logs grafana | grep -i -E 'token|api-token'`：无命中。
3. 发送 `/api/ds/query` 时检查请求体：不含 Token（它只在服务端注入）。
4. 制造一次查询失败，确认错误信息不包含凭据。

**预期结果**

四处检查均无 Token 明文；错误信息只有状态码与路径。

**看不到时怎么办**

- 命中检查 2：定位打印解密后 settings 或 `http.Header` 的日志语句并删除。
- 检查 3 里"看不到"是正确结果；要有主动取证，而不是"我没截到图所以安全"。

### 第二天实操：App 插件、测试、签名与发布治理

**步骤 10：生成 App 工程并接入叠加层**

**操作**

```bash
cd /Users/shawn/workspace/可观测培训/extensions
npx @grafana/create-plugin@latest grafana-ops-app --pluginType app --orgName training --pluginName "业务运维入口"
```

将新目录加入 `compose.plugin-dev.yaml` 的挂载与未签名白名单，重启 Grafana。

**预期结果**

- Plugins 列表出现类型为 App 的"业务运维入口"。
- 工程含页面注册、路由与导航骨架。

**看不到时怎么办**

- 与步骤 2 相同的排查顺序：挂载路径、白名单、重启扫描。
- App 的价值依赖捆绑资源，先继续下一步，页面为空不等于工程失败。

**步骤 11：App Page、导航与 Scenes 服务概览**

**操作**

1. `plugin.json` 的 `includes` 注册三个 `page`：服务概览 `/a/grafana-ops-app/overview`、事件中心 `/a/grafana-ops-app/incidents`、Runbook `/a/grafana-ops-app/runbook`（role: Viewer）。
2. `module.ts` 用 AppPlugin 注册页面组件；`configureAppNavigation` 增加"业务运维"导航项。
3. 服务概览页用 `@grafana/scenes`：`SceneApp` + `EmbeddedScene` + `SceneQueryRunner` 查询 Prometheus（uid: `prometheus`）：请求速率、5xx 比例、P95。

**预期结果**

- 侧边导航出现"业务运维"入口；服务概览显示实时曲线；切 `burst` 时曲线同步变化。

**看不到时怎么办**

- 页面 404：核对 `includes` 的 path 与路由注册是否一致。
- Scene 无数据：先用 Explore 对 Prometheus 验证同一查询，再检查 QueryRunner 的 datasource UID。
- 导航不出现：检查 `configureAppNavigation` 的注册时机与返回。

**步骤 12：UI Extension、事件入口与内置资源**

**操作**

1. 通过 UI Extensions 给 Dashboard 面板菜单注册"查看 Runbook"入口（跳转 App 页）。
2. 事件中心页读取 `/api/annotations` 展示最近场景切换记录，并链接运行中告警。
3. Runbook 页渲染随包 Markdown（止损、升级、恢复、复盘入口，链接第 8 课 Runbook）。
4. `plugin.json` 的 `includes` 增加：`dashboard`（服务概览骨架）、`panel`（捆绑第 9 课 `grafana-ops-panel`）、`datasource`（捆绑"库存健康"）。

**预期结果**

- 安装 App 即获得内置 Dashboard/Panel/Data source 三个资源。
- 面板菜单出现"查看 Runbook"；事件中心能看到自己切场景产生的 Annotation。

**看不到时怎么办**

- 扩展点不生效：核对锁定版本的扩展点 ID 与注册方式。
- Annotation 为空：检查场景控制器写入 Annotation 的功能是否开启。
- 内置 dashboard 不出现：核对 `includes` 路径与打包后的相对路径。

**步骤 13：单元测试（前端与 Go）**

**操作**

- 前端：ConfigEditor/QueryEditor 渲染与 `onChange` 序列化（`@testing-library/react` + `@grafana/data`）。
- 后端：`httptest` 模拟 `/health`、`/admin/chaos`、`/api/stock/{sku}`，覆盖 200、503、超时、ctx 取消、ErrorSource 映射、缓存命中；断言出站请求携带 `X-API-Token`。
- 执行 `npm test` 与 `cd pkg && go test ./...`。

**预期结果**

- 全部通过；取消测试证明 ctx 传播后下游请求被终止。
- 测试断言了 Secret 只出现在服务端出站请求里——这是可运行的证据，不是口头承诺。

**看不到时怎么办**

- 后端测试 hang：检查 ctx select 与 http client deadline。
- 覆盖率低：先补错误路径（503/超时/取消），再谈分支数量。

**步骤 14：E2E 与兼容矩阵**

**操作**

用 `@grafana/plugin-e2e`（Playwright）连接 `http://localhost:3001`：登录 → 建数据源 → Save & test → Explore 查询 → 建面板 → App 页面可达 → 断言响应体不含 Token。整理兼容矩阵表（Grafana 版本 × OS × 浏览器），本地至少跑锁定版本 13.2.0 与 `plugin.json` 声明的下限版本；结果写入 `compat-matrix.md`。

**预期结果**

- E2E 全部通过；矩阵表如实记录通过/失败项。
- 声明下限不通过时，要么修复要么收窄 `dependencies.grafanaVersion` 声明。

**看不到时怎么办**

- E2E 找不到插件：未签名加载只在叠加层生效，E2E 必须连叠加层环境。
- 断言"响应不含 Token"是取证步骤，失败说明凭据防线被破坏，立即回到步骤 3。

**步骤 15：构建、签名与 `MANIFEST.txt`**

**操作**

在插件工程根目录执行：

```bash
npm run build && mage -v    # 产出 dist（含前端与后端可执行文件）
npx @grafana/sign-plugin --rootUrls http://localhost:3001
npx @grafana/sign-plugin verify
cat dist/MANIFEST.txt
```

真实 Private signing 需要：统一 Grafana Cloud 签名账户、`plugins:write` Access Policy Token（`export GRAFANA_ACCESS_POLICY_TOKEN=...`，旧版 CLI 为 `GRAFANA_API_KEY`，以锁定版本为准）、固定 `rootUrls`。

**预期结果**

- `MANIFEST.txt` 逐文件列出 SHA256，并含 PGP 签名块；Grafana 插件页显示已签名；verify 通过。
- 改动任何一个文件后 verify 失败——这就是 `MANIFEST.txt` 的意义。

**看不到时怎么办**

- 无账户/Token：按步骤 17 记录"签名条件不满足"，**不得跳过本步假装已签**。本课只承诺具备前提时做真实签名。
- rootUrls 变更后签名失效：Private 签名绑定 rootUrls，改地址需重新签名。
- 参数不一致：以锁定版本 CLI `--help` 为准。

**步骤 16：SBOM、依赖许可与漏洞检查**

**操作**

```bash
npm audit
cd pkg && govulncheck ./...
npx license-checker --summary    # 或使用等效的锁定工具
```

生成 SBOM（CycloneDX/SPDX 工具，前端与 Go 模块各一份），汇总"依赖/版本/许可证/漏洞/处置"表随包交付。

**预期结果**

- 无高危且可达的漏洞；许可证清单与发布类别匹配（Commercial 交付不得捆绑传染性许可证——最终以法务意见为准）；SBOM 随包交付。

**看不到时怎么办**

- audit 有告警：先确认是否 dev-only 与可达性，再决定升级或封存，不要静默忽略。
- 不要为"通过"删除第三方 LICENSE 文件；后端二进制依赖（Go 模块）也要扫描，不要只扫 npm。

**步骤 17：发布分类决策（使用 4.9 发布边界表）**

**操作**

为课堂两个插件写"发布决策卡"：目标环境（自托管/Cloud）、是否商业、代码开放程度、选择类别与理由，并回答"若要上 Grafana Cloud 需要什么改变"。课堂默认决策应为 **Private**：自己控制的 self-hosted Grafana、免费签名、绑定 `rootUrls`，不进 Catalog、不能用于 Grafana Cloud、不作为面向多客户的商业交付方式。

**预期结果**

- 决策卡逐条引用边界表原句；能解释 Commercial Plugin Subscription 与 Grafana Enterprise 许可证的区别；能解释"Cloud 只能安装 Catalog 插件"的含义。

**看不到时怎么办**

- 分类拿不准：回到边界表逐行对照，不要凭感觉"选了个高级的"。
- 决策卡是流程产物；即使不真实签名，也必须完成决策。

**步骤 18：升级回归、回滚与停用/数据迁移**

**操作**

1. 灰度：备份当前 dist 为 `dist-v1`，装新版本，验收通过后记录。
2. 回滚：停 Grafana → 用 `dist-v1` 替换插件目录 → 启动 → 逐项验证（插件加载、Save & test、面板渲染、告警规则健康、App 页面）。
3. Grafana 升级回归：按锁定版本升级路径执行后，重跑 E2E 与签名 verify，形成升级回归报告。
4. 停用：Administration → Plugins 停用 App，观察引用它的面板/告警表现，再重新启用。
5. 数据迁移：把 Query Model 字段 `skus` 改名为 `sku_list`，后端兼容读取两种字段，验证旧面板仍可查询。

**预期结果**

- 回滚后一切恢复；升级回归报告含"通过项/失败项/处理"；停用-启用行为可解释；旧查询模型兼容读取通过。

**看不到时怎么办**

- 回滚后告警异常：检查规则健康状态与插件版本匹配，必要时重跑步骤 8 的状态机。
- 升级后签名失效：重新 verify 并按需重签。
- 删除数据源时 Grafana 会提示关联面板/告警：先导出关联清单，再执行删除。

## 六、独立练习

1. 给"库存健康"数据源新增 queryType=summary（把 health 与 chaos 合成一条 Frame），并保持旧面板兼容。
2. 让 CheckHealth 在库存服务返回 503 时给出可行动的 message（不含 Secret）。
3. 用 httptest 写一个测试，证明 ctx 取消后不再有新的出站请求。
4. 在 App 服务概览里新增"stock 查询延迟"面板（Scenes），用 `burst` 验证。
5. 在兼容矩阵里补一行"Windows + Firefox"的执行计划（不要求本机运行）。
6. 为一家要把插件卖给三个外部客户的软件公司写发布决策卡，说明为什么 Private 不合适。
7. 写回滚演练脚本草案：列出回滚步骤、检查点与恢复后必须验证的 5 个事实。
8. 说明停用 App 插件后，第 9 课 Panel 与第 12 课数据源是否仍可用，为什么。

## 七、参考答案

1. 后端按 `queryType` 分支处理；前端 Query Editor 增加选项；旧面板只带旧字段时后端用默认值补齐——兼容读取的关键是不因缺字段而报错。
2. message 形如"库存服务 /health 返回 503，请检查 inventory 容器与场景状态"；不要拼入 Token 或完整响应体。
3. 测试里用带 cancel 的 ctx，在下游 httptest 服务器阻塞时 cancel，断言请求被终止且不再发起新请求。
4. SceneQueryRunner 查询请求耗时 Histogram 的分位数（`histogram_quantile(0.95, sum by (le) (rate(..._bucket[1m])))`）或 sum/count 之比；`burst` 下曲线应明显上升。
5. 矩阵行写清：Grafana 版本、OS、浏览器版本、执行方式（远程/CI）、预期与风险；课程不要求当场在 Windows 实机跑。
6. 面向多客户商业交付不属于 Private（Private 绑定自己的 rootUrls，不是商业分发渠道）；应评估 Commercial + Catalog 或 Marketplace 路径，并补上订阅/伙伴协议与支持义务。
7. 草案至少包含：备份当前版本、停止 Grafana、替换插件目录、启动、验证"插件加载、Save & test、面板渲染、告警健康、App 页面"五项、回滚时长记录、失败时的升级路径。
8. 可继续用：Panel 与数据源是独立插件，App 的停用只影响 App 自身页面与导航入口；但通过 App `includes` 捆绑安装的资源取决于卸载方式，需按实际安装方式验证。

## 八、过关清单

- [ ] 我能说清 Config Editor、Query Editor、Query Model 与 DataFrame 的持久化边界。
- [ ] 我能按选择标准为需求选择 Data Proxy 或 Go Backend，并解释理由。
- [ ] 我能证明 Token 不出现在浏览器网络响应、Grafana 日志与错误信息中。
- [ ] 我的 `CheckHealth`、`QueryData`、`CallResource` 均通过 go test（含 httptest）。
- [ ] 数据源在 Dashboard、Explore、变量、Alerting 四种方式下都可用。
- [ ] 我观察过 Alerting 状态与 No Data/Error 健康的区别（error-inventory / dependency-down）。
- [ ] App 含服务概览、事件入口、Runbook，并捆绑内置 Panel/Data source/Dashboard。
- [ ] 单元与 E2E 测试通过；兼容矩阵如实记录锁定版本与下限版本。
- [ ] 我理解签名与 `MANIFEST.txt`；具备前提时完成真实 Private signing 并 verify 通过，不具备时如实记录条件缺口。
- [ ] 我完成了发布分类决策卡，能背诵发布边界表。
- [ ] 我完成过升级回归报告与回滚演示，回滚后五项验证全部通过。
- [ ] 我说明了插件停用与 Query Model 迁移对存量资源的影响。

## 九、恢复基线

课程结束前，先恢复业务场景，再处理插件环境：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

插件侧清理：

1. 清理 E2E 产生的测试资源（统一 `e2e-` 前缀的数据源、面板、告警规则），保留手工完成的工程代码与文档。
2. 卸载临时 Token 环境变量（`unset GRAFANA_ACCESS_POLICY_TOKEN` 等），不把凭据写进仓库或 shell 配置。
3. 未签名插件开关只存在于 `compose.plugin-dev.yaml`；确认默认 Compose 配置不含它。
4. 开发叠加层仅在当天结束、需要释放资源时停止；`extensions/` 工程与 Grafana 数据卷必须保留。
5. 不要执行带 `-v` 的删除命令，不要删除历史 Annotation 与告警记录。

## 十、延伸阅读

- [Grafana 三类插件与使用边界](https://grafana.com/developers/plugin-tools/key-concepts/plugin-types-usage)
- [Grafana Backend 插件系统](https://grafana.com/developers/plugin-tools/key-concepts/backend-plugins)
- [Grafana 插件签名](https://grafana.com/developers/plugin-tools/publish-a-plugin/sign-a-plugin)
- [Grafana 插件政策与发布分类](https://grafana.com/legal/plugins/)
- [Grafana Cloud 插件限制](https://grafana.com/docs/grafana-cloud/learn-and-build/get-started/learn/find-and-use-plugins/)
- [create-plugin 脚手架与开发环境](https://grafana.com/developers/plugin-tools/get-started/set-up-development-environment)
- [@grafana/plugin-e2e](https://github.com/grafana/plugin-tools/tree/main/packages/plugin-e2e)
- [grafana-plugin-sdk-go](https://github.com/grafana/grafana-plugin-sdk-go)
- [@grafana/scenes](https://github.com/grafana/scenes)
- 课程规划与实施契约：`docs/14-Grafana可观测全栈培训课程规划.md`

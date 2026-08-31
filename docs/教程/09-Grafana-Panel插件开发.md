# 第 9 课：Grafana Panel 插件开发

> 本课解决的问题：Grafana 自带的几十种面板都画不出"错误预算燃烧率"这个业务概念时，怎样写一个自己的 Panel——它不连接数据源、不藏密钥，只接收 Grafana 传来的实时 DataFrame，验证输入、计算状态并渲染。
>
> 环境状态：本课实操使用课程规划定义的 `platform-lgtm/` 环境（已建成）与开发叠加层 `compose.plugin-dev.yaml`（已落地）。插件源码工程 `extensions/grafana-ops-panel/` 由本课步骤 1 现场脚手架生成，仓库只提供空目录占位与中文 README。未签名插件开关只允许存在于 `platform-lgtm/compose.plugin-dev.yaml` 开发叠加层，绝不进入默认 `compose.yaml`。理论部分现在就可以学。

## 一、学习目标

完成本课后，你应当能够：

1. 说清 Panel、Data source、App 三类插件的选择边界，以及 Backend 为什么不是第四种插件类型。
2. 解释一个 Panel 插件由哪些文件构成，`plugin.json` 与 `src/module.ts` 各自负责什么。
3. 说明 Grafana DataFrame 的结构，以及"刷新更新"与"流式更新"的区别。
4. 使用 `@grafana/create-plugin` 脚手架生成 Panel 工程，并在开发叠加层中加载未签名插件。
5. 从 `PanelProps` 按 refId 和字段名读取 DataFrame，不依赖数组顺序，实现正常、预警、严重、无数据、查询错误五种状态。
6. 用 `baseline`、`burst`、`error-inventory`、`no-traffic` 四个场景证明面板随实时流量变化。
7. 编写覆盖空 Frame、NaN、多个 Frame 与阈值边界的单元测试，并用 Playwright 验证插件加载、编辑选项和实时渲染。
8. 说清签名、依赖许可与生产发布清单，确认未签名开关只存在于开发叠加层。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论（四） | 50 分钟 |
| 脚手架与开发叠加层（步骤 1—2） | 40 分钟 |
| 输入契约与读取 DataFrame（步骤 3—4） | 70 分钟 |
| 五种状态与 Panel Options（步骤 5—6） | 70 分钟 |
| 场景切换验证（步骤 7） | 50 分钟 |
| 单元测试与端到端测试（步骤 8—9） | 80 分钟 |
| 构建、签名与发布清单（步骤 10） | 40 分钟 |
| 独立练习与复盘（六—七） | 40 分钟 |
| 合计 | 约 6.5～7.5 小时 |

## 三、前置知识

- 具备**基本**的 JavaScript/TypeScript 阅读能力：能看懂函数、类型、导入导出和简单的 React 函数组件；**不要求熟练编写**。
- 会使用 `npm`（`install`、`run`、`test`）；`node -v` 需为 20 及以上。
- 已理解第 3 课的 SLI、SLO、错误预算与燃烧率概念，会写本课用到的基础 PromQL。
- 能登录课堂 Grafana（`http://localhost:3001`，`admin`/`admin`），知道三个数据源 UID 为 `prometheus`、`loki`、`tempo`。
- 已按第 1 课学会使用 `platform-lgtm/scripts/scenario` 与 `verify-live-data.sh`。

## 四、必要理论

### 4.1 三类插件与选择边界

| 插件类型 | 解决什么问题 | 典型场景 | 能否保存 Secret |
|---|---|---|---|
| Panel | 新的**可视化**方式 | 错误预算面板、自研拓扑图 | 不能 |
| Data source | 连接**新的数据后端** | 自研 API、旧监控系统 | 能（`secureJsonData`） |
| App | 完整**工作流和页面** | 业务运维入口、一键巡检 | 能 |

Panel 只负责"把 Grafana 已经查到的数据画出来"：Dashboard 上的查询由 Grafana 执行，结果以 DataFrame 交给 Panel。Panel **不能直接写死 Prometheus URL 自己去拉数据**——那会绕过数据源治理、撞上浏览器 CORS，也无法复用 Dashboard 的时间范围和变量。本课面板的所有输入都来自 Dashboard 查询。

### 4.2 Backend 不是第四种插件类型

Data source/App 可以携带一个可选的 Go 后端组件，但它不是独立插件类型：

| 事实 | 说明 |
|---|---|
| 启动方式 | Grafana 把 Backend 作为**独立子进程**启动 |
| 通信方式 | 通过 gRPC 与 Grafana 主进程通信 |
| 是否需要前端 | 仍然需要前端组件（查询编辑器、配置页等） |
| 典型职责 | 访问第三方系统、安全保存 Secret、流式数据 |

为什么需要它：浏览器不能安全地持有第三方系统的 Token，也不能直接访问内网地址。Backend 运行在 Grafana 服务器侧，可以安全使用配置与环境变量。

### 4.3 一个 Panel 插件的最小结构

```text
extensions/grafana-ops-panel/
├── src/
│   ├── plugin.json        # 元数据：id、type、name、兼容范围
│   ├── module.ts          # 入口：创建 PanelPlugin 并注册选项
│   ├── components/        # React 面板组件
│   └── types.ts           # Options 与状态类型
├── package.json           # 脚本与依赖（@grafana/*）
├── jest.config.js         # 单元测试
├── playwright.config.ts   # 端到端测试
└── docker-compose.yaml    # 脚手架自带的开发 Grafana（默认 3000 端口）
```

关键点：

- `plugin.json` 的 `id` 形如 `training-grafana-ops-panel`，`type` 为 `panel`；`dependencies.grafanaDependency` 声明最低兼容版本（本课与课程锁定版本 13.2.0 对齐）。
- `module.ts` 导出 `PanelPlugin` 实例；`setPanelOptions` 注册的选项会持久化进 Dashboard JSON。
- 组件用 React + TypeScript 编写；依赖来自 Grafana Packages：`@grafana/data`（数据模型与 API）、`@grafana/ui`（组件库）、`@grafana/runtime`、`@grafana/schema`。用到的 API 必须存在于声明的兼容范围内——这就是版本兼容测试的由来。

### 4.4 Grafana DataFrame 数据模型

Grafana 把所有查询结果统一成 DataFrame：

| 概念 | 含义 | 本课例子 |
|---|---|---|
| DataFrame | 一张表，一次查询的结果 | 一个燃烧率查询的结果 |
| Field | 一列：名称、类型、数值数组 | `Time`、`Value` |
| Value | 单元格里的值 | `12.3`、`NaN`、`null` |
| Labels / refId | 每列的元信息 / 来源查询 | `refId: "B"` |

一个查询可能返回多个 DataFrame；Panel 收到的是 `data.frames`（`data.series` 是别名）。本课面板的输入是**四个查询 → 四个 DataFrame**。三种"没有数据"要分清：查询返回空 → `data.frames` 为空数组（No Data）；查询失败/超时 → `data.error` 非空（查询错误）；数值本身是 `NaN`（如 Prometheus 的 0/0）→ 数值无效。三者都不是"健康"。

### 4.5 "刷新更新"不是"流式更新"

普通 Prometheus 面板按 Dashboard 刷新周期（如 5 秒）重新查询，每次得到**一个新的 DataFrame**，这叫**刷新更新**。只有使用 Grafana Live / Streaming API 持续推送数据的情况才叫**流式更新**。不要把手里的"面板每 5 秒刷新一次"说成流式。本课面板是刷新更新。

### 4.6 Panel Options、Field Config、Theme、可访问性与响应式

- Panel Options：插件在 `setPanelOptions` 里声明的自有选项（阈值、Runbook URL 等），随 Dashboard 持久化。
- Field Config：Grafana 内置的字段级配置（单位、显示名、阈值）。面板应尊重 `field.config` 与 `field.state`，不要重新发明单位换算。
- Theme：用 `useTheme2()` 取色，深浅色主题都要可读。
- 可访问性：颜色不能是唯一的状态载体，状态必须同时有文字/图标，并保持足够对比度。
- 响应式：`PanelProps` 提供 `width`/`height`，窄面板下应简化布局而不是溢出。

### 4.7 Data proxy 与 Secret 存储

| 插件类型 | 访问第三方 HTTP API 的方式 | 能保存 Secret 吗 |
|---|---|---|
| Panel | 不能通过 Grafana 代理，只能接收 DataFrame | **不能。Panel 没有安全的 Secret 存储通道** |
| Data source / App | 在 `plugin.json` 声明 `routes`，经 Grafana Data Proxy 转发 | 能。`jsonData` 存明文配置，`secureJsonData` 存 Secret |

`secureJsonData` 只保存在 Grafana 服务器侧，浏览器拿不到明文，保存后配置页只显示"已配置"占位符。为什么浏览器不能存 Secret：前端代码和网络请求对用户可见，任何写进浏览器代码的密钥都等于公开。结论很硬：**Panel/浏览器代码不能持有生产密钥**；需要 Secret 的集成请做 Data source 插件（见 4.9）。

### 4.8 测试、签名、打包、发布与回滚

- 单元测试（Jest）覆盖状态计算等**纯函数**；端到端测试（Playwright）覆盖加载、编辑与渲染。
- 签名：Grafana 默认拒绝加载未签名插件。签名需要 Grafana Cloud 签名账户与 API key；课堂只在开发叠加层允许指定的未签名插件（步骤 2），真实签名与 `MANIFEST.txt` 在两天深化课完成。
- 打包：`npm run build` 产出 `dist/`，其中 `plugin.json`、`module.js`、`README.md`、`CHANGELOG.md` 齐全。
- 发布前检查：依赖许可、漏洞（`npm audit`）、兼容范围、SBOM。
- 回滚：保留旧版本 zip；生产环境替换插件目录即可回退，Grafana 侧可禁用插件。灰度与升级兼容在深化课展开。

### 4.9 参考演示：Data source 与 App（跟随讲师理解，不要求当天独立完成）

以下内容由讲师演示，学员只需形成"插件全景"印象：

1. Data source 前端插件：通过 Grafana Data Proxy（`plugin.json` 的 `routes`）访问课堂"库存健康 API"，浏览器不出网，可附加认证头。
2. Go Backend：演示 `QueryData`（查询）、`CheckHealth`（健康检查）、`CallResource`（资源路由）、自身指标与 Streaming。
3. App 插件：用自定义页面、Scenes、UI Extension 和内置 Dashboard 组成"业务运维入口"。

## 五、逐步实操

> `platform-lgtm/` 环境已建成。`extensions/grafana-ops-panel/` 插件工程由步骤 1 现场脚手架生成（仓库已提供空目录占位）；在完成步骤 1 之前请只阅读并预测每一步的预期结果。

### 步骤 1：用 create-plugin 生成 Panel 工程并检查目录结构

**操作**

```bash
cd /Users/shawn/workspace/可观测培训
mkdir -p extensions
cd extensions
npx @grafana/create-plugin@latest
```

按提示填写：插件名 `grafana-ops-panel`、组织名 `training`、插件类型选 `panel`。生成后安装依赖并阅读结构：

```bash
cd grafana-ops-panel
npm install
ls -la
sed -n '1,80p' src/plugin.json
sed -n '1,60p' src/module.ts
grep -A 12 '"scripts"' package.json
```

**预期结果**

- 目录结构与 4.3 一致；`plugin.json` 中 `type` 为 `panel`，`id` 形如 `training-grafana-ops-panel`。
- `module.ts` 里能看到 `new PanelPlugin(...)` 和一个占位 React 组件。
- `package.json` 提供 `dev`、`build`、`test`、`e2e` 等脚本。
- 脚手架自带的 `docker-compose.yaml` 是独立开发 Grafana（默认 3000 端口）。课堂统一使用 3001 端口的课堂 Grafana 叠加层（下一步），不使用这个 3000 容器。

**看不到时怎么办**

- `npx` 卡住或版本过旧：用 `npx @grafana/create-plugin@latest` 强制拉最新版；断网环境使用讲师准备的 npm 缓存。
- 目录里没有 `src/plugin.json`：新版脚手架可能放在 `src/` 子目录，以实际生成为准。
- 脚本名与本文不一致：以当前脚手架版本的 `package.json` 为准，不要从旧教程复制脚本名。

### 步骤 2：把插件开发叠加层接入课堂 Grafana

**操作**

先阅读叠加层契约（实施后以实际文件为准）：

```bash
sed -n '1,60p' platform-lgtm/compose.plugin-dev.yaml
```

它只做两件事：把插件 `dist/` 挂载进 Grafana 插件目录；设置 `GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS: training-grafana-ops-panel` 并开启开发模式。确认默认 Compose **没有**该开关：

```bash
grep -n "GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS" platform-lgtm/compose.yaml \
  || echo "默认 compose 无未签名开关（正确）"
```

然后启动叠加层：

```bash
cd /Users/shawn/workspace/可观测培训/extensions/grafana-ops-panel
npm run watch   # 监视编译 dist/；若脚手架只有 dev 脚本，可每次改动后 npm run build
# 另开终端：
cd /Users/shawn/workspace/可观测培训
docker compose -f platform-lgtm/compose.yaml -f platform-lgtm/compose.plugin-dev.yaml up -d grafana
```

**预期结果**

- 第一条 `grep` 无匹配，第二条确认开关只在 `compose.plugin-dev.yaml` 且只列课堂插件 id。
- 浏览器打开 <http://localhost:3001>，新建 Dashboard → Add visualization，可视化列表中能搜到 `training-grafana-ops-panel`（当前是脚手架占位画面）。
- 修改组件源码保存后，`watch` 重新编译 `dist/`；刷新页面即可看到最新渲染。

**看不到时怎么办**

- 可视化列表搜不到：检查挂载路径与插件 id 是否一字不差（含连字符），以及 `GF_DEFAULT_APP_MODE` 开发模式是否开启；必要时重建 Grafana 容器。
- 面板显示"插件未签名"：说明叠加层没生效，确认启动命令同时带了两个 `-f` 文件。
- 端口 3001 被占：课堂 Grafana 是唯一入口；若曾启动脚手架自带的 3000 开发容器，先停掉它。
- **不要**把 `GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS` 加进默认 `compose.yaml` 来"图方便"——这是本课验收红线之一。

### 步骤 3：定义输入契约

**操作**

面板的输入不是任意数据，而是四个查询、四个 DataFrame 的固定契约：

| refId | 输入 | PromQL 要点 | 面板取值方式 |
|---|---|---|---|
| A | 当前燃烧率（1h 窗口） | 5xx 速率 / 总速率 / 0.001 | 按 refId 找 Frame，按字段名/类型找数值字段 |
| B | 短窗口燃烧率（5m 窗口） | 同上，窗口 `[5m]` | 同上 |
| C | 长窗口燃烧率（3h 窗口） | 同上，窗口 `[3h]` | 同上 |
| D | SLO 名称 | `vector(1)`，Legend 写 SLO 名 | 取 Frame 第一个字段的显示名 |

在 Dashboard 新建面板，Query tab 用 Prometheus 数据源依次填入（查询 A 示例）：

```promql
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout",status_code=~"5.."}[1h]))
/
sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1h]))
/ 0.001
```

把窗口分别换成 `[5m]`、`[3h]` 作为查询 B、C。除以 0.001 是因为课堂 SLO 为 99.9%，错误预算 = 0.1% = 0.001。查询 D 用 `vector(1)`，Legend 填 `结算可用性 SLO 99.9%`。

**预期结果**

- baseline 下三个燃烧率查询都返回接近 0 的曲线（0% 人工失败 → 燃烧率 0）。
- 面板代码（下一步）将按 refId 找 Frame、按字段名/类型找字段，绝不写 `series[0]`。
- 实时数据要点：Dashboard 时间范围只决定查询时间点，`[1h]`/`[3h]` 是查询自己的回看窗口，两者不是一回事。

**看不到时怎么办**

- 查询 B 在刚切换场景后数值很小：`rate[5m]` 是滑动窗口，注入错误后约 5 分钟才到稳态（窗口稀释，步骤 7 会用到）。
- 查询无结果：先在 Explore 单独执行同一条 PromQL，确认数据存在再回到面板。
- `no-traffic` 下分子分母都无数据：Prometheus 的 0/0 产生 NaN，面板必须把它识别为"无数据"，而不是 0。

### 步骤 4：从 PanelProps 读取 DataFrame

**操作**

在 `src/state.ts` 写状态纯函数，在 `src/components/OpsPanel.tsx` 写读取逻辑。核心骨架：

```ts
// state.ts —— 纯函数，可单元测试
export type PanelState = 'ok' | 'warning' | 'critical' | 'no-data' | 'error';

export interface BurnRateInput {
  current: number | null;  // refId A：当前燃烧率（1h）
  short: number | null;    // refId B：短窗口燃烧率（5m）
  long: number | null;     // refId C：长窗口燃烧率（3h）
  sloName: string | null;  // refId D：SLO 名称
}

export function computeState(
  input: BurnRateInput,
  t: { warn: number; critical: number }
): PanelState {
  const values = [input.current, input.short, input.long];
  if (values.some((v) => v === null || Number.isNaN(v))) {
    return 'no-data'; // NaN 不是 0，更不是健康
  }
  const max = Math.max(...(values as number[]));
  if (max >= t.critical) return 'critical';
  if (max >= t.warn) return 'warning';
  return 'ok';
}
```

```tsx
// OpsPanel.tsx —— 读取与渲染
import { DataFrame, FieldType } from '@grafana/data';

// 按字段名/类型找数值字段，绝不写 fields[1]
function readNumber(frame?: DataFrame): number | null {
  const field = frame?.fields.find((f) => f.name === 'Value')
    ?? frame?.fields.find((f) => f.type === FieldType.number && f.name !== 'Time');
  if (!field) return null;
  const v = field.values.get(field.values.length - 1); // 取最新一个点
  return typeof v === 'number' && !Number.isNaN(v) ? v : null;
}
```

在组件中：先判查询错误（`data.state === 'Error' || data.error`），再按 refId 建 Map 读取四个输入，SLO 名称取 Frame 第一个字段的显示名、为空时回退到 Panel Option，最后把输入交给 `computeState` 渲染。

**预期结果**

- baseline 下渲染绿色"正常"，附三个燃烧率数值（≈ 0）和 SLO 名称"结算可用性 SLO 99.9%"。
- 面板每 5 秒刷新一次（Dashboard 刷新周期），每次收到**新的 DataFrame**——这是刷新更新，不是流式。
- 在面板编辑器把查询 B 拖到 A 前面（改变顺序）后刷新，面板读数不变——证明没有依赖数组顺序。

**看不到时怎么办**

- 数值显示"无数据"：`frame.refId` 可能与查询字母不一致，用浏览器控制台打印 `data.frames.map((f) => f.refId)` 对照实际值。
- 字段名不是 `Value`：以当前 Grafana 版本的实际字段名为准，回退逻辑（按 `FieldType.number` 查找）应仍能工作。
- `data.state === 'Error'` 时不要渲染绿色：先显示"查询错误"，再去 Explore 排查查询本身。

### 步骤 5：实现五种状态

**操作**

按契约实现状态判定与渲染，状态、触发条件、渲染一一对应：

| 状态 | 触发条件 | 渲染（颜色 + 文字 + 图标） |
|---|---|---|
| 正常 ok | 三个窗口都有值且最大值 < 预警阈值 | 绿 + "正常" |
| 预警 warning | 最大值 ≥ 预警阈值且 < 严重阈值 | 黄 + "预警" |
| 严重 critical | 最大值 ≥ 严重阈值 | 红 + "严重" |
| 无数据 no-data | 空 Frame、字段缺失、全 null 或 NaN | 灰 + "无数据" |
| 查询错误 error | `data.error` 非空或 `data.state === 'Error'` | 深红 + "查询错误" + 错误摘要 |

使用 `useTheme2()` 取主题色；状态不只靠颜色表达，必须带文字；Runbook URL 渲染为链接按钮。**验收红线：无数据与查询错误绝不允许渲染成绿色"正常"。**

**预期结果**

- 实时验证"查询错误"：临时把查询 A 改成语法错误（如去掉右括号）保存 → 面板立即显示"查询错误"及错误摘要；改回后恢复"正常"。
- 实时验证"无数据"：切换到 `no-traffic` 场景 → 三个查询变成 NaN → 面板显示"无数据"，而不是 0 燃烧率的绿色"正常"。

**看不到时怎么办**

- 改了查询却仍显示旧状态：确认 Dashboard 自动刷新开启（5s）且查询已保存。
- 面板一直显示"无数据"：在 Explore 单独执行查询 A，区分"查询本身无数据"与"面板读取逻辑问题"。
- 状态颜色在深/浅主题下都读不清：回到 `useTheme2()` 的主题色，不要硬编码十六进制颜色。

### 步骤 6：增加 Panel Options（阈值、单位、标题、Runbook URL）

**操作**

在 `module.ts` 的 `setPanelOptions` 中注册：

```ts
.setPanelOptions((builder) =>
  builder
    .addNumberInput({ path: 'warnThreshold', name: '预警阈值（燃烧率倍数）', defaultValue: 5 })
    .addNumberInput({ path: 'criticalThreshold', name: '严重阈值（燃烧率倍数）', defaultValue: 14.4 })
    .addTextInput({ path: 'runbookUrl', name: 'Runbook URL' })
    .addTextInput({ path: 'sloNameFallback', name: 'SLO 名称（查询 D 回退）', defaultValue: '结算可用性 SLO' })
)
```

标题使用 Grafana 内置的 Panel title 选项即可，不要自造一套；燃烧率数值的单位用 `field.config.unit` 支持的单位（本课显示为倍数 "x"），不要自己写单位换算。

**预期结果**

- 面板编辑器右侧出现四个自定义选项，改动立即生效并持久化进 Dashboard JSON。
- 实时验证阈值：在 `error-inventory` 场景下，把严重阈值从 14.4 改成 300 → 面板从"严重"变"预警"；改回后恢复。这证明状态由"实时数据 + 选项"共同决定。

**看不到时怎么办**

- 选项没出现：确认 `setPanelOptions` 在 `module.ts` 正确注册，保存后重开面板编辑器。
- 修改阈值不生效：检查组件是否把 `options` 传给了 `computeState`，不要读默认值常量。
- Runbook URL 点不开：确认渲染为 `<a>` 链接并在新窗口打开；纯文本不是链接。

### 步骤 7：用四个场景验证实时变化

**操作**

依次切换场景，每个观察 3 分钟以上并记录。场景切换由控制器完成并自动写入 Grafana Annotation：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/scenario burst
bash platform-lgtm/scripts/scenario error-inventory
bash platform-lgtm/scripts/scenario no-traffic
```

**预期结果（实时数据应如何变化）**

| 场景 | 流量 / 失败 | 面板应显示 | 为什么 |
|---|---|---|---|
| baseline | 6 RPS、0% 人工失败 | 正常（≈ 0 倍） | 没有消耗错误预算 |
| burst | 30 RPS、0% 人工失败 | 仍正常（≈ 0 倍） | **流量上升 ≠ 错误预算燃烧**，这是常见误用 |
| error-inventory | 库存 25% 失败 | 约 1 分钟后开始变化，5 分钟后短窗口 ≈ 250 倍 → 严重 | 短窗口燃烧率 = 25% / 0.1%；1h/3h 窗口被时间稀释，数值远小于 250 |
| no-traffic | 暂停 k6 | 无数据 | 0/0 → NaN，不是 0，更不是健康 |

- 每次切换后 Grafana 出现对应 Annotation（含 `scenario_id` 与时间），可把面板变化与变更对齐。
- 短窗口（B）比当前（A）、长窗口（C）先变化——三个窗口回答"错误预算消耗得多快、持续了多久"。

**看不到时怎么办**

- 切换后毫无变化：`curl -sS http://localhost:8081/admin/chaos` 确认场景已注入；再看 `scenario` 脚本输出。
- error-inventory 下短窗口没到 250 倍：`rate[5m]` 需要约 5 分钟滑动到稳态，等待而不是改查询。
- no-traffic 下面板显示 0 倍"正常"：说明查询加了 `clamp_min` 或面板把 NaN 当 0——回到步骤 3/4 修正，这正是不允许"伪装健康"的反面教材。

### 步骤 8：编写纯函数单元测试

**操作**

在 `src/state.test.ts` 写 Jest 测试，覆盖契约要求的四类情况加查询错误与 SLO 回退：

```ts
import { computeState } from './state';
const t = { warn: 5, critical: 14.4 };

test('空 Frame：无任何输入 → no-data', () => {
  expect(computeState({ current: null, short: null, long: null, sloName: null }, t)).toBe('no-data');
});

test('NaN 必须视为无数据，而不是 0 或健康', () => {
  expect(computeState({ current: 0, short: NaN, long: 0, sloName: 'SLO' }, t)).toBe('no-data');
});

test('阈值边界：等于预警阈值 → warning，等于严重阈值 → critical', () => {
  expect(computeState({ current: 5, short: 0, long: 0, sloName: 'SLO' }, t)).toBe('warning');
  expect(computeState({ current: 14.4, short: 0, long: 0, sloName: 'SLO' }, t)).toBe('critical');
});
```

另补两个用例：多个 Frame 乱序（构造 `frames = [C, A, B]`，断言按 refId 映射为 `{ current: A, short: B, long: C }`）；查询错误（构造 `data = { state: 'Error', error: {...} }`，断言渲染"查询错误"）。执行：

```bash
npm test
```

**预期结果**

- 全部用例通过；把边界断言从 `>=` 故意改成 `>` 再跑一次，测试应失败——证明测试真的在守卫契约。
- 纯函数不依赖浏览器与 Grafana 运行时，`npm test` 秒级完成。

**看不到时怎么办**

- Jest 报导入路径错误：确认相对路径与脚手架生成结构一致。
- 组件层测试渲染报错：先用最小 Props 构造 `PanelProps`，不要引真实数据源。
- 测试"通过"但改判断逻辑却不失败：说明测试没锁住行为，把断言改到具体状态值。

### 步骤 9：用 Playwright 验证插件加载、编辑选项和实时渲染

**操作**

脚手架已生成 `playwright.config.ts` 与 `e2e/` 目录。把 `baseURL` 指向课堂 Grafana（3001），准备一个 provisioning 测试 Dashboard（面板预置四个查询），写三个用例：

1. 插件加载：打开测试 Dashboard，面板出现且显示五种状态文案之一。
2. 编辑选项：打开面板编辑器，把预警阈值改为 999 保存，断言渲染结果变化。
3. 实时渲染：执行 `bash platform-lgtm/scripts/scenario error-inventory` 后，轮询断言面板文字从"正常"变为"严重"（60 秒内），再恢复 baseline。

```bash
npm run e2e
```

**预期结果**

- 三个用例通过；实时渲染用例证明"插件加载、编辑选项和实时渲染"三点验收成立。
- 用例中的实时变化与 Annotation 时间可对齐，形成可复核证据。

**看不到时怎么办**

- 连不上 3001：确认课堂 Grafana 运行中且叠加层已启用；检查 Playwright 的 `baseURL`。
- 面板文字定位不到：给状态文案加 `data-testid`，用 `getByTestId` 定位，不要依赖脆弱的选择器。
- 实时用例超时：error-inventory 注入后 `rate[5m]` 需要时间爬升，把轮询超时放宽到 90 秒以上；或先在步骤 7 人工确认后再跑断言。

### 步骤 10：构建 dist、检查签名要求、依赖许可与生产发布清单

**操作**

```bash
npm run build
ls dist/
```

对照发布清单逐项检查：

| 检查项 | 命令 / 位置 | 课堂要求 |
|---|---|---|
| 构建产物 | `dist/plugin.json`、`dist/module.js`、`dist/README.md`、`dist/CHANGELOG.md` | 齐全 |
| 签名 | `npx @grafana/sign-plugin` | 课堂只理解流程；真实签名在深化课（需签名账户与 rootUrls） |
| 依赖许可 | `npx license-checker --production --summary` | 列出所有运行时依赖许可，无不可接受许可 |
| 漏洞 | `npm audit --omit=dev` | 无高危漏洞 |
| 兼容范围 | `plugin.json` 的 `dependencies` | 与锁定版本 13.2.0 对齐 |

**预期结果**

- `dist/` 可直接被开发叠加层挂载运行；签名后 `dist/` 出现 `MANIFEST.txt`（课堂未配置签名账户时无此文件，属预期）。
- 你能够口述：未签名插件为什么只在开发叠加层可用；生产发布前必须完成签名、许可与兼容检查；回滚 = 保留旧版本 zip 并替换插件目录。

**看不到时怎么办**

- `npm run build` 报类型错误：先 `npm run typecheck` 单独跑，修完类型再构建。
- `license-checker` 不可用：以 `package.json` 的 dependencies 为准手工列出每个包及其许可名。
- 忘记 CHANGELOG：在 `CHANGELOG.md` 记一条本次变更；发布清单不允许空 CHANGELOG。

## 六、独立练习

不看下一节答案，完成：

1. 写出"不依赖数组顺序读取四个输入"的三种做法中任意一种，并说明为什么 `series[0]` 是脆弱设计。
2. 补充一个单元测试：数值字段存在但所有值为 `null` 时必须返回 `no-data`。
3. 把严重阈值改为 2，在 `error-inventory` 下观察状态变化，记录从注入到变红的时间。
4. 说明为什么 `no-traffic` 下面板显示"无数据"是正确行为，而显示"0 倍正常"是本课验收失败项。
5. 短窗口燃烧率 250 倍、长窗口 2 倍：这是数据错误吗？面板应怎么处理？
6. 用 `grep` 证明未签名插件开关只存在于 `compose.plugin-dev.yaml`，并写一句为什么它不能进默认 `compose.yaml`。
7. 为插件写一段中文 README，说明四个输入的 refId、字段与状态判定规则。

## 七、参考答案

1. 按 `frame.refId` 建 Map 后取值、按字段名查找、按字段类型查找。`series[0]` 依赖 Dashboard 上的查询顺序，用户拖动查询、增删查询或数据源返回多个序列时位置都会变化。
2. 与 NaN 用例同构：`readNumber` 对 null 返回 `null`，`computeState` 收到任何 null 即返回 `no-data`。
3. 注入后约 1 分钟内开始变化，`rate[5m]` 约 5 分钟到稳态 250 倍；变红时间取决于刷新周期、注入时刻与窗口滑动。
4. `no-traffic` 时分子分母都是 0，Prometheus 给出 NaN；NaN 代表"不知道"。渲染成绿色正常等于把观测中断伪装成服务健康——这正是课程通过标准的否决项。
5. 不是错误：短窗口燃烧率高说明正在快速消耗预算，长窗口低说明这是近期才开始的故障——两个窗口的组合正是多窗口燃烧率告警的设计意图。面板取最大值判定即可。
6. 对 `platform-lgtm/compose.yaml` 执行 `grep` 应无输出，对 `compose.plugin-dev.yaml` 应有且仅列课堂插件 id。未签名开关会放开"任意未签名代码可被 Grafana 加载"的口子，只能存在于明确标识的开发环境。
7. README 至少包含：插件用途、四个 refId 输入契约、五种状态判定表、选项说明、开发与构建命令、测试方法。

## 八、过关清单

- [ ] 我能说清三类插件边界与 Backend 的定位。
- [ ] 我能解释 DataFrame/Field/Value，以及"刷新更新 ≠ 流式更新"。
- [ ] 我使用 create-plugin 生成了工程，并检查了 `plugin.json` 与 `module.ts`。
- [ ] 插件在 3001 课堂 Grafana 的开发叠加层中加载成功。
- [ ] 面板按 refId/字段名读取四个输入，不依赖字段顺序。
- [ ] 五种状态都能用实时数据触发并正确渲染；无数据与查询错误绝不显示为健康。
- [ ] baseline、burst、error-inventory、no-traffic 四个场景的面板变化与 Annotation 可对齐。
- [ ] 单元测试覆盖空 Frame、NaN、多个 Frame 与阈值边界并通过。
- [ ] Playwright 用例验证了插件加载、编辑选项与实时渲染。
- [ ] `npm run build` 成功，我持有依赖许可清单与发布/回滚说明。
- [ ] 我确认未签名开关只存在于 `compose.plugin-dev.yaml`。

## 九、恢复基线

本课结束前必须恢复：

```bash
cd /Users/shawn/workspace/可观测培训
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

**预期基线**

- `chaos` 返回 `{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}`（0% 人工失败）。
- 面板回到绿色"正常"、三个燃烧率 ≈ 0；`verify-live-data.sh` 全部通过。

收尾动作：停止 `npm run watch`（Ctrl+C）；把 Grafana 脱离开发叠加层，回到默认配置运行：

```bash
docker compose -f platform-lgtm/compose.yaml up -d --force-recreate grafana
```

重建后 Grafana 仍记得插件与 Dashboard 数据，但因默认配置不允许未签名插件，插件面板会显示为不可用——这本身就是"未签名开关只在开发层"的正确表现。不要为了让面板继续显示而把开关挪进默认 Compose。

## 十、延伸阅读与下一课

- 课程规划：`docs/14-Grafana可观测全栈培训课程规划.md`（P4 插件工程契约、5.2 叠加层契约、第 14 节风险说明）
- [Grafana 三类插件与使用边界](https://grafana.com/developers/plugin-tools/key-concepts/plugin-types-usage)
- [Grafana Backend 插件系统](https://grafana.com/developers/plugin-tools/key-concepts/backend-plugins)
- [create-plugin 脚手架](https://grafana.com/developers/plugin-tools/get-started/set-up-development-environment/)
- [Grafana DataFrame 数据模型](https://grafana.com/developers/plugin-tools/introduction/data-frames)
- [Grafana 插件签名](https://grafana.com/developers/plugin-tools/publish-a-plugin/sign-a-plugin)
- 下一课：[第 10 课：Grafana 用户、权限与 Keycloak OIDC](10-Grafana用户权限与Keycloak-OIDC.md)

完成本课后，你不应只会"跑通一个 demo"，而应能证明：面板的数据从哪来（Dashboard 查询 → DataFrame）、状态如何判定（纯函数）、异常如何呈现（五种状态）、测试如何守卫（单元 + E2E），以及未签名开关为什么只能留在开发叠加层。

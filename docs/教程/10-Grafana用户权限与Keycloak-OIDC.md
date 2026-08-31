# 第 10 课：Grafana 用户权限与 Keycloak OIDC

> 本课解决的问题：谁能登录 Grafana、登录后能做什么、团队之间的资源边界怎么画，以及为什么"把仪表板藏起来"不等于"把数据藏起来"。
>
> 环境状态：本课属于 LGTM 核心课程，依赖 [课程规划](../14-Grafana可观测全栈培训课程规划.md) 定义的 `platform-lgtm/` 核心栈加身份叠加层 `platform-lgtm/compose.identity.yaml`（Keycloak OIDC）。该环境**已建成**，所有实操步骤均可直接执行，实施进度见课程规划第十一节 P3；理论部分现在就可以学。

## 一、学习目标

完成本课后，你应该能够：

1. 说清 Server Admin、Organization、Org Role、Team、Folder/Dashboard Permission 的层级关系。
2. 区分 Admin、Editor、Viewer、None 四种 Org Role，并解释 Server Admin 为什么不等于 Organization Admin。
3. 说明人员身份走 OIDC、自动化调用走 Service Account、不共享管理员口令的理由。
4. 描述 OAuth2/OIDC 登录数据流：Authorization Code、ID Token、Access Token、UserInfo、Claim、Session 与登出。
5. 逐项通过 OIDC 安全验收：Redirect URI 精确匹配、Scope 完整、严格角色映射、外部 Claim 不得授予 Server Admin、ID Token/JWKS 校验、Refresh Token 明确选择。
6. 用 Team + Folder 权限给隔离账号画出资源边界，并保存 200/403 证据。
7. 解释为什么 Grafana OSS 的 Folder/Dashboard 权限不是数据源隔离。
8. 创建、使用并撤销最小权限 Service Account Token。
9. 给出企业身份从现状迁移到 OIDC/LDAP/SAML 的设计与回退方案。

## 二、建议时间

| 环节 | 时间 |
|---|---:|
| 必要理论 | 90 分钟 |
| OIDC 配置检查与安全验收 | 60 分钟 |
| 基础角色与 Org Role 下限实验 | 60 分钟 |
| 隔离账号、Team、Folder 权限与 200/403 证据 | 90 分钟 |
| 角色变更、禁用用户与 Token 生命周期 | 60 分钟 |
| Service Account 最小权限实验 | 60 分钟 |
| 迁移设计、独立练习与复盘 | 60 分钟 |
| 合计 | 约 7.5 小时 |

## 三、前置知识

你需要已经会：

- 使用 `curl` 带 Basic Auth 或 Bearer Token 调用 HTTP API，能看懂 HTTP 状态码（200/401/403）和 JSON 响应。
- 知道三个数据源的 UID 分别是 `prometheus`、`loki`、`tempo`。
- 会用浏览器开发者工具（Network 面板）观察登录跳转，并知道健康基线是 6 RPS、0% 人工失败、库存延迟 20—80 ms（错误用 `error-inventory` 场景制造）。

环境实施后，开始前请确认文件存在：

```bash
pwd
test -f platform-lgtm/compose.identity.yaml
test -f platform-lgtm/keycloak/realm-training.json
test -f platform-lgtm/scripts/scenario
test -f platform-lgtm/scripts/verify-live-data.sh
```

`pwd` 应以 `可观测培训` 结尾，四个 `test` 都不应报错。

## 四、必要理论

### 4.1 权限层级：Server Admin 不等于 Org Admin

Grafana 的权限按"层级 + 并集"组织：

| 层级 | 管什么 | 典型操作 |
|---|---|---|
| Server Admin | 服务器全局：用户、Organization、全局设置 | 创建/删除 Org、设置全局用户 |
| Organization | 一个租户边界内的全部资源 | 数据源、仪表板、告警、用户角色 |
| Org Role | 用户在 Organization 内的基础角色 | Admin/Editor/Viewer/None |
| Team | 一组用户，是资源 ACL 的授予单元 | 对某文件夹授权整个 Team |
| Folder/Dashboard Permission | 单个资源上的 View/Edit/Admin | 只让某 Team 看到某文件夹 |

必须纠正的常见误解：**Server Admin 管服务器，Org Admin 管租户内资源，两者不是一回事**——一个用户可以是 Server Admin，却在某个 Organization 里只有 None 角色。本课只使用单一 Organization（Main Org.），重点体会后四层。

资源权限取**并集**（最高者生效），不是交集。OSS 没有"拒绝"条目，任何一层都无法"撤销"更高层已经授予的权限。这就是本课最重要的结论——"Org Role 是权限下限"的来源：较低的 Folder ACL 不能把 Editor 降成 Viewer。

### 4.2 四种 Org Role 与常见误用

| Org Role | 能做 | 不能做 |
|---|---|---|
| Admin | 管理数据源、用户、Team、Folder 权限、告警配置 | 不代表是 Server Admin |
| Editor | 增删改 Dashboard、Folder、告警规则，Explore 查询 | 改数据源、用户和权限 |
| Viewer | 查看默认可见的 Dashboard，Explore 查询 | 保存、删除任何资源 |
| None | 无 Organization 范围能力，只有被显式 ACL 授予的部分 | 几乎一切默认操作 |

常见误用：以为 Editor 能管数据源；以为 Viewer 只是"少几个菜单"；以为 Server Admin 自动拥有所有 Org 的管理权。记住：**None 不是"禁止访问"，而是"没有默认能力、只能靠显式授权"**——它正是本课做资源边界实验的基础。

### 4.3 身份分工：人员 OIDC、自动化 Service Account、不共享口令

- 人员身份交给企业 IdP（本课用 Keycloak）：启用/禁用、离职回收、密码策略在 IdP 统一处理，Grafana 只做 JIT 用户创建与角色映射。
- 自动化调用使用 Service Account：Token 可命名、可设有效期、可单独撤销，不需要共享管理员口令；泄漏一个 Token 只撤销它，不影响其他人。
- 保留一个只用于 IdP 故障的本地 break-glass 管理员，强口令、专存于密码管理器，每次使用必须审计。

### 4.4 OAuth2/OIDC 登录数据流

本课使用 Authorization Code 流程加 PKCE。一次登录经过：

```text
1. 浏览器访问 Grafana 未登录 → Grafana 302 到 Keycloak 的 auth_url（带 client_id、redirect_uri、scope、code_challenge）
2. Keycloak 认证后 302 回 redirect_uri（/login/generic_oauth），URL 携带一次性 authorization code
3. Grafana 用 code + code_verifier 调 token_url，拿到 ID Token + Access Token（+ 可选 Refresh Token）
4. Grafana 用 Access Token 调 api_url（UserInfo 端点）读取用户 Claim
5. Grafana 按 role_attribute_path 从 Claim 提取 Org Role，JIT 建用户并建立自己的 Session
```

术语表：

| 术语 | 含义 | 本课中的作用 |
|---|---|---|
| Authorization Code | 换 Token 的短期凭证 | 只出现在登录跳转中 |
| ID Token | 证明"是谁、何时认证"的 JWT | 必须开启签名校验（validate_id_token） |
| Access Token | 访问 IdP API 的凭证 | Grafana 用来调 UserInfo |
| Refresh Token | 用旧会话换新 Token 的凭证 | 是否启用必须明确选择 |
| Claim | Token/UserInfo 中的键值 | 组 Claim 映射 Org Role |
| UserInfo | OIDC 标准用户信息端点 | Grafana 从这里读角色 Claim |
| Session | Grafana 自己建立的登录状态 | 与 IdP 的会话生命周期不同 |

登出同样要分清边界：Grafana 登出可配置跳转 IdP 的登出页（`signout_redirect_url`），但 Grafana 本地登出**不等于**把用户在 Keycloak 及 SSO 圈内其他应用的会话一起注销。

### 4.5 JIT 创建、严格映射、角色同步与禁用用户

- JIT（Just-In-Time）：OIDC 登录成功后，Grafana 自动创建本地用户，无需预先建账号；本课所有 Keycloak 账号都靠 JIT 进入 Grafana。
- `role_attribute_path`（JMESPath 表达式）从 Claim 提取 Org Role；`role_attribute_strict=true` 时，提取不出角色就**拒绝登录**，不能用兜底表达式把未知组变成 Viewer。未匹配授权组的用户登录必须失败。
- 角色同步发生在**每次新登录**；已建立的会话不会即时改变角色。禁用用户由 IdP 侧生效：新登录被拒绝，既有会话是否提前失效取决于是否启用 Refresh Token（见步骤 8）。
- Grafana OSS 的 Generic OAuth **不会**把外部组自动同步为 Grafana Team：Team 由课前 Provisioning、管理员或 API 维护，自动 Team Sync 是 Enterprise/Cloud 能力——这是本课必须亲手验证的一点。

### 4.6 OSS 的关键安全边界：仪表板权限不是数据源隔离

Grafana OSS 默认允许 Organization 中的用户**直接查询该 Organization 的数据源**，即使该数据源没有出现在他能看到的 Dashboard 里。因此：

- 变量隐藏、Folder 权限和 Dashboard 权限只能"藏界面"，不能承担租户数据隔离。
- 需要强隔离时：使用 Enterprise/Cloud Data source permissions 与细粒度 RBAC，或从架构上拆分 Organization/Grafana 实例、数据源凭据和后端租户。
- Loki/Tempo 多租户需要可信网关注入租户身份并由后端强制，不能信任浏览器传来的任意租户 Header。
- 插件中的后端授权必须再次校验身份与范围，不能只根据前端是否显示按钮判断。

### 4.7 能力边界（摘自课程规划第九节）

| 能力 | Grafana OSS | 自托管 Enterprise | Grafana Cloud |
|---|---|---|---|
| Admin/Editor/Viewer 基础角色 | 支持 | 支持 | 支持 |
| User、Team | 支持 | 支持 | 支持 |
| Folder/Dashboard Permission | 支持 | 支持 | 支持 |
| Generic OAuth/OIDC | 支持 | 支持 | 支持（受 Cloud 方案约束） |
| LDAP 基础集成 | 支持 | 支持并有增强 | 不适用自托管 LDAP |
| Service Account | 支持 | 支持 | 支持 |
| Data source permissions | 不支持 | 支持 | 支持 |
| 细粒度 RBAC | 不支持 | 支持 | 支持 |
| SAML | 不支持 | 支持 | 支持 |
| Team Sync/增强目录同步 | 不支持 | 支持 | 支持 |

自托管 Enterprise 功能必须购买并激活许可证，仅换用 Enterprise 镜像不会自动获得授权；Cloud 的 Organization/Stack 与自托管 Grafana Organization 不是同一层概念，Cloud 客户也没有自托管意义上的 Server Admin。本课全部实验在 OSS 范围内完成，Enterprise/Cloud 只做架构对比。

## 五、逐步实操

> 以下步骤依赖 `platform-lgtm/` 核心栈与身份叠加层（均已建成）。环境已建成，以下步骤可直接执行。实验账号与组由 `platform-lgtm/keycloak/realm-training.json` 导入，密码取该文件中的初始凭据（课堂弱口令，仅本机学习环境）。账号表：

| Keycloak 账号 | Keycloak 组 | 映射的 Org Role | 用途 |
|---|---|---|---|
| admin-01 | platform-admin | Admin | 执行管理操作、管理数据源与权限 |
| sre-01 | sre-editor | Editor | 体验 Organization 范围编辑能力 |
| biz-01 | business-viewer | Viewer | 体验 Organization 范围只读能力 |
| sre-scope-01 | scoped-access | None | 隔离账号：管理员/API 加入 SRE Team |
| biz-scope-01 | scoped-access | None | 隔离账号：管理员/API 加入业务只读 Team |
| stranger-01 | outsider | 无映射 | 严格映射验收：登录应被拒绝 |

预建 Team：平台管理员（课前 Provisioning 维护）、SRE、业务只读——后两者在步骤 5/6 由管理员/API 加成员并授权。

> 若锁定版本已废弃 API 的 Basic Auth，下面所有 `-u 账号:密码` 的调用改用 admin-01 的 Admin 级 Service Account Token（`-H "Authorization: Bearer ..."`），以锁定版本的 API 文档与回归结果为准。

### 步骤 1：启动核心栈与身份叠加层，完成开场自检

**操作**

```bash
cd /Users/shawn/workspace/可观测培训
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/start.sh
docker compose -f platform-lgtm/compose.yaml -f platform-lgtm/compose.identity.yaml up -d
bash platform-lgtm/scripts/verify-live-data.sh
```

再做身份叠加层自检：打开 <http://localhost:3001>，确认出现 Keycloak 登录入口；Keycloak 管理台 <http://localhost:8085> 可访问。

**预期结果**

- `verify-live-data.sh` 七项全部通过：最近 60 秒 `demo_http_requests_total` 速率大于 0、日志与 Trace 新鲜、三个数据源查询成功——本课所有权限实验都在这些实时流量上验证。
- 身份叠加层自检通过：Keycloak OIDC 登录成功；Viewer（biz-01）的资源修改操作返回 403（步骤 5 会正式取证）。
- 每次执行 `scenario` 切换，Grafana 中都会出现一条 Annotation，记录 `scenario_id`、开始时间、操作者和预期恢复时间。

**看不到时怎么办**

- Keycloak 容器反复重启：首次导入 Realm 需要 1—2 分钟，`docker compose -f platform-lgtm/compose.yaml -f platform-lgtm/compose.identity.yaml logs --tail=100 keycloak` 查看导入日志。
- 没有 OIDC 登录按钮：查看 Grafana 容器日志中 generic oauth 相关报错，先检查 `GF_AUTH_GENERIC_OAUTH_ENABLED` 是否为 true。
- 端口冲突：8085 被占用时停止占用程序，再重新启动身份叠加层。

### 步骤 2：Grafana OIDC 配置安全验收

**操作**

查看 Grafana 的 OAuth 环境变量与 Keycloak Discovery 文档：

```bash
grep -E 'GF_AUTH_GENERIC_OAUTH|GF_SERVER_ROOT_URL' platform-lgtm/compose.identity.yaml
curl -sS http://localhost:8085/realms/training/.well-known/openid-configuration | python3 -m json.tool
```

逐项核对下表，任何一项不符都算验收失败：

| 验收项 | 要求 |
|---|---|
| `root_url` | 精确为 `http://localhost:3001` |
| Redirect URI（Keycloak Client） | 精确等于 `root_url` + `/login/generic_oauth`，不多不少 |
| `scopes` | 至少 `openid profile email` |
| `role_attribute_path` | 只映射受控组：`platform-admin`→Admin、`sre-editor`→Editor、`business-viewer`→Viewer、`scoped-access`→None；未列出的组不得兜底 |
| `role_attribute_strict` | `true`：未知组不能兜底成 Viewer，未匹配授权组的用户登录应被拒绝 |
| `allow_assign_grafana_admin` | `false`：外部 Claim 不得授予 Grafana Server Admin |
| `use_pkce` | `true`（Authorization Code + PKCE） |
| `validate_id_token` | `true`：启用 ID Token 签名校验 |
| `jwk_set_url` | 用 Discovery 返回的 `jwks_uri`；Grafana 容器内必须用容器地址（如 `http://keycloak:8085/realms/training/protocol/openid-connect/certs`） |
| `use_refresh_token` | 明确二选一并写进实验记录。本课默认 `false`，步骤 8 的验收结论与之一致 |

**预期结果**

Discovery 返回的 `issuer` 是 `http://localhost:8085/realms/training`，四个 endpoint 齐全，且与 Grafana 配置的 `auth_url`/`token_url`/`api_url`/`jwk_set_url` 一一对应。

**看不到时怎么办**

- Discovery 404：确认 Realm 名是 `training`；Keycloak 重启后重新导入 `realm-training.json` 会覆盖手工改动，修改前先想清楚。
- `jwk_set_url` 用 `localhost` 导致 Grafana 日志报 JWKS 拉取失败：Grafana 容器内访问不到宿主机回环地址，必须用容器网络地址——这是 OIDC 排障最典型的坑。

### 步骤 3：在 Keycloak 检查 Realm、Client、Redirect URI、组和测试用户

**操作**

浏览器打开 Keycloak 管理台 <http://localhost:8085/admin/>，进入 `training` Realm，逐一检查：

1. Clients → `grafana`：Valid redirect URIs 是否精确为 `http://localhost:3001/login/generic_oauth`；Client scopes 是否含 `openid profile email`。
2. Groups：`platform-admin`、`sre-editor`、`business-viewer`、`scoped-access`、`outsider` 五个组都存在。
3. Users：六个测试账号存在，组归属与步骤开头账号表一致；`stranger-01` 在 `outsider` 组。

同时比对导入文件（环境实施后）：

```bash
grep -n '"name"' platform-lgtm/keycloak/realm-training.json | head -n 40
```

**预期结果**

组 Claim 与 Grafana `role_attribute_path` 一一对应；Realm 文件是组的唯一权威来源，手工改动要能追溯到该文件或记录为临时实验。

**看不到时怎么办**

- Realm 列表里没有 `training`：等待导入或按实施说明手工导入；导入未完成时不要继续步骤 4。
- Redirect URI 多一个 `/` 或端口写错：这是登录回调 404 的常见原因，改回精确值再试。

### 步骤 4：三个基础角色账号登录，记录 JIT 用户与 Org Role

**操作**

分别用三个浏览器隐身窗口登录 Grafana：admin-01、sre-01、biz-01。登录后由 admin-01 通过 API 取证：

```bash
curl -sS -u admin-01:<密码> http://localhost:3001/api/org/users | python3 -m json.tool
curl -sS -u admin-01:<密码> 'http://localhost:3001/api/teams/search?query=SRE' | python3 -m json.tool
curl -sS -u admin-01:<密码> http://localhost:3001/api/teams/2/members | python3 -m json.tool
```

再用 `stranger-01` 做严格映射验收：尝试登录，记录 Keycloak/Grafana 返回的拒绝信息。

**预期结果**

- 三个账号都由 JIT 自动创建（此前 Grafana 中没有这些用户），`/api/org/users` 中 role 分别为 Admin、Editor、Viewer，与组映射一致。
- SRE Team 的成员列表**为空**——OSS OAuth 不会把 Keycloak 组自动同步为 Grafana Team 成员，这正是本课要亲手确认的边界。
- `stranger-01` 登录被拒绝：`role_attribute_strict=true` 生效，未知组没有被兜底成 Viewer。

**看不到时怎么办**

- API 返回 401：确认账号密码正确且 admin-01 已映射为 Admin；None 角色调用管理 API 会被拒绝。
- `stranger-01` 竟然登录成功：这是安全红线，回到步骤 2 检查 `role_attribute_strict` 是否真正生效，不要继续后续步骤。

### 步骤 5：验证 Org Role 是权限下限

**操作**

admin-01 创建"演示只读文件夹"、把 sre-01 加入 SRE Team，并设置权限（保留两个默认角色条目，另加 SRE Team 仅 View）：

```bash
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/folders \
  -d '{"uid":"demo-readonly","title":"演示只读文件夹"}'
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/teams/2/members -d '{"userId":<sre-01的id>}'
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/folders/demo-readonly/permissions \
  -d '{"items":[{"role":"Viewer","permission":1},{"role":"Editor","permission":2},{"teamId":2,"permission":1}]}'
```

在文件夹里放一个测试 Dashboard 后分别验证：sre-01 修改该 Dashboard 标题并保存；biz-01 尝试新建 Dashboard。

**预期结果**

- sre-01 保存成功 200：他虽身处只有 View 权限的 Team，但 Org Role Editor 仍然生效——权限取并集，Team 的较低 ACL **不能撤销** Editor 已有的 Organization 级权限（"体验 Organization 范围的编辑能力，不声称只限本团队"）。
- biz-01 新建 Dashboard 返回 403：Viewer 不得保存或删除资源。这是本课第一份 403 证据。
- 对比理解：要把 Viewer 挡在某文件夹外，只能把该文件夹改成 Specific 权限且不列出她——那是"隐藏"而非"降级"，且仍挡不住数据源查询（步骤 11 验证）。

**看不到时怎么办**

- `POST permissions` 返回后别人访问被拒：该接口是**整体替换**，未列出的条目会被移除。上面请求中必须保留两个 role 默认条目，否则 Editor/Viewer 的组织级权限也会丢失。
- 403 变成了 200：用 `GET /api/folders/demo-readonly/permissions` 查看当前 ACL 与用户的 Org Role，先确认是权限问题而不是角色问题。

### 步骤 6：隔离账号的 Team + Folder 边界与 200/403 证据

**操作**

admin-01 通过 API 依次完成（所有 id 先用 `GET /api/users` 查证，不要凭记忆填数字）：

1. 创建两个文件夹：

```bash
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/folders -d '{"uid":"sre-zone","title":"SRE 专属文件夹"}'
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/folders -d '{"uid":"biz-zone","title":"业务经营文件夹"}'
```

2. 把 sre-scope-01 加入 SRE Team、biz-scope-01 加入业务只读 Team（`POST /api/teams/<id>/members`，id 用步骤 4 查询结果）。
3. 设置 ACL：sre-zone 只给 SRE Team Edit（permission 2），biz-zone 只给业务只读 Team View（permission 1），不保留角色默认条目。
4. admin-01 在两个文件夹各放一个测试 Dashboard；两个隔离账号分别登录，执行同一组操作并记录 HTTP 状态码：

| 操作 | sre-scope-01（None，SRE Team Edit） | biz-scope-01（None，业务只读 Team View） |
|---|---|---|
| 打开本团队文件夹的 Dashboard | 200 | 200 |
| 修改并保存本团队 Dashboard | 200（Edit） | 403（View 不可写） |
| 打开对方文件夹的 Dashboard | 403 | 403 |
| 打开未授权文件夹之外任意资源 | 403 | 403 |

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -u sre-scope-01:<密码> \
  http://localhost:3001/api/dashboards/uid/<sre-zone仪表板uid>
curl -sS -o /dev/null -w '%{http_code}\n' -u sre-scope-01:<密码> \
  http://localhost:3001/api/dashboards/uid/<biz-zone仪表板uid>
```

**预期结果**

"本团队文件夹 200、其他文件夹 403"完全符合矩阵。两个 Org Role 为 None 的账号除被显式授权的文件夹外，看不到任何其他资源——**这才是稳定的资源边界验证方式**。同时说明：这仍然不是数据源隔离（None 角色现在连数据源也查不了，但升到 Viewer 就能查全部，见步骤 11）。

**看不到时怎么办**

- 所有请求都 403：用 `GET /api/org/users` 确认两个隔离账号的 Org Role 确实是 None，再看 Team 成员与文件夹 ACL 是否写对。
- 对方文件夹返回 200：检查 Dashboard 是否在文件夹内（folderUid 正确），以及 Folder ACL 是否被后来的 POST 整体覆盖。

### 步骤 7：role-change 场景——Viewer 变 Editor 的角色同步

**操作**

```bash
bash platform-lgtm/scripts/scenario role-change
```

该场景把 biz-01 在 Keycloak 的组从 `business-viewer` 改为 `sre-editor`，并写入 Grafana Annotation。依次验证：

1. Keycloak 管理台确认 biz-01 组归属变化，Grafana 中出现新 Annotation（含 `scenario_id`、时间、操作者、预期恢复时间）。
2. 保持 biz-01 的旧浏览器会话不动，尝试新建 Dashboard——仍 403：会话内角色不会即时变化。
3. biz-01 退出并重新登录，再尝试新建 Dashboard——返回 200，`GET /api/org/users` 中 role 已变为 Editor。

最后执行 `bash platform-lgtm/scripts/scenario baseline` 恢复基线。

**预期结果**

角色同步发生在**重新登录**时，旧会话保持旧角色。恢复基线后 biz-01 重新登录回到 Viewer，保存操作再次 403——同一账号、同一操作，从 403 → 200 → 403 的三段证据恰好说明角色来自 Keycloak 组 Claim 的映射。手工改 Keycloak 组而非用场景控制器时，也必须写 Annotation 并手工把组改回。

**看不到时怎么办**

- 重新登录后角色没变：确认退出的是 Grafana 会话而非只关标签页，必要时换隐身窗口强制全新登录。
- Annotation 没出现：查看 `scenario` 脚本输出；手工变更时自己补写 Annotation。

### 步骤 8：禁用用户与 Token/会话生命周期

**操作**

1. 在 Keycloak 禁用 biz-01（Users → biz-01 → Enabled 关闭），发起全新登录 → 应被 Keycloak 拒绝。
2. 观察 biz-01 的一个旧 Grafana 会话：`use_refresh_token=false`（本课默认）时旧会话持续到 Grafana 会话过期或登出，禁用不立即踢出已登录用户；`true` 时 Grafana 定期刷新 Token，禁用后刷新失败、会话提前终止。
3. 在 Grafana 登出，观察是否跳转 Keycloak 登出页（对应 `signout_redirect_url`）；然后重新启用 biz-01，验证登录成功、角色恢复 Viewer。

**预期结果**

新会话被拒、既有会话行为与配置选择一致。把结论写进实验记录：本环境 `use_refresh_token=false`，禁用用户后既有会话存活到 Grafana 会话过期或主动登出；若生产要求禁用即生效，需启用 Refresh Token 并缩短有效期。验收结论完全取决于这个选择——这就是它必须有明确选择的原因。

**看不到时怎么办**

- 旧会话立刻失效：说明实际配置启用了 Refresh Token 或会话 TTL 很短，以实际配置为准更新结论，不要当成"配错了"。
- 登出后没有跳转 Keycloak：检查 `signout_redirect_url`；本地登出与 IdP 全局登出是两回事，写清你验证的是哪一个。

### 步骤 9：最小权限 Service Account 读取 Dashboard JSON

**操作**

admin-01 创建基本角色为 None 的 Service Account，把它加入业务只读 Team（该 Team 对 biz-zone 已有 View 权限），再创建 Token：

```bash
# 1. 创建 SA，记录返回的 id
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/serviceaccounts \
  -d '{"name":"report-sa","role":"None"}'
# 2. SA 加入业务只读 Team
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/teams/3/members -d '{"userId":<report-sa的id>}'
# 3. 创建 Token，记录返回的 key
curl -sS -u admin-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/serviceaccounts/<report-sa的id>/tokens \
  -d '{"name":"report-token-1","secondsToLive":3600}'
```

Token 的 `key` 只在创建时返回一次，抄到本地笔记变量中（不要写进仓库文件）。用它调用：

```bash
TOKEN="<粘贴key>"
curl -sS -H "Authorization: Bearer $TOKEN" \
  http://localhost:3001/api/dashboards/uid/<biz-zone仪表板uid> | python3 -m json.tool
curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  http://localhost:3001/api/dashboards/uid/<sre-zone仪表板uid>
curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -X POST http://localhost:3001/api/ds/query \
  -d '{"queries":[{"refId":"A","datasource":{"type":"prometheus","uid":"prometheus"},"expr":"sum(rate(demo_http_requests_total[1m]))"}]}'
```

**预期结果**

- 读取 biz-zone 仪表板 JSON 返回 200：内含面板与查询配置（"通过 Grafana HTTP API 读取 Dashboard JSON"），且面板查询指向的正是持续产生的实时流量。
- sre-zone 仪表板 403：Folder 权限边界对 Service Account 同样生效。
- 数据源查询 401/403：Org Role 为 None 的 Service Account 没有任何数据源查询能力。**若还要查询数据源**：OSS 无法只授予某一个数据源——只能把 SA 基础角色升为 Viewer（即获得查询 Organization 内**全部**数据源的能力），或使用 Enterprise/Cloud 的 Data source permissions 与细粒度 RBAC 缩小到单个数据源。把这条结论写进 SA 使用记录。

**看不到时怎么办**

- 创建 SA 或加 Team 报错：接口细节随锁定版本可能变化，以锁定版本 API 文档为准，UI 路径 Administration → Users and access → Service accounts 可作对照。
- Token 丢了：删掉重建，不要到处翻找——可撤销正是它优于共享口令的地方。

### 步骤 10：撤销 Token，证明调用失败

**操作**

```bash
curl -sS -u admin-01:<密码> http://localhost:3001/api/serviceaccounts/<report-sa的id>/tokens | python3 -m json.tool
curl -sS -u admin-01:<密码> \
  -X DELETE http://localhost:3001/api/serviceaccounts/<report-sa的id>/tokens/<tokenId>
curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  http://localhost:3001/api/dashboards/uid/<biz-zone仪表板uid>
```

**预期结果**

撤销前同一调用返回 200；撤销后返回 401。Service Account 本身仍存在，可随时签发新 Token。把"创建 → 使用 → 撤销 → 401"完整记录为使用记录。

**看不到时怎么办**

- 撤销后仍 200：Token 列表里可能有多个 Token，核对 `tokenId` 后重试；Token 校验没有本地缓存，第二次调用必定失败。
- 纪律提醒：Token 绝不写进仓库；若发现曾出现在会被提交的文件里，立即撤销并轮换。

### 步骤 11：Viewer 看不到 Dashboard，仍能直接查询数据源

**操作**

以 biz-01（Viewer）登录：先尝试打开 sre-zone 仪表板 → 403（Folder ACL 不含她）；再直接查询 Prometheus 数据源：

```bash
curl -sS -u biz-01:<密码> -H 'Content-Type: application/json' \
  -X POST http://localhost:3001/api/ds/query \
  -d '{"queries":[{"refId":"A","datasource":{"type":"prometheus","uid":"prometheus"},"expr":"sum(rate(demo_http_requests_total[1m]))"}],"from":"now-5m","to":"now"}' \
  | python3 -m json.tool
```

再到 Explore 中对 Loki、Tempo 各做一次查询，确认同样可读。

**预期结果**

- Dashboard 403，但 Prometheus 查询 200，返回速率约 6 RPS（与实时 k6 基线一致，证明读到的是**最新产生**的数据）；Loki 最新日志时间戳与当前时间差小于 60 秒，Tempo 能搜到最近两分钟的订单前台 Trace。
- 结论落地：**Grafana OSS 中 Folder/Dashboard 权限只是界面隐藏，不是数据源隔离**——Viewer 看不到某个 Dashboard，仍可直接查询 Organization 内的全部数据源，变量隐藏同理。这条"关键安全结论"必须写进你的权限矩阵。

**看不到时怎么办**

- 数据源查询也被拒：确认账号 Org Role 是 Viewer；None 角色不能查数据源——"看不到 Dashboard"和"查不了数据源"是两个不同边界。
- 返回速率是 0：先跑 `verify-live-data.sh` 排除流量中断，再检查查询表达式与数据源 UID 拼写。

### 步骤 12：迁移设计与回退方案（书面产物）

**操作**

写一份 2—3 页的设计文档，至少包含：

1. 现状与目标：共享 admin 口令、静态账号、无审计 → 人员 OIDC 统一登录 + 严格角色映射、自动化用 Service Account、保留本地 break-glass 管理员（强口令、专用、审计）。
2. 方案对比：OIDC 适合现代 Web 应用（本课选择）；LDAP 适合传统目录场景（OSS 可用但增强能力在 Enterprise）；SAML 仅 Enterprise/Cloud。
3. Team 维护与迁移步骤：OSS 用 Provisioning/管理员/API 手工维护（本课做法），Enterprise/Cloud 可用 Team Sync 自动同步；迁移按并行运行 → 账号映射验证 → 切换默认登录 → 回收共享口令。
6. 回退方案（每条写明命令与验证方法）：关闭 OIDC 配置（`GF_AUTH_GENERIC_OAUTH_ENABLED=false` 并重启）→ 恢复登录表单 → 用 break-glass 管理员登录 → 恢复 Provisioning → 验证三个数据源与告警不受影响 → 审计并记录回退原因。
7. 验收标准：stranger 被拒、Viewer 修改 403、SA 撤销后 401、IdP 故障时 break-glass 可用。

**预期结果**

设计文档可执行、可验证，并引用本课产生的 200/403 证据。回退方案必须能在不删除数据卷的前提下完成——"改坏了就重装"不算回退方案。

**看不到时怎么办**

本步是书面任务，没有唯一答案；评审重点是"每个决策都能回答为什么"以及"每条回退命令都有验证动作"。

### 步骤 13：汇总本课产物

**操作**

整理并提交五类产物：

1. 用户/组/角色/资源权限矩阵（以步骤 6 的表格为基础扩充）；
2. OIDC 数据流图（按 4.4 的流程手绘或用 Mermaid 重画）；
3. 200/403 证据表（含账号、操作、HTTP 状态码、时间）；
4. Service Account 使用记录（创建、授权、使用、撤销全过程）与本课权限部分小结；完整事故报告在第 11 课综合演练后提交并现场答辩。

**预期结果**

五类产物齐全，每条结论都有实时数据或 HTTP 状态码支撑，而不是截图堆砌。

## 六、独立练习

请在不看下一节答案的情况下完成：

1. 给 biz-scope-01 增加第二个文件夹的 View 权限，验证其可见范围扩大且仍不能写。
2. 把 stranger-01 加入 platform-admin 组，验证登录后是 Admin；再移回 outsider，验证新登录被拒。
3. 创建第二个 Service Account，Token 设 `secondsToLive` 为 300，5 分钟后验证调用失败。
4. 用 Viewer 的凭证通过 `/api/ds/query` 查询 Loki 最新日志，证明实时性。
5. 写一段话说明：为什么把 Dashboard 对 Viewer 隐藏，Viewer 依然可能读到 Prometheus 数据。
6. 设计"离职回收"流程：从禁用 Keycloak 账号到回收该用户全部会话与 Token。

## 七、参考答案

### 练习 1

对第二个文件夹 `POST /api/folders/<uid>/permissions`，items 中加入 `{"userId":<biz-scope-01的id>,"permission":1}`。注意 POST 是整体替换，必须把原有全部条目一并带上，否则会误删别人的权限。

### 练习 2

stranger-01 在 platform-admin 组时登录 → JIT 创建为 Admin；移回 outsider 后新登录被拒。注意：**JIT 创建的用户不会因组变化被自动删除**，留下的用户记录需按流程禁用或删除——这是 JIT 模式的治理要点。

### 练习 3

创建 Token 时加 `"secondsToLive":300`；5 分钟后原请求返回 401；用 DELETE 接口清理该 Token。

### 练习 4

`datasource` 改为 `{"type":"loki","uid":"loki"}`，查询体中的 LogQL 写为 `{service_name="订单前台"}`；返回日志的时间戳与当前时间差小于 60 秒，即证明实时。

### 练习 5

OSS 中数据源查询权限来自 Org Role 而非 Folder ACL：Viewer 可通过 Explore 或 HTTP API 直接查询 Organization 内的全部数据源。Dashboard 隐藏只是界面层，不构成数据隔离；要隔离需用 Enterprise/Cloud Data source permissions 或拆分 Org/实例。

### 练习 6

Keycloak 禁用账号 → 按 `use_refresh_token` 选择评估 Grafana 既有会话存活期 → 强制登出或等会话过期 → 回收该用户名下全部 Service Account Token → 审计其 Team 与 Folder 权限 → 禁用 Grafana 本地账号（若存在）→ 记录审计时间线。

## 八、过关清单

全部勾选后再进入下一课：

- [ ] 我能画出 Server Admin → Organization → Org Role → Team → Folder/Dashboard Permission 的层级，并解释 Server Admin 不等于 Org Admin。
- [ ] 三个基础角色账号的 JIT 用户与 Org Role 记录齐全，且已确认 OSS OAuth 不会自动同步 Team 成员。
- [ ] OIDC 安全验收逐项通过：Redirect URI 精确、Scope 含 `openid profile email`、`role_attribute_strict=true`、`allow_assign_grafana_admin=false`、`validate_id_token` + `jwk_set_url`、`use_refresh_token` 有明确选择且验收一致。
- [ ] 隔离账号实验得到"本团队文件夹 200、其他文件夹 403"的完整证据。
- [ ] role-change 后重新登录角色变化，Viewer 的保存操作始终返回 403（从未成功）。
- [ ] 禁用用户后新会话被拒，既有会话行为与配置选择一致。
- [ ] Service Account 最小权限读取 Dashboard JSON 成功，撤销 Token 后返回 401。
- [ ] 我能证明 Viewer 看不到 Dashboard 仍能直接查询数据源，并说清 OSS 的隔离边界。
- [ ] 迁移设计与回退方案已完成，回退路径可执行可验证。

## 九、恢复基线

本课结束前恢复基线：

```bash
bash platform-lgtm/scripts/scenario baseline
bash platform-lgtm/scripts/verify-live-data.sh
curl -sS http://localhost:8081/admin/chaos
```

同时在身份侧确认：

- biz-01 已回到 `business-viewer` 组（重新登录后角色为 Viewer，保存操作 403）；
- 被禁用的用户已重新启用；
- 实验用 Service Account Token 已全部删除；实验创建的 Folder 保留或删除均可，但须与权限矩阵记录一致。

**预期基线**

```json
{"failure_rate":0.0,"min_delay_ms":20,"max_delay_ms":80}
```

核心栈实时性检查与身份叠加层检查通过（Keycloak OIDC 登录成功、Viewer 修改资源返回 403）。保持环境运行即可进入下一课；停止环境用 `platform-lgtm/scripts/stop.sh`，不要自行执行带 `-v` 的删除命令。

## 十、延伸阅读与下一课

- 课程规划第 10 天与第九节"Grafana 权限与身份能力边界"：`docs/14-Grafana可观测全栈培训课程规划.md`
- [Grafana Roles and Permissions](https://grafana.com/docs/grafana/latest/administration/roles-and-permissions/)
- [Grafana Generic OAuth](https://grafana.com/docs/grafana/latest/setup-grafana/configure-access/configure-authentication/generic-oauth/)
- [Grafana Folder Permissions API](https://grafana.com/docs/grafana/latest/developers/http_api/folder_permissions/)
- [Grafana Service Accounts](https://grafana.com/docs/grafana/latest/administration/service-accounts/)
- [Grafana Data Source Permissions](https://grafana.com/docs/grafana/latest/administration/data-source-management/)
- 下一课：[第 11 课：综合故障演练与结业考核](11-综合故障演练与结业考核.md)

完成本课后，你不应只记得"配了 OIDC 登录"，而应能证明：角色从哪里来、权限边界画在哪、谁不能做什么（200/403 证据）、Token 如何撤销，以及为什么藏起仪表板不等于藏起数据。

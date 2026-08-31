#!/usr/bin/env bash
# 启动 LGTM 核心栈（课程规划 5.2 节）
# 用法：bash platform-lgtm/scripts/start.sh
# 版本锁定在 platform-lgtm/.env；身份叠加层用 compose.identity.yaml 另行叠加。
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d --build
echo
docker compose ps
echo

# 宿主侧就绪等待：Loki/Tempo 官方镜像为 distroless，容器内无法做健康检查，
# 只能从宿主机轮询 /ready（其余组件容器内 healthcheck 已覆盖）。
wait_ready() { # wait_ready <名称> <URL> <超时秒>
  echo -n "等待 $1 就绪"
  local deadline=$((SECONDS + $3))
  until curl -sf -o /dev/null "$2"; do
    if ((SECONDS >= deadline)); then
      echo "……超时（$3s）：$1 未就绪，请查看 docker compose logs $1"
      return 1
    fi
    sleep 2
  done
  echo "……就绪"
}

wait_ready Loki http://localhost:3100/ready 120
wait_ready Tempo http://localhost:3200/ready 120
wait_ready Prometheus http://localhost:9090/-/ready 60
wait_ready Grafana http://localhost:3001/api/health 120
wait_ready Alloy http://localhost:12345/-/ready 60
wait_ready 订单前台 http://localhost:8080/health 90
wait_ready 库存服务 http://localhost:8081/health 90

# 预建 3 个空 Team（教程 10 步骤契约）：Grafana OSS 无 Team Provisioning，
# 只能经 API 创建；SRE/业务只读的成员在课堂上由管理员/API 加入，
# 平台管理员 Team 课前按需维护。幂等：已存在则跳过。
# 注意：API 创建者会自动加入 Team，而教程 10 步骤 5 断言 Team 成员列表为空
# （验证 OSS 不会把 Keycloak 组自动同步为 Team 成员），故创建后把 admin 移出。
provision_teams() {
  local team team_id admin_id
  admin_id=$(curl -sf -u admin:admin "http://localhost:3001/api/users/lookup?loginOrEmail=admin" \
    | python3 -c 'import sys,json;print(json.load(sys.stdin).get("id",1))' 2>/dev/null || echo 1)
  while IFS= read -r team; do
    [ -n "$team" ] || continue
    local existing
    existing=$(curl -sf -u admin:admin "http://localhost:3001/api/teams/search?perpage=1000" || echo '{"teams":[]}')
    if printf '%s' "$existing" | grep -qF "\"name\":\"$team\""; then
      echo "Team 已存在：$team"
    elif curl -sf -u admin:admin -H 'Content-Type: application/json' \
        -d "{\"name\":\"$team\"}" http://localhost:3001/api/teams >/dev/null; then
      echo "Team 已创建：$team"
    else
      echo "（提示）Team 创建失败：$team（Grafana API 暂不可用，可稍后手工创建）"
      continue
    fi
    team_id=$(curl -sf -u admin:admin "http://localhost:3001/api/teams/search?perpage=1000" \
      | python3 -c "import sys,json;print(next(t['id'] for t in json.load(sys.stdin)['teams'] if t['name']=='$team'))" 2>/dev/null)
    if [ -n "${team_id:-}" ]; then
      curl -sf -u admin:admin -X DELETE \
        "http://localhost:3001/api/teams/$team_id/members/$admin_id" >/dev/null 2>&1 || true
    fi
  done <<'TEAMS'
平台管理员
SRE
业务只读
TEAMS
}
provision_teams

echo
echo "全栈就绪。执行自检：bash platform-lgtm/scripts/verify-live-data.sh"
echo "身份叠加层（第 10 课）：docker compose -f compose.yaml -f compose.identity.yaml up -d"

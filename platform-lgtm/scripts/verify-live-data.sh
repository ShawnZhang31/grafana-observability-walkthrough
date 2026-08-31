#!/usr/bin/env bash
# 核心栈实时性自检：七项验收（课程规划 5.4 节）
# 用法：./scripts/verify-live-data.sh（每天开场与收尾各执行一次；需处于 baseline 场景）
# 任何一项失败即退出码 1。
set -uo pipefail
cd "$(dirname "$0")/.."

export PROM=http://localhost:9090
export LOKI=http://localhost:3100
export TEMPO=http://localhost:3200
export GRAFANA=http://localhost:3001

PASS=0
FAIL=0
ok() { PASS=$((PASS + 1)); printf '✅ %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '❌ %s\n     %s\n' "$1" "$2"; }

check() { # check <标题> <python代码>；stdout 作为通过详情，异常/断言失败作为失败详情
  local out
  if out=$(python3 -c "$2" 2>&1); then
    ok "$1 — $out"
  else
    bad "$1" "$out"
  fi
}

echo "== LGTM 核心栈实时性自检（baseline 场景） =="
echo

check "1. Prometheus 实时指标（60 秒内速率 > 0）" '
import os, time, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
r = q(f"{os.environ["PROM"]}/api/v1/query?query=" + urllib.parse.quote("rate(demo_http_requests_total[1m])"))
assert r["status"] == "success", r.get("error", "查询失败")
v = sum(float(x["value"][1]) for x in r["data"]["result"])
assert v > 0, "请求速率为 0：k6 未运行或场景处于 no-traffic"
print(f"{v:.2f} req/s")
'

check "2. Loki 实时日志（最新一条距今 < 60 秒）" '
import os, time, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
# 重启后 Loki Ingester 需要短暂预热，重试等待写入恢复
res = []
for _ in range(6):
    now = int(time.time())
    r = q(f"{os.environ["LOKI"]}/loki/api/v1/query_range?query="
          + urllib.parse.quote("{service_name=\"订单前台\"}")
          + f"&start={now-60}&end={now}&limit=1")
    assert r["status"] == "success", r.get("error", "查询失败")
    res = r["data"]["result"]
    if res and res[0].get("values"):
        break
    time.sleep(5)
assert res and res[0].get("values"), "最近 60 秒没有订单前台日志"
line = res[0]["values"][0][1]
print("最新日志：" + line[:50].replace("\n", " "))
'

check "3. Tempo 实时 Trace（最近 2 分钟可搜到）" '
import os, time, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
now = int(time.time())
# Tempo 3.0 起查询入口是 /api/search（/api/v2/search/* 已移除）
r = q(f"{os.environ["TEMPO"]}/api/search?start={now-120}&end={now}&limit=1&q="
      + urllib.parse.quote("{resource.service.name=\"订单前台\"}"))
assert r.get("traces"), "最近 2 分钟没有订单前台 Trace（检查 Alloy 采样与 Tempo 摄入）"
print(f"{len(r["traces"])} 条 Trace")
'

check "4. 日志 → Trace 关联（trace_id 可查回 Tempo）" '
import os, re, time, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
# 重启后 Loki Ingester 需要短暂预热，重试等待写入恢复
res = []
for _ in range(6):
    now = int(time.time())
    r = q(f"{os.environ["LOKI"]}/loki/api/v1/query_range?query="
          + urllib.parse.quote("{service_name=\"订单前台\"}")
          + f"&start={now-120}&end={now}&limit=1")
    res = r["data"]["result"]
    if res and res[0].get("values"):
        break
    time.sleep(5)
assert res and res[0].get("values"), "Loki 无日志"
# Loki 3：trace_id/span_id 是 stream 级 Structured Metadata（字段随流返回）
tid = res[0]["stream"].get("trace_id")
if not tid:
    m = re.search(r"[0-9a-f]{32}", str(res[0]["values"][0][1]))
    tid = m.group(0) if m else None
assert tid, "日志中提取不到 trace_id"
# 日志直达 Loki 无延迟，Trace 经 Alloy batch（2s）后才落 Tempo，轮询等待其可查
import time as _t
found = False
for _ in range(6):
    with urllib.request.urlopen(f"{os.environ["TEMPO"]}/api/v2/traces/{tid}", timeout=10) as resp:
        body = json.load(resp)
    if resp.status == 200 and body.get("trace"):
        found = True
        break
    _t.sleep(2)
assert found, "Tempo 中查不到该 trace_id"
print("trace_id=" + tid)
'

check "5. Prometheus Exemplar + Grafana 三向关联配置" '
import os, time, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
now = int(time.time())
# Prometheus 3 起 query_range 不再携带 Exemplar，专属查询走 /api/v1/query_exemplars
# （Grafana 11+ 同样经由该接口取 Exemplar）
r = q(f"{os.environ["PROM"]}/api/v1/query_exemplars?query="
      + urllib.parse.quote("demo_http_request_duration_seconds_bucket")
      + f"&start={now-300}&end={now}")
n = len(r.get("data") or [])
assert n > 0, "无 Exemplar：确认 exemplar-storage 开启且 TraceID 注入"
ds = open("grafana/provisioning/datasources/datasources.yaml", encoding="utf-8").read()
assert "trace_id" in ds, "Prometheus 数据源未配置 exemplars trace_id"
assert "tracesToLogsV2" in ds, "Tempo 数据源未配置 tracesToLogsV2"
assert "tracesToMetrics" in ds, "Tempo 数据源未配置 tracesToMetrics"
print(f"{n} 组 Exemplar，Grafana 三向关联配置齐全")
'

check "6. Alloy 管道健康（无失败、队列为空）" '
import os, json, urllib.request, urllib.parse
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
def scalar(expr):
    r = q(f"{os.environ["PROM"]}/api/v1/query?query=" + urllib.parse.quote(expr))
    return sum(float(x["value"][1]) for x in r["data"]["result"])
failed = scalar("sum(rate(otelcol_exporter_send_failed_spans_total[5m]))"
                " + sum(rate(otelcol_exporter_send_failed_log_records_total[5m]))")
queue = scalar("sum(otelcol_exporter_queue_size)")
assert failed == 0, f"发送失败速率 = {failed}（Loki/Tempo 停服场景会短暂上升）"
assert queue == 0, f"队列未排空 = {queue}"
print("发送失败 0、队列 0")
'

check "7. Grafana 三个数据源实际查询成功" '
import os, json, base64, urllib.request
payloads = {
    "prometheus": {"queries": [{"refId": "A", "datasource": {"type": "prometheus", "uid": "prometheus"},
                                "expr": "up", "instant": True}]},
    "loki": {"queries": [{"refId": "A", "datasource": {"type": "loki", "uid": "loki"},
                          "expr": "{service_name=\"订单前台\"}", "queryType": "range", "maxDataPoints": 1}]},
    "tempo": {"queries": [{"refId": "A", "datasource": {"type": "tempo", "uid": "tempo"},
                           "queryType": "traceql", "query": "{resource.service.name=\"订单前台\"}", "limit": 1}]},
}
auth = "Basic " + base64.b64encode(b"admin:admin").decode()
for name, p in payloads.items():
    req = urllib.request.Request(f"{os.environ["GRAFANA"]}/api/ds/query",
                                 data=json.dumps(p).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": auth})
    with urllib.request.urlopen(req, timeout=15) as resp:
        assert resp.status == 200, f"{name} 查询失败 HTTP {resp.status}"
print("Prometheus / Loki / Tempo 查询均 200")
'

echo
if [ "$FAIL" -eq 0 ]; then
  echo "自检通过：${PASS}/7 项实时性验收全部通过。"
  exit 0
else
  echo "自检失败：${PASS}/7 通过，${FAIL}/7 失败。先切回 baseline 并运行 ./scripts/scenario baseline。"
  exit 1
fi

#!/usr/bin/env bash
# OpenSearch 选修课程实时性自检：七项验收（需处于 baseline 场景）
# 用法：./scripts/verify-live-data.sh（每天开场与收尾各执行一次）
# 任何一项失败即退出码 1。
set -uo pipefail
cd "$(dirname "$0")/.."

export PROM=http://localhost:9090
export OPENSEARCH=http://localhost:9200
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

echo "== OpenSearch 选修课程实时性自检（baseline 场景） =="
echo

check "1. Prometheus 实时指标（60 秒内速率 > 0）" '
import os, json, urllib.request, urllib.parse
prom = os.environ["PROM"]
def q(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)
r = q(prom + "/api/v1/query?query=" + urllib.parse.quote("rate(demo_http_requests_total[1m])"))
assert r["status"] == "success", r.get("error", "查询失败")
v = sum(float(x["value"][1]) for x in r["data"]["result"])
assert v > 0, "请求速率为 0：k6 未运行或场景处于 no-traffic"
print(str(round(v, 2)) + " req/s")
'

check "2. OpenSearch 实时日志（最近 60 秒有写入）" '
import os, json, urllib.request
op = os.environ["OPENSEARCH"]
data = json.dumps({"query": {"range": {"time": {"gte": "now-60s"}}}}).encode()
req = urllib.request.Request(op + "/logs-otel-v1-*/_count?ignore_unavailable=true&allow_no_indices=true",
                             data=data, headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as r:
    n = json.load(r).get("count", 0)
assert n > 0, "最近 60 秒没有日志写入 logs-otel-v1-*（检查 Data Prepper 与 Collector 日志）"
print(str(n) + " 条日志")
'

check "3. OpenSearch 实时 Trace（最近 2 分钟有 Span）" '
import os, json, urllib.request
op = os.environ["OPENSEARCH"]
data = json.dumps({"query": {"range": {"startTime": {"gte": "now-120s"}}}}).encode()
req = urllib.request.Request(op + "/otel-v1-apm-span-*/_count?ignore_unavailable=true&allow_no_indices=true",
                             data=data, headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as r:
    n = json.load(r).get("count", 0)
assert n > 0, "最近 2 分钟没有 Span 写入 otel-v1-apm-span-*（检查 Trace 管道）"
print(str(n) + " 条 Span")
'

check "4. 日志 → Trace 关联（traceId 可查回 Span 索引）" '
import os, time, json, urllib.request
op = os.environ["OPENSEARCH"]
def count_json(path, payload):
    req = urllib.request.Request(path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r).get("count", 0)
# 最新一条日志（按 time 倒序），提取 traceId
req = urllib.request.Request(op + "/logs-otel-v1-*/_search?ignore_unavailable=true",
                             data=json.dumps({"size": 1, "sort": [{"time": "desc"}], "_source": ["traceId"]}).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as r:
    hits = json.load(r)["hits"]["hits"]
assert hits, "logs-otel-v1-* 无日志"
tid = hits[0]["_source"].get("traceId")
assert tid, "最新日志没有 traceId 字段"
# Span 经 Data Prepper 处理略有延迟，轮询等待其可查
found = False
for _ in range(6):
    if count_json(op + "/otel-v1-apm-span-*/_count?ignore_unavailable=true",
                  {"query": {"term": {"traceId": tid}}}) > 0:
        found = True
        break
    time.sleep(2)
assert found, "Span 索引中查不到该 traceId"
print("traceId=" + tid)
'

check "5. 服务地图已生成（otel-v2-apm-service-map）" '
import os, json, urllib.request
op = os.environ["OPENSEARCH"]
req = urllib.request.Request(op + "/otel-v2-apm-service-map/_count?ignore_unavailable=true&allow_no_indices=true")
with urllib.request.urlopen(req, timeout=10) as r:
    n = json.load(r).get("count", 0)
assert n > 0, "服务地图索引无文档（检查 otel_apm_service_map 处理器）"
print(str(n) + " 条服务关系")
'

check "6. 采集管道健康（Collector/Data Prepper up、无失败、队列空）" '
import os, json, urllib.request, urllib.parse
prom = os.environ["PROM"]
def scalar(expr):
    url = prom + "/api/v1/query?query=" + urllib.parse.quote(expr)
    with urllib.request.urlopen(url, timeout=10) as r:
        d = json.load(r)
    return sum(float(x["value"][1]) for x in d["data"]["result"])
assert scalar("up{job=\"otel-collector\"}") == 1, "otel-collector 未抓取到（up != 1）"
assert scalar("up{job=\"data-prepper\"}") == 1, "data-prepper 未抓取到（up != 1）"
failed = scalar("sum(rate(otelcol_exporter_send_failed_spans_total[5m]))"
                " + sum(rate(otelcol_exporter_send_failed_log_records_total[5m]))")
queue = scalar("sum(otelcol_exporter_queue_size)")
assert failed == 0, "发送失败速率 = " + str(failed) + "（data-prepper-down 场景会短暂上升）"
assert queue == 0, "队列未排空 = " + str(queue)
print("collector/data-prepper up=1，发送失败 0、队列 0")
'

check "7. Grafana 三个数据源健康检查均 200" '
import os, base64, urllib.request, urllib.error
g = os.environ["GRAFANA"]
auth = "Basic " + base64.b64encode(b"admin:admin").decode()
for uid in ["prometheus", "opensearch-logs", "opensearch-traces"]:
    req = urllib.request.Request(g + "/api/datasources/uid/" + uid + "/health", headers={"Authorization": auth})
    try:
        urllib.request.urlopen(req, timeout=20)
    except urllib.error.HTTPError as e:
        raise AssertionError(uid + " 健康检查 HTTP " + str(e.code))
print("Prometheus / OpenSearch 日志 / OpenSearch 链路 均 200")
'

echo
if [ "$FAIL" -eq 0 ]; then
  echo "自检通过：${PASS}/7 项实时性验收全部通过。"
  exit 0
else
  echo "自检失败：${PASS}/7 通过，${FAIL}/7 失败。先切回 baseline 并运行 ./scripts/scenario baseline。"
  exit 1
fi

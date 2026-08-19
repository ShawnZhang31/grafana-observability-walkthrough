#!/usr/bin/env bash
set -euo pipefail

curl -fsS -X POST http://localhost:8081/admin/chaos \
  -H 'Content-Type: application/json' \
  -d '{"failure_rate":0.03,"min_delay_ms":20,"max_delay_ms":80}'
echo ""
echo "已恢复基线：3% 错误率，延迟 20-80ms。"

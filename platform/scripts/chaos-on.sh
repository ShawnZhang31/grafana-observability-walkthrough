#!/usr/bin/env bash
set -euo pipefail

curl -fsS -X POST http://localhost:8081/admin/chaos \
  -H 'Content-Type: application/json' \
  -d '{"failure_rate":0.35,"min_delay_ms":500,"max_delay_ms":1200}'
echo ""
echo "已注入故障：35% 错误率，延迟 500-1200ms。"

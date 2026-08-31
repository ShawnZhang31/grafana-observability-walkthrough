import http from 'k6/http';
import { check, sleep } from 'k6';

// 流量节奏由订单前台的 /admin/scenario 档位驱动（scripts/scenario 控制）：
// baseline 6 RPS、burst 30 RPS、no-traffic 0 RPS。
// 单 VU 串行即可覆盖 0—30 RPS：每次 iteration 先读档位，再决定发不发请求、睡多久。
export const options = {
  scenarios: {
    continuous_traffic: {
      executor: 'constant-vus',
      vus: 1,
      duration: '720h',
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<3000'],
  },
};

const products = ['BOOK-001', 'PHONE-002', 'LAPTOP-003', 'CABLE-004'];
const target = __ENV.TARGET_URL || 'http://frontend:8000';

export default function () {
  // 读取当前流量档位；档位接口本身故障时按基线 6 RPS 继续，保证流量不中断
  let rps = 6;
  try {
    const st = http.get(`${target}/admin/scenario`, { timeout: '2s' });
    rps = Number(st.json().rps || 6);
  } catch (e) {
    // 忽略档位读取失败，按基线发请求
  }

  if (rps <= 0) {
    // no-traffic 场景：不产生业务请求，30 秒后重新检查档位
    sleep(30);
    return;
  }

  const sku = products[Math.floor(Math.random() * products.length)];
  const response = http.post(`${target}/api/checkout?sku=${sku}`, null, {
    tags: { business_api: '结算' },
  });

  check(response, {
    '请求为成功或预期的故障注入': (r) => r.status === 201 || r.status === 503,
  });

  sleep(1 / rps);
}

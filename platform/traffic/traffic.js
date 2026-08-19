import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: {
    continuous_traffic: {
      executor: 'constant-arrival-rate',
      rate: 6,
      timeUnit: '1s',
      duration: '720h',
      preAllocatedVUs: 5,
      maxVUs: 30,
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<1500'],
  },
};

const products = ['BOOK-001', 'PHONE-002', 'LAPTOP-003', 'CABLE-004'];

export default function () {
  const target = __ENV.TARGET_URL || 'http://frontend:8000';
  const sku = products[Math.floor(Math.random() * products.length)];
  const response = http.post(`${target}/api/checkout?sku=${sku}`, null, {
    tags: { business_api: '结算' },
  });

  check(response, {
    '请求为成功或预期的故障注入': (r) => r.status === 201 || r.status === 503,
  });
}

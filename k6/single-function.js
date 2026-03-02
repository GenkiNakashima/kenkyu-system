import http from 'k6/http';
import { check } from 'k6';

export const options = {
  vus: 1,
  iterations: 1,
  thresholds: {
    http_req_failed: ['rate<0.01'], // 失敗率 < 1%
    http_req_duration: ['p(95)<500'], // 95% が 500ms 未満
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:5000';

export default function () {
  const res = http.get(`${BASE_URL}/`);
  check(res, {
    'status is 200': (r) => r.status === 200,
    'has html': (r) => String(r.headers['Content-Type'] || '').includes('text/html'),
  });
}



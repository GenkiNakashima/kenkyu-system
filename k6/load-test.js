import http from 'k6/http';
import { check, sleep } from 'k6';

// プロファイル別の想定同時アクセス数（目安）
// - small: 小規模クラス/演習（同時 ~30）
// - medium: 通常授業/ラボ（同時 ~100）
// - peak: 定期試験/一斉アクセス（同時 ~300）
const PROFILE = __ENV.PROFILE || 'medium';
const profiles = {
  small:  { target: 30,  warmup: '30s', steady: '3m',  p95: 800 },
  medium: { target: 100, warmup: '1m',  steady: '5m',  p95: 800 },
  peak:   { target: 300, warmup: '2m',  steady: '10m', p95: 1200 },
};
const cfg = profiles[PROFILE] || profiles.medium;

export const options = {
  stages: [
    { duration: cfg.warmup, target: Math.ceil(cfg.target / 2) }, // ウォームアップ
    { duration: '30s',      target: cfg.target },                 // 目標到達
    { duration: cfg.steady, target: cfg.target },                 // 定常負荷
    { duration: '45s',      target: 0 },                          // クールダウン
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],             // 失敗率 < 1%
    http_req_duration: [`p(95)<${cfg.p95}`],    // プロファイル別 p95 目標
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:5000';

export default function () {
  const res = http.get(`${BASE_URL}/`);
  check(res, {
    'status is 200': (r) => r.status === 200,
  });
  // ブラウジングの人間らしさを模すための短い待機（平均 ~250ms）
  sleep(Math.random() * 0.5);
}



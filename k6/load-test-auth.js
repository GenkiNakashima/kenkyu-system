import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';

// プロファイル別の想定同時アクセス数
const PROFILE = __ENV.PROFILE || 'medium';
const profiles = {
  small:  { target: 30,  warmup: '30s', steady: '3m',  p95: 1000 },
  medium: { target: 100, warmup: '1m',  steady: '5m',  p95: 1000 },
  peak:   { target: 300, warmup: '2m',  steady: '10m', p95: 1500 },
};
const cfg = profiles[PROFILE] || profiles.medium;

export const options = {
  stages: [
    { duration: cfg.warmup, target: Math.ceil(cfg.target / 2) },
    { duration: '30s',      target: cfg.target },
    { duration: cfg.steady, target: cfg.target },
    { duration: '45s',      target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: [`p(95)<${cfg.p95}`],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:5000';
// テスト用のコードサンプルIDと問題インデックス（事前に準備が必要）
const TEST_CODE_SAMPLE_ID = parseInt(__ENV.TEST_CODE_SAMPLE_ID || '1');
const TEST_QUESTION_INDEX = parseInt(__ENV.TEST_QUESTION_INDEX || '0');
const TOTAL_ITERATIONS = parseInt(__ENV.TOTAL_ITERATIONS || '5'); // 問題の総イテレーション数（デフォルト5）

// --- サーバーの限界性能記録用メトリクス（エラーを分類して記録） ---
// ステータスコード別のエラーカウンター（サーバーの限界性能を記録）
const errorStatus4xx = new Counter('server_limit_errors_4xx');  // クライアントエラー（サーバーの限界）
const errorStatus5xx = new Counter('server_limit_errors_5xx');  // サーバーエラー（サーバーの限界）
const errorTimeout = new Counter('server_limit_errors_timeout'); // タイムアウト（サーバーの限界）
const errorConnection = new Counter('server_limit_errors_connection'); // 接続エラー（サーバーの限界）

// エラーの発生タイミングを記録（トレンド）
const trendErrorTime = new Trend('server_limit_error_timing'); // エラー発生時の経過時間

// --- ヘルパー関数: リクエストIDの生成 ---
function generateRequestId(vuId, step) {
  // リクエストを一意に識別するIDを生成
  // 形式: VU{vuId}_STEP{step}_{timestamp}_{random}
  const timestamp = Date.now();
  const random = Math.floor(Math.random() * 10000);
  return `VU${vuId}_STEP${step}_${timestamp}_${random}`;
}

// --- ヘルパー関数: エラーを「サーバーの限界性能」として記録 ---
function recordServerLimitError(response, errorType, testStartTime) {
  // エラーが発生した場合、それを「サーバーの限界性能」として記録
  // これはサーバーの設定を変えるのではなく、そのサーバーの限界性能であることを記録する
  
  const elapsedTime = Date.now() - testStartTime;
  trendErrorTime.add(elapsedTime);
  
  if (response) {
    const status = response.status;
    if (status >= 400 && status < 500) {
      errorStatus4xx.add(1);
    } else if (status >= 500) {
      errorStatus5xx.add(1);
    }
    
    // タイムアウトや接続エラーの判定
    if (response.timings && response.timings.duration >= 30000) {
      errorTimeout.add(1);
    }
  } else {
    // レスポンスが取得できなかった場合（接続エラーなど）
    errorConnection.add(1);
  }
}

// --- ヘルパー関数: リクエストにログ突き合わせ用のタグを付与 ---
function createRequestTags(requestId, step, url, vuId) {
  return {
    name: step,
    request_id: requestId,  // ログ突き合わせ用の一意ID
    url: url,               // リクエストURL
    vu_id: vuId.toString(), // 仮想ユーザーID
    timestamp: new Date().toISOString(), // ISO形式のタイムスタンプ
  };
}

// CSRFトークンとセッションクッキーを取得する関数
function getCSRFContext(url, vuId, testStartTime) {
  const requestId = generateRequestId(vuId, 'get_csrf');
  const res = http.get(url, {
    tags: createRequestTags(requestId, 'Get_CSRF_Token', url, vuId)
  });
  
  if (res.status !== 200) {
    recordServerLimitError(res, 'csrf_get_failed', testStartTime);
    return null;
  }
  
  const csrfMatch = res.body.match(/<input[^>]*name="csrf_token"[^>]*value="([^"]+)"[^>]*>/i);
  if (!(csrfMatch && csrfMatch[1])) {
    recordServerLimitError(res, 'csrf_token_missing', testStartTime);
    return null;
  }
  return { token: csrfMatch[1], cookies: res.cookies };
}

// 新規登録
function registerUser(vuId, testStartTime) {
  const username = `testuser_${vuId}_${Date.now()}`;
  const email = `test_${vuId}_${Date.now()}@example.com`;
  const password = 'testpass123';
  
  // 登録フォームを取得してCSRFトークンを取得
  const registerUrl = `${BASE_URL}/auth/register`;
  const csrfContext = getCSRFContext(registerUrl, vuId, testStartTime);
  
  if (!csrfContext) {
    console.error(`[VU ${vuId}] CSRFトークンの取得に失敗しました`);
    return null;
  }
  
  // 新規登録リクエスト
  const requestId = generateRequestId(vuId, 'register');
  const registerData = {
    username: username,
    email: email,
    password: password,
    password2: password,
    is_admin: false,
    csrf_token: csrfContext.token,
  };
  
  const registerRes = http.post(registerUrl, registerData, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    cookies: csrfContext.cookies,
    tags: createRequestTags(requestId, 'Post_Register', registerUrl, vuId)
  });
  
  const registerSuccess = check(registerRes, {
    'register status is 200 or 302': (r) => r.status === 200 || r.status === 302,
  });
  
  if (!registerSuccess) {
    recordServerLimitError(registerRes, 'register_failed', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId}] 新規登録に失敗しました. Status: ${registerRes.status}`);
    // デバッグ: レスポンスボディを出力（エラー原因の特定用）
    if (registerRes.body) {
      const errorMatch = registerRes.body.match(/<div[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/div>/i) || 
                         registerRes.body.match(/<span[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/span>/i);
      if (errorMatch) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId}] エラーメッセージ: ${errorMatch[1]}`);
      }
    }
    return null;
  }
  
  return { username, password, cookies: registerRes.cookies };
}

// ログイン
function loginUser(username, password, vuId, testStartTime) {
  const loginUrl = `${BASE_URL}/auth/login`;
  const csrfContext = getCSRFContext(loginUrl, vuId, testStartTime);
  
  if (!csrfContext) {
    console.error(`[VU ${vuId}] CSRFトークンの取得に失敗しました`);
    return null;
  }
  
  const requestId = generateRequestId(vuId, 'login');
  const loginData = {
    username: username,
    password: password,
    remember_me: false,
    csrf_token: csrfContext.token,
  };
  
  const loginRes = http.post(loginUrl, loginData, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    cookies: csrfContext.cookies,
    tags: createRequestTags(requestId, 'Post_Login', loginUrl, vuId)
  });
  
  const loginSuccess = check(loginRes, {
    'login status is 200 or 302': (r) => r.status === 200 || r.status === 302,
  });
  
  if (!loginSuccess) {
    recordServerLimitError(loginRes, 'login_failed', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId}] ログインに失敗しました. Status: ${loginRes.status}`);
    // デバッグ: レスポンスボディを出力（エラー原因の特定用）
    if (loginRes.body) {
      const errorMatch = loginRes.body.match(/<div[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/div>/i) || 
                         loginRes.body.match(/<span[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/span>/i) ||
                         loginRes.body.match(/<div[^>]*class="[^"]*alert[^"]*"[^>]*>([^<]+)<\/div>/i);
      if (errorMatch) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId}] エラーメッセージ: ${errorMatch[1]}`);
      }
      // ログイン失敗の場合は、登録が成功したかどうかも確認
      if (loginRes.body.includes('ユーザー名') || loginRes.body.includes('パスワード')) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId}] ログインフォームが検出されました - 認証失敗の可能性`);
      }
    }
    return null;
  }
  
  return loginRes.cookies;
}

// 問題解答
function submitAnswer(cookies, codeSampleId, questionIndex, vuId, testStartTime) {
  const answerUrl = `${BASE_URL}/check_answer`;
  const requestId = generateRequestId(vuId, 'answer');
  const answerData = JSON.stringify({
    question_index: questionIndex,
    user_answer: '42', // テスト用の回答
    iteration: 1,
    code_sample_id: codeSampleId,
  });
  
  const answerRes = http.post(answerUrl, answerData, {
    headers: {
      'Content-Type': 'application/json',
    },
    cookies: cookies,
    tags: createRequestTags(requestId, 'Post_Answer', answerUrl, vuId)
  });
  
  const success = check(answerRes, {
    'answer status is 200': (r) => r.status === 200,
    'answer has response': (r) => r.body.length > 0,
  });
  
  if (!success) {
    recordServerLimitError(answerRes, 'answer_failed', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId}] 問題解答に失敗しました. Status: ${answerRes.status}`);
  }
  
  return success;
}

export default function () {
  // テスト開始時刻を記録（エラー発生タイミングの記録用）
  const testStartTime = Date.now();
  const vuId = __VU; // 仮想ユーザーID
  
  // シナリオ1: 新規登録 → ログイン → 問題解答
  const userInfo = registerUser(vuId, testStartTime);
  if (!userInfo) {
    // エラーはregisterUser内で記録済み
    return;
  }
  
  sleep(0.5);
  
  // ログイン
  const cookies = loginUser(userInfo.username, userInfo.password, vuId, testStartTime);
  if (!cookies) {
    // エラーはloginUser内で記録済み
    return;
  }
  
  sleep(0.5);
  
  // 問題解答
  const answerSuccess = submitAnswer(cookies, TEST_CODE_SAMPLE_ID, TEST_QUESTION_INDEX, vuId, testStartTime);
  // エラーはsubmitAnswer内で記録済み
  
  sleep(Math.random() * 1.0 + 0.5); // 1.0-1.5秒の待機
}


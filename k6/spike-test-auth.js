import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend, Rate } from 'k6/metrics';

// --- 設定 ---
// 環境変数から値を取得、なければデフォルト値を使用
const VU_COUNT = parseInt(__ENV.VU_COUNT || '100'); // 同時接続数
const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:5000';
const TEST_CODE_SAMPLE_ID = parseInt(__ENV.TEST_CODE_SAMPLE_ID || '1'); // 存在するCodeSample ID
const TEST_QUESTION_INDEX = parseInt(__ENV.TEST_QUESTION_INDEX || '0');
const TOTAL_ITERATIONS = parseInt(__ENV.TOTAL_ITERATIONS || '5'); // 問題の総イテレーション数（デフォルト5）
const REQUEST_TIMEOUT = '30s'; // リクエストのタイムアウト

// --- メトリクス定義 ---
// 1. カウンター: 何回失敗したか（実数で把握したい）
const errorCsrf = new Counter('errors_csrf_token');    // CSRFトークンが見つからなかった
const errorRegister = new Counter('errors_register');  // 登録失敗
const errorLogin = new Counter('errors_login');        // ログイン失敗
const errorAnswer = new Counter('errors_answer');      // 解答送信失敗

// 2. トレンド: 処理にかかった時間（平均、95%タイル等を知りたい）
const trendRegister = new Trend('duration_register');
const trendLogin = new Trend('duration_login');
const trendAnswer = new Trend('duration_answer');

// 3. レート: 成功率（%で把握したい）
const rateRegister = new Rate('rate_register_success');
const rateLogin = new Rate('rate_login_success');
const rateAnswer = new Rate('rate_answer_success');

// 4. サーバーの限界性能記録用メトリクス（エラーを分類して記録）
// ステータスコード別のエラーカウンター（サーバーの限界性能を記録）
const errorStatus4xx = new Counter('server_limit_errors_4xx');  // クライアントエラー（サーバーの限界）
const errorStatus5xx = new Counter('server_limit_errors_5xx');  // サーバーエラー（サーバーの限界）
const errorTimeout = new Counter('server_limit_errors_timeout'); // タイムアウト（サーバーの限界）
const errorConnection = new Counter('server_limit_errors_connection'); // 接続エラー（サーバーの限界）

// エラーの発生タイミングを記録（トレンド）
const trendErrorTime = new Trend('server_limit_error_timing'); // エラー発生時の経過時間

// --- オプション ---
export const options = {
  // スパイクテスト用の実行プラン
  scenarios: {
    spike_rush: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '1s', target: VU_COUNT },  // 1秒以内に100人がアクセス
        { duration: '30s', target: VU_COUNT },  // 30秒間、100人が問題を解き続ける
        { duration: '10s', target: 0 },         // 終了処理
      ],
      gracefulRampDown: '30s',
    },
  },
  // 合否判定基準（CI/CD用）
  thresholds: {
    'http_req_failed': ['rate<0.05'], // HTTPエラーは5%未満であること
    'rate_register_success': ['rate>0.95'], // 登録成功率は95%以上
    'duration_register': ['p(95)<3000'],    // 登録処理の95%は3秒以内に終わること
  },
};

// --- ヘルパー関数: CSRFトークンの抽出 ---
function getCsrfToken(responseBody) {
  // Flask-WTFのデフォルト出力パターンにマッチさせる
  // 複数のパターンに対応（HTMLの属性順序が異なる場合にも対応）
  // パターン1: <input type="hidden" name="csrf_token" value="xxxx" id="csrf_token">
  // パターン2: <input id="csrf_token" name="csrf_token" type="hidden" value="xxxx">
  // パターン3: <input name="csrf_token" value="xxxx" type="hidden">
  
  // より柔軟な正規表現（属性の順序に依存しない）
  const patterns = [
    /<input[^>]*name=["']csrf_token["'][^>]*value=["']([^"']+)["']/i,
    /<input[^>]*value=["']([^"']+)["'][^>]*name=["']csrf_token["']/i,
    /name=["']csrf_token["'][^>]*value=["']([^"']+)["']/i,
    /value=["']([^"']+)["'][^>]*name=["']csrf_token["']/i,
  ];
  
  for (const pattern of patterns) {
    const match = responseBody.match(pattern);
    if (match && match[1]) {
      return match[1];
    }
  }
  
  return null;
}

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
    // request_id: requestId,  // ログ突き合わせ用の一意ID
    // url: url,               // リクエストURL
    // vu_id: vuId.toString(), // 仮想ユーザーID
    // timestamp: new Date().toISOString(), // ISO形式のタイムスタンプ
  };
}

// --- メインシナリオ ---
export default function () {
  // テスト開始時刻を記録（エラー発生タイミングの記録用）
  const testStartTime = Date.now();
  
  // ユニークなユーザー情報の生成
  const vuId = __VU;
  const uniqueId = `${Date.now()}_${vuId}`;
  const username = `k6user_${uniqueId}`;
  const email = `k6user_${uniqueId}@example.com`;
  const password = 'password123';

  // Jar（Cookie管理）はk6が自動で行うため、明示的な保存は不要。
  // ただし、同じVU内でセッションは維持される。

  // ==========================================
  // Step 1: 登録画面を開いてCSRFトークンを取得
  // ==========================================
  const requestId1 = generateRequestId(vuId, '01');
  const registerPageUrl = `${BASE_URL}/auth/register`;
  let res = http.get(registerPageUrl, {
    tags: createRequestTags(requestId1, '01_Get_Register_Page', registerPageUrl, vuId)
  });

  let csrfToken = getCsrfToken(res.body);
  
  // 失敗チェック: トークンが取れなかったらログを出して終了
  if (!check(res, {
    'Register Page OK': (r) => r.status === 200,
    'CSRF Token Found': () => csrfToken !== null,
  })) {
    errorCsrf.add(1);
    // エラーを「サーバーの限界性能」として記録
    recordServerLimitError(res, 'csrf_token_missing', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId1}] CSRF Token missing. Status: ${res.status}`);
    // エラー時のHTML構造を知りたい場合、以下をコメントアウト解除
    // console.log(res.body); 
    return; // ここで離脱
  }

  sleep(1); // 人間らしさ（思考時間）

  // ==========================================
  // Step 2: ユーザー登録実行 (POST)
  // ==========================================
  const requestId2 = generateRequestId(vuId, '02');
  res = http.post(registerPageUrl, {
    csrf_token: csrfToken,
    username: username,
    email: email,
    password: password,
    password2: password, // Flask側のフォーム定義に合わせる（password2が正しいフィールド名）
  }, {
    tags: createRequestTags(requestId2, '02_Post_Register', registerPageUrl, vuId)
  });

  trendRegister.add(res.timings.duration);

  // 成功判定: リダイレクト(302) または 200で成功メッセージ
  let success = check(res, {
    'Register Status 200/302': (r) => r.status === 200 || r.status === 302,
    // ログインページにリダイレクトされたか？URLなどで判断
    'Redirected to Login': (r) => r.url.includes('/login') || r.body.includes('Login')
  });

  if (!success) {
    errorRegister.add(1);
    rateRegister.add(0);
    // エラーを「サーバーの限界性能」として記録
    recordServerLimitError(res, 'register_failed', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId2}] Register Failed. Status: ${res.status}`);
    // デバッグ: レスポンスボディを出力（エラー原因の特定用）
    if (res.body) {
      const errorMatch = res.body.match(/<div[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/div>/i) || 
                         res.body.match(/<span[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/span>/i);
      if (errorMatch) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId2}] Error message: ${errorMatch[1]}`);
      }
    }
    return;
  }
  rateRegister.add(1);

  sleep(1);

  // ==========================================
  // Step 3: ログイン画面を開いて新しいCSRFトークンを取得
  // (登録後にリダイレクトされているが、念のため明示的に取得)
  // ==========================================
  const requestId3 = generateRequestId(vuId, '03');
  const loginPageUrl = `${BASE_URL}/auth/login`;
  res = http.get(loginPageUrl, {
    tags: createRequestTags(requestId3, '03_Get_Login_Page', loginPageUrl, vuId)
  });
  
  csrfToken = getCsrfToken(res.body); // ログイン用の新しいトークン

  if (!csrfToken) {
    errorCsrf.add(1);
    // エラーを「サーバーの限界性能」として記録
    recordServerLimitError(res, 'csrf_token_missing', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId3}] Login CSRF Missing. Status: ${res.status}`);
    return;
  }

  // ==========================================
  // Step 4: ログイン実行 (POST)
  // ==========================================
  const requestId4 = generateRequestId(vuId, '04');
  res = http.post(loginPageUrl, {
    csrf_token: csrfToken,
    username: username, // 登録したユーザー名
    password: password,
  }, {
    tags: createRequestTags(requestId4, '04_Post_Login', loginPageUrl, vuId)
  });

  trendLogin.add(res.timings.duration);

  success = check(res, {
    'Login Status 200/302': (r) => r.status === 200 || r.status === 302,
    // ログイン後のマイページやトップページにいるか
    'Logged In': (r) => !r.body.includes('Login') // 簡易判定
  });

  if (!success) {
    errorLogin.add(1);
    rateLogin.add(0);
    // エラーを「サーバーの限界性能」として記録
    recordServerLimitError(res, 'login_failed', testStartTime);
    console.error(`[VU ${vuId}] [RequestID: ${requestId4}] Login Failed. Status: ${res.status}`);
    // デバッグ: レスポンスボディを出力（エラー原因の特定用）
    if (res.body) {
      const errorMatch = res.body.match(/<div[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/div>/i) || 
                         res.body.match(/<span[^>]*class="[^"]*error[^"]*"[^>]*>([^<]+)<\/span>/i) ||
                         res.body.match(/<div[^>]*class="[^"]*alert[^"]*"[^>]*>([^<]+)<\/div>/i);
      if (errorMatch) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId4}] Error message: ${errorMatch[1]}`);
      }
      // ログイン失敗の場合は、登録が成功したかどうかも確認
      if (res.body.includes('ユーザー名') || res.body.includes('パスワード')) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId4}] Login form detected - possible authentication failure`);
      }
    }
    return;
  }
  rateLogin.add(1);

  sleep(1);

  // ==========================================
  // Step 5: 30秒間問題を解き続ける
  // ==========================================
  // 一度ログインした後、30秒間問題を解き続ける
  // k6のシナリオ設定で30秒間実行されるため、このループは各VUが30秒間実行し続ける
  let iteration = 1;
  const startAnswerTime = Date.now();
  const answerDuration = 30000; // 30秒（ミリ秒）
  
  while ((Date.now() - startAnswerTime) < answerDuration) {
    const requestId5 = generateRequestId(vuId, `05_${iteration}`);
    const answerUrl = `${BASE_URL}/check_answer`;
    // iterationを1〜TOTAL_ITERATIONSの範囲に収める（剰余演算で循環）
    const validIteration = ((iteration - 1) % TOTAL_ITERATIONS) + 1;
    const payload = JSON.stringify({
      question_index: TEST_QUESTION_INDEX,
      user_answer: "10, 20", // テスト用のダミー回答
      iteration: validIteration,
      code_sample_id: TEST_CODE_SAMPLE_ID
    });

    const params = {
      headers: {
        'Content-Type': 'application/json',
        // Flask-WTFがJSONリクエストのCSRFをヘッダーで要求する場合:
        'X-CSRFToken': csrfToken, 
      },
      tags: createRequestTags(requestId5, '05_Post_Answer', answerUrl, vuId)
    };

    res = http.post(answerUrl, payload, params);

    trendAnswer.add(res.timings.duration);

    success = check(res, {
      'Answer Status 200': (r) => r.status === 200,
      'Correct JSON': (r) => r.body.includes('is_correct')
    });

    if (!success) {
      errorAnswer.add(1);
      rateAnswer.add(0);
      // エラーを「サーバーの限界性能」として記録
      recordServerLimitError(res, 'answer_failed', testStartTime);
      // 失敗時はレスポンスボディを見てみる（デバッグ用）
      console.error(`[VU ${vuId}] [RequestID: ${requestId5}] Answer Failed. Status: ${res.status}`);
      if (res.status === 500) {
        console.error(`[VU ${vuId}] [RequestID: ${requestId5}] Server Error on Answer`);
      }
    } else {
      rateAnswer.add(1);
    }
    
    iteration++;
    sleep(0.5); // 各解答の間に少し待機（サーバーへの負荷を分散）
  }
}


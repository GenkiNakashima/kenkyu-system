# C学習支援システム - 設計仕様書 / README

## 概要
本システムは、管理者が登録した C 言語コードを実際にコンパイル・実行して得られる実行ログを解析し、その結果から自動で設問を生成・出題する学習支援 Web アプリケーションです。学習者はブラウザ上で問題に回答し、正誤や部分正解のフィードバックを受けながら進めます。回答履歴や進捗はデータベースに保存され、管理者は各種統計画面や CSV エクスポートから学習状況を把握できます。

- フレームワーク: Flask (Python)
- DB: SQLite (開発既定) / 任意の RDBMS
- 認証: Flask-Login + 独自 `auth` Blueprint
- UI: Jinja2 テンプレート (`templates/`)、静的アセットは `static/`


## 主な機能
- 管理者
  - C コード登録とインポート (整形・マクロ位置解析・実行・問題生成を一括処理)
  - 生成問題の DB 保存、ユーザー回答の集計、各種統計画面の閲覧
  - CSV エクスポート (`static/exports/` に出力)
- 学習者
  - ログイン／プロフィール
  - コードサンプルごとの問題に回答
  - 変数ごとの部分正解フィードバック (配列も対応)
  - 進捗可視化 (正答率／最新回答／サンプルごとの進捗)


## アーキテクチャ
- アプリエントリ: `app.py`
  - アプリケーションファクトリ `create_app`
  - DB 初期化、`auth` Blueprint 登録、ログインマネージャ設定
  - トップ/学習/管理/統計などの各種ルート定義
- データモデル: `models.py` (SQLAlchemy)
  - `User`: 認証・権限 (管理者フラグ)・作成日時
  - `CodeSample`: 登録コードとメタデータ、`Question` とのリレーション
  - `Question`: 生成設問、種類・行番号・変数・ループ情報(JSON)
  - `Answer`: 回答履歴、部分正解情報(JSON)・反復回数・挑戦回数
  - `UserProgress`: サンプル単位の進捗、変数ごとの進捗(JSON)
- 設定: `config.py`
  - `Development/Testing/Production` 設定クラス
  - `SQLALCHEMY_DATABASE_URI`, `SECRET_KEY` などを環境変数で上書き可能
- フォーム: `forms.py`
  - `LoginForm`, `RegistrationForm`, `CodeSampleForm`, `SearchForm`
- 認証: `auth.py` (Blueprint)
  - ログイン／ログアウト／ユーザー登録／プロフィール
- C 実行/解析/問題生成:
  - `parse_output.py`: 実行ログ→JSON 解析、実行データ永続化
  - `generate_questions.py`: 実行データとパターンから問題生成・DB 保存
  - `code_clean.py`: 授業向けに見やすいコードへ整形（コメント/行マッピング）
  - `c_parser.py`: マクロ位置特定
  - `compile.py`: C コンパイル・実行（サンプル実装）
- Web/UI:
  - テンプレート: `templates/` 以下 (トップ、問題、結果、管理、統計、エラー)
  - 静的: `static/css`, `static/js`, `static/exports`
- JSON 永続化: `json/`
  - `generated_questions.json`（生成設問のキャッシュ）
  - `execution_data.json`（実行ログ解析の結果）


## データフロー
1) 管理者がコードを `admin/input` から登録
- コード整形（`create_user_friendly_code`）→ マクロ位置特定（`determine_macro_locations`）
- 実行（`compile_and_run_c_program`）→ 実行ログ解析（`parse_output_to_json`）→ JSON 保存
- 問題生成（`generate_questions`）→ JSON 保存 + DB 保存

2) 学習者が問題に回答
- `/check_answer` が DB もしくは JSON の問題を参照
- ループ問題は `loop_info` の `all_iterations` を用い、反復回ごとに変数別の正解を照合
- 配列/数値フォーマット差異を吸収しつつ、変数単位の部分正解を判定
- 結果（正誤／部分正解内訳）を返却し、`Answer` に保存

3) 進捗集計/可視化
- トップや統計画面で `UserProgress`/`Answer` を集計
- Seaborn/Matplotlib による図表生成（日本語フォント設定あり）
- CSV エクスポートは `static/exports/` に保存


## 代表的なルート
- `/` トップ: 最近のコードサンプル、学習者の進捗を表示
- `/auth/*` 認証系: ログイン/登録/プロフィール
- `/admin/input` 管理用: コード入力（整形・実行・解析・生成・保存を一括）
- `/check_answer` POST: 回答判定（部分正解対応、回答履歴保存）
- `/next_iteration` POST: ループ問題の次反復データを取得
- その他: 統計/管理画面（`templates/admin/`）や学習画面（`templates/questions.html` 等）

## API リファレンス
### 共通
- ベース URL: `http://<host>:<port>`
- 認証: セッションクッキー（Flask-Login）
- ヘッダー: `Content-Type: application/json`（JSON API）

### POST `/check_answer`
学習者の回答を評価し、正誤と部分正解内訳を返します。学習者ログイン必須。

リクエスト（例）:
```json
{
  "question_index": 0,
  "user_answer": "42, 7",
  "iteration": 1,
  "code_sample_id": 12
}
```

レスポンス（成功 200 の例）:
```json
{
  "is_correct": false,
  "correct_answer": "42, 6",
  "partial_correct_info": {
    "x": { "user_value": "42", "correct_value": "42", "is_correct": true },
    "y": { "user_value": "7",  "correct_value": "6",  "is_correct": false }
  }
}
```

エラー:
- 400: `{"error": "Invalid iteration"}` などの入力不正
- 500: `{"error": "..."}` サーバ内部エラー

備考:
- ループ問題は `loop_info.all_iterations` を用いて `iteration` 番目の正解と比較します。
- 配列回答は `"[1, 2, 3]"` のような表現にも対応（空白・括弧を吸収）。

### POST `/next_iteration`
ループ問題の次反復のデータを返す補助 API。学習者ログイン必須。

リクエスト（例）:
```json
{
  "iteration": 1,
  "line": 23,
  "code_sample_id": 12
}
```

レスポンス（成功 200 の例 概要）:
```json
{
  "iteration": 2,
  "variables": [
    { "variable": "i", "value": 2 },
    { "variable": "sum", "value": 45 }
  ],
  "has_next": true
}
```

エラー:
- 400: 入力不正
- 500: サーバ内部エラー

### 管理画面関連（HTML）
- GET `/admin/input`: フォーム表示（管理者のみ）
- POST `/admin/input`: コード登録→整形→実行→解析→設問生成→DB 保存（管理者のみ）

### 認証（HTML）
- GET/POST `/auth/login`, `/auth/register`
- GET `/auth/logout`, `/auth/profile`

※ 追加の統計/管理エンドポイントは `templates/admin/` に対応するビューを参照してください。

## 画面遷移図
Mermaid 表記（GitHub 等で可視化可能）:
```mermaid
flowchart TD
    A[未ログイン] -->|ログイン| B[学習者トップ /]
    A -->|管理者ログイン| C[管理トップ]

    C --> D[コード入力 /admin/input]
    D --> E[実行/解析/生成 完了]
    E --> C

    B --> F[サンプル選択/問題画面]
    F -->|回答 POST /check_answer| F
    F -->|ループ次へ POST /next_iteration| F
    F --> G[結果/進捗表示]

    C --> H[統計/エクスポート]
```

ASCII 版（簡易）:
```
未ログイン --ログイン--> 学習者トップ(/)
未ログイン --管理者ログイン--> 管理トップ

管理トップ --> コード入力(/admin/input) --実行/解析/生成--> 管理トップ

学習者トップ --> 問題画面 --/check_answer--> 問題画面
問題画面 --/next_iteration--> 問題画面 --> 結果/進捗

管理トップ --> 統計/エクスポート
```


## データモデル（抜粋）
- `User(id, username, email, password_hash, is_admin, created_at, ...)`
- `CodeSample(id, title, description, code, created_by, created_at, ...)`
- `Question(id, code_sample_id, question_text, correct_answer, question_type, line_number, variables(JSON), loop_info(JSON))`
- `Answer(id, user_id, question_id, code_sample_id, user_answer, correct_answer, is_correct, iteration, attempt_count, partial_correct_info(JSON), created_at, ...)`
- `UserProgress(id, user_id, code_sample_id, completed, correct_count, total_questions, last_accessed, variable_progress(JSON))`


## セットアップ
### 必要要件
- Python 3.10+
- C コンパイラ (gcc/clang)

### 依存関係のインストール
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

`requirements.txt`には以下の主要パッケージが含まれています:
- Flask関連: Flask, Flask-Login, Flask-SQLAlchemy, Flask-WTF
- SQLAlchemy, WTForms
- データ分析・可視化: pandas, matplotlib, seaborn
- C言語パーサー: pycparser

### 環境変数
- `SECRET_KEY`: Flask セッション鍵
- `DATABASE_URL`: 例 `sqlite:///app.db`（既定）/ `postgresql://user:pass@host/db`
- `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`: 初期管理者用

### DB 初期化
```python
# 対話モード/スクリプトで
from app import create_app
from models import db
app = create_app('development')
with app.app_context():
    db.create_all()
```

### 起動
```bash
export FLASK_APP=run.py
flask run  # または python run.py
```
アクセス: `http://127.0.0.1:5000`


## 運用フロー（管理者）
1) 管理者でログイン → 管理画面 `admin/input` へ
2) C コード、タイトル、説明を入力 → 送信
3) 実行/解析/生成完了後、自動で `CodeSample` と `Question` が保存
4) 学習者が解答 → `Answer`/`UserProgress` に蓄積
5) 統計ページ/CSV エクスポートで学習状況を確認


## エラーハンドリング/ログ
- コンパイル/実行失敗時: `compile_error.html` を表示
- 回答処理は例外を JSON エラーで返却（HTTP 400/500）
- 解析とグラフ描画は日本語フォントを自動検出（macOS/IPAex/MS ゴシックにフォールバック）

### サーバー側ログ機能
サーバーは以下のログ機能を提供します：

#### ログファイル
- `logs/app.log`: アプリケーションログ（INFOレベル以上）
- `logs/error.log`: エラーログ（ERRORレベル以上）
- `logs/access.log`: アクセスログ（Apache形式）

#### ログ内容
- **リクエストログ**: URL、メソッド、ステータスコード、レスポンス時間、IPアドレス、ユーザーエージェント
- **エラーログ**: エラー内容、スタックトレース、リクエスト情報
- **負荷監視**: リクエストレート（1分/5分/15分）、同時接続数、レスポンス時間の警告

#### ログローテーション
- 各ログファイルは10MBで自動ローテーション
- 最大10個のバックアップファイルを保持

#### 管理者用ログ確認API
- `GET /admin/logs?type=access&lines=100`: ログファイルの内容を取得
  - `type`: `access`, `error`, `app` のいずれか
  - `lines`: 表示する行数（デフォルト: 100）
- `GET /admin/logs/stats`: ログ統計情報を取得
  - リクエストレート、アクティブリクエスト数、ログファイルサイズなど

#### 自動警告
以下の条件で警告ログが自動的に記録されます：
- リクエストレートが1分間に100リクエストを超えた場合
- 同時接続数が50を超えた場合
- レスポンス時間が2秒を超えた場合
- HTTP 4xx/5xxエラーが発生した場合


## セキュリティ/権限
- 重要ルートに `@login_required` と `admin_required` を付与
- 管理者は問題作成・統計・エクスポートにアクセス可
- 学習者は自身の回答のみ保存対象


## ディレクトリ構成（抜粋）
```
/Users/.../kenkyu12/
  app.py                 # ルート/初期化（大半の Web ロジック）
  auth.py                # 認証 Blueprint
  models.py              # SQLAlchemy モデル定義
  config.py              # 環境別設定
  forms.py               # Flask-WTF フォーム
  parse_output.py        # 実行ログ解析/保存
  generate_questions.py  # 設問生成/保存
  code_clean.py          # コード整形（行/コメントマッピング）
  c_parser.py            # マクロ位置解析
  compile.py             # C コンパイル実行（参考）
  templates/             # Jinja2 テンプレート
  static/                # CSS/JS/エクスポート CSV
  json/                  # 実行/設問の JSON キャッシュ
  instance/app.db        # SQLite DB（開発）
```


## 拡張ポイント
- 設問タイプの追加: `generate_questions.py` のパターンと `Question.question_type`
- 判定ロジックの拡張: `/check_answer` の変数別比較、配列や構造体対応
- 言語拡張: C 以外のコンパイル・実行バックエンドを追加
- RDBMS: `DATABASE_URL` を切替（PostgreSQL 等）


## パフォーマンステスト（k6）

### テストスクリプト
- `k6/single-function.js`: 単機能テスト（スモークテスト）
- `k6/load-test.js`: 負荷テスト（トップページのみ）
- `k6/load-test-auth.js`: 認証・問題解答を含む負荷テスト（段階的負荷）
- `k6/spike-test-auth.js`: スパイクテスト（100人が「せーの」で同時に登録）

### 実行方法

#### 単機能テスト
```bash
k6 run k6/single-function.js
BASE_URL=http://localhost:5000 k6 run k6/single-function.js
```

#### 負荷テスト（トップページ）
```bash
# 小規模（同時30ユーザー）
PROFILE=small k6 run k6/load-test.js

# 通常（同時100ユーザー）
PROFILE=medium k6 run k6/load-test.js

# ピーク（同時300ユーザー）
PROFILE=peak k6 run k6/load-test.js
```

#### 認証・問題解答の負荷テスト
**事前準備が必要:**
1. テスト用のコードサンプルと問題を事前に作成
   - 管理者でログイン → `/admin/input` からコードサンプルを登録
   - 登録されたコードサンプルのIDを確認（例: `/sample/1` なら ID=1）
   - そのサンプルの最初の問題のインデックスを確認（通常は0）

2. 環境変数でテスト対象を指定
```bash
# 基本実行（デフォルト: code_sample_id=1, question_index=0）
PROFILE=medium k6 run k6/load-test-auth.js

# カスタム設定
PROFILE=medium \
TEST_CODE_SAMPLE_ID=1 \
TEST_QUESTION_INDEX=0 \
BASE_URL=http://localhost:5000 \
k6 run k6/load-test-auth.js
```

#### スパイクテスト（100人が「せーの」で同時に登録）
**瞬間的な負荷をかけるテスト:**
```bash
# 基本実行（デフォルト: 100人）
k6 run k6/spike-test-auth.js

# カスタム設定（200人で同時実行）
VU_COUNT=200 \
TEST_CODE_SAMPLE_ID=1 \
TEST_QUESTION_INDEX=0 \
BASE_URL=http://localhost:5000 \
MAX_RETRIES=3 \
REQUEST_TIMEOUT=30s \
k6 run k6/spike-test-auth.js
```

**動作:**
- `ramping-vus` executor を使用
- ramp-up時間を0秒に設定することで、指定した数のVUが**同時に起動**
- 100人が「せーの」で同時に新規登録→ログイン→問題解答を実行

**改善点:**
- リトライ機能: CSRFトークン取得やリクエスト失敗時に自動リトライ（デフォルト3回）
- 詳細メトリクス: 各処理（登録/ログイン/解答）のレスポンス時間を個別に記録
- 成功率の追跡: 登録/ログイン/解答の成功率を個別に記録
- タイムアウト設定: リクエストタイムアウトを設定可能（デフォルト30秒）
- エラーハンドリング: より詳細なエラーメッセージとログ出力
- 閾値設定: 95%ile、99%ileのレスポンス時間、成功率の閾値を設定

### テストシナリオ（load-test-auth.js）
1. **新規登録**: 各仮想ユーザーが一意のユーザー名・メールで登録
2. **ログイン**: 登録したアカウントでログイン（セッションクッキーを取得）
3. **問題解答**: ログイン状態で `/check_answer` に回答を送信

### コード内で完結しきれない操作
以下の操作は**手動で事前準備**が必要です:
- **テスト用コードサンプルの作成**: 管理者アカウントで `/admin/input` から登録
- **コードサンプルIDの確認**: ブラウザで `/sample/{id}` にアクセスしてIDを確認、またはDBから直接確認
- **問題インデックスの確認**: 登録された問題の最初のインデックス（通常は0）を確認

### 注意事項
- 新規登録テストでは大量のテストユーザーが作成されます。テスト後は必要に応じてDBをクリーンアップしてください
- CSRFトークンは自動取得されますが、Flask-WTFの設定によっては追加の設定が必要な場合があります
- `/check_answer` はJSONリクエストなのでCSRFチェックが無効な場合があります（Flask-WTFのデフォルト動作）


## 既知の前提/注意
- 実行はサーバー側で C コードをコンパイル・実行します。安全性と負荷管理のため、実運用ではサンドボックス（コンテナ/VM）やリソース制限を推奨
- フォントパスは OS により自動検出されますが、環境に応じて調整が必要な場合があります


## ライセンス
プロジェクト内のコード/データの取り扱いは運用環境の規約に従ってください。特に学生提出物や実行ログの取り扱いには十分ご配慮ください。

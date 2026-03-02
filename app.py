from flask import Flask, render_template, request, jsonify, redirect, flash, session, url_for
from flask_login import LoginManager, current_user, login_required
from sqlalchemy import text  # text関数をインポート
import json
import os
import traceback
from datetime import datetime
from functools import wraps
import ast
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from io import BytesIO
import base64
import matplotlib
matplotlib.use('Agg')
from matplotlib import font_manager
import logging
from logging.handlers import RotatingFileHandler
import time
import threading
from collections import deque

# macOSの日本語フォントパス
jp_font_path = '/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc'
if not os.path.exists(jp_font_path):
    jp_font_path = '/System/Library/Fonts/Osaka.ttf'
if not os.path.exists(jp_font_path):
    jp_font_path = '/usr/share/fonts/opentype/ipaexg/ipaexg.ttf'
if not os.path.exists(jp_font_path):
    jp_font_path = 'C:/Windows/Fonts/msgothic.ttc'

font_prop = None
if os.path.exists(jp_font_path):
    font_prop = font_manager.FontProperties(fname=jp_font_path)
else:
    font_prop = font_manager.FontProperties()  # デフォルト

# 内部モジュールをインポート
from models import db, User, CodeSample, Question, Answer, UserProgress
from parse_output import parse_output_to_json, save_execution_data, compile_and_run_c_program
from generate_questions import load_question_patterns, generate_questions, save_generated_questions,save_questions_to_db, format_number
from code_clean import create_user_friendly_code
from c_parser import determine_macro_locations
from auth import auth_bp
from config import config
from forms import CodeSampleForm


# グローバル設定
QUESTION_SAVE_PATH = 'json/generated_questions.json'
EXECUTION_DATA_PATH = 'json/execution_data.json'

# 負荷監視用のグローバル変数
request_times = deque(maxlen=1000)  # 直近1000リクエストのタイムスタンプ
active_requests_count = 0  # アクティブなリクエスト数
active_requests_lock = threading.Lock()  # スレッドセーフなロック

def setup_logging(app):
    """ログ設定をセットアップ"""
    # ログディレクトリの作成
    log_dir = 'logs'
    os.makedirs(log_dir, exist_ok=True)
    
    # ログフォーマット
    formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # ファイルハンドラ（ローテーション対応）
    file_handler = RotatingFileHandler(
        os.path.join(log_dir, 'app.log'),
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=10
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    
    # エラーログ用のファイルハンドラ
    error_handler = RotatingFileHandler(
        os.path.join(log_dir, 'error.log'),
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=10
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    
    # アクセスログ用のファイルハンドラ
    access_handler = RotatingFileHandler(
        os.path.join(log_dir, 'access.log'),
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=10
    )
    access_handler.setLevel(logging.INFO)
    access_formatter = logging.Formatter(
        '%(asctime)s %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    access_handler.setFormatter(access_formatter)
    
    # アプリケーションのロガー設定
    app.logger.setLevel(logging.INFO)
    app.logger.addHandler(file_handler)
    app.logger.addHandler(error_handler)
    
    # アクセスログ用のロガー
    access_logger = logging.getLogger('access')
    access_logger.setLevel(logging.INFO)
    access_logger.addHandler(access_handler)
    access_logger.propagate = False
    
    return access_logger

def get_request_rate(window_seconds=60):
    """指定時間内のリクエストレートを計算"""
    current_time = time.time()
    cutoff_time = current_time - window_seconds
    # 古いリクエストを削除
    while request_times and request_times[0] < cutoff_time:
        request_times.popleft()
    return len(request_times) / window_seconds if window_seconds > 0 else 0

def get_active_request_count():
    """現在のアクティブなリクエスト数を取得"""
    with active_requests_lock:
        return active_requests_count

def admin_required(f):
    """管理者権限が必要なルートの装飾子"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('この機能を使用するには管理者権限が必要です', 'warning')
            return redirect('/')
        return f(*args, **kwargs)
    return decorated_function

 # User モデルに関連するアダプタメソッドを追加
def get_user_model():
    """User モデルに関連するヘルパーメソッドを追加する"""
    # 回答の取得方法を変更して信頼性を向上
    def user_get_answer_count(self):
        """ユーザーの回答数を取得"""
        return Answer.query.filter_by(user_id=self.id).count()
    
    def user_get_correct_count(self):
        """ユーザーの正答数を取得"""
        return Answer.query.filter_by(user_id=self.id, is_correct=True).count()
    
    def user_get_correct_rate(self):
        """ユーザーの正答率を取得"""
        answer_count = self.get_answer_count()
        if answer_count > 0:
            return round((self.get_correct_count() / answer_count) * 100)
        return 0
    
    def user_get_latest_answer(self):
        """ユーザーの最新の回答を取得"""
        return Answer.query.filter_by(user_id=self.id).order_by(Answer.created_at.desc()).first()
    
    # メソッドを User クラスに動的に追加
    User.get_answer_count = user_get_answer_count
    User.get_correct_count = user_get_correct_count
    User.get_correct_rate = user_get_correct_rate
    User.get_latest_answer = user_get_latest_answer

# アプリ初期化時にモデル拡張を実行
def setup_model_extensions(app):
    """モデルの拡張機能をセットアップ"""
    with app.app_context():
        get_user_model()


def create_app(config_name='default'):
    """アプリケーションファクトリ関数"""
    # Flaskアプリケーション初期化
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    # 必要なディレクトリが存在しない場合は作成
    os.makedirs('json', exist_ok=True)
    
    # ログ設定
    access_logger = setup_logging(app)
    
    setup_model_extensions(app)
    # データベース初期化
    db.init_app(app)
    
    # ログイン管理の設定
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = '/auth/login'
    login_manager.login_message = 'この機能を使用するにはログインが必要です。'
    login_manager.login_message_category = 'info'
    
    @login_manager.user_loader
    def load_user(id):
        return User.query.get(int(id))
    
    # Blueprintの登録
    app.register_blueprint(auth_bp, url_prefix='/auth')
    
    # リクエストログ記録用のフック
    @app.before_request
    def before_request():
        """リクエスト開始時の処理"""
        request.start_time = time.time()
        # アクティブリクエスト数を増加
        global active_requests_count
        with active_requests_lock:
            active_requests_count += 1
        # リクエストタイムスタンプを記録
        request_times.append(time.time())
    
    @app.after_request
    def after_request(response):
        """リクエスト終了時の処理"""
        # レスポンス時間を計算
        duration = (time.time() - request.start_time) * 1000  # ミリ秒
        
        # アクティブリクエスト数を減少
        global active_requests_count
        with active_requests_lock:
            active_requests_count -= 1
        
        # リクエスト情報を取得
        method = request.method
        path = request.path
        status_code = response.status_code
        remote_addr = request.remote_addr
        user_agent = request.headers.get('User-Agent', 'Unknown')
        
        # ユーザー情報
        user_info = 'anonymous'
        if current_user.is_authenticated:
            user_info = f'user:{current_user.username}'
        
        # アクセスログに記録
        access_logger.info(
            f'{remote_addr} - {user_info} [{datetime.now().strftime("%d/%b/%Y:%H:%M:%S")}] '
            f'"{method} {path}" {status_code} {duration:.2f}ms '
            f'"{user_agent}"'
        )
        
        # エラーログに記録（4xx, 5xxエラー）
        if status_code >= 400:
            app.logger.error(
                f'HTTP {status_code}: {method} {path} - '
                f'Duration: {duration:.2f}ms, User: {user_info}, IP: {remote_addr}'
            )
        
        # 負荷が高い場合の警告ログ
        request_rate = get_request_rate(60)  # 1分間のリクエストレート
        active_count = get_active_request_count()
        
        if request_rate > 100:  # 1分間に100リクエスト以上
            app.logger.warning(
                f'High request rate detected: {request_rate:.2f} req/min, '
                f'Active requests: {active_count}, Current: {method} {path}'
            )
        
        if active_count > 50:  # 同時に50リクエスト以上
            app.logger.warning(
                f'High concurrent requests: {active_count}, '
                f'Request rate: {request_rate:.2f} req/min, Current: {method} {path}'
            )
        
        # レスポンス時間が長い場合の警告
        if duration > 2000:  # 2秒以上
            app.logger.warning(
                f'Slow request: {method} {path} took {duration:.2f}ms, '
                f'User: {user_info}, IP: {remote_addr}'
            )
        
        return response
    
    # エラーハンドラー
    @app.errorhandler(404)
    def not_found_error(error):
        app.logger.warning(f'404 Not Found: {request.path} - IP: {request.remote_addr}')
        return render_template('errors/404.html'), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        app.logger.error(
            f'500 Internal Server Error: {request.path} - '
            f'IP: {request.remote_addr} - Error: {str(error)}\n'
            f'Traceback: {traceback.format_exc()}'
        )
        db.session.rollback()
        return render_template('errors/500.html'), 500
    
    @app.errorhandler(Exception)
    def handle_exception(e):
        app.logger.error(
            f'Unhandled exception: {request.path} - '
            f'IP: {request.remote_addr} - Error: {str(e)}\n'
            f'Traceback: {traceback.format_exc()}'
        )
        # JSONリクエストの場合はJSONで返す
        if request.is_json or request.path.startswith('/check_answer'):
            return jsonify({'error': 'Internal server error'}), 500
        return render_template('errors/500.html'), 500
    
    # テンプレートに現在の日時を追加するコンテキストプロセッサ
    @app.context_processor
    def inject_now():
        return {'now': datetime.utcnow()}
    
    # ルート定義
    @app.route('/')
    def index():
        """トップページ表示"""
        # 最近追加されたコードサンプルを取得
        recent_samples = CodeSample.query.order_by(CodeSample.created_at.desc()).limit(5).all()
        
        # ログインしている場合は進捗情報も表示
        progress_data = None
        if current_user.is_authenticated and not current_user.is_admin:
            progress_data = UserProgress.query.filter_by(user_id=current_user.id).all()
            
        return render_template('index.html', 
                               recent_samples=recent_samples, 
                               progress_data=progress_data)
    
    @app.route('/admin/input', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def admin_input():
        """管理者用のコード入力ページ"""
        form = CodeSampleForm()
        
        if form.validate_on_submit():
            code = form.code.data
            title = form.title.data
            description = form.description.data
            
            # コード整形処理
            user_friendly_code, line_mapping, comment_mapping = create_user_friendly_code(code)
            
            # マクロ位置の特定
            macro_locations = determine_macro_locations(code)
            macro_locations = {str(k): v for k, v in macro_locations.items()}
            
            # Cプログラムのコンパイル・実行
            c_output = compile_and_run_c_program(code)
            if c_output.startswith("Compilation or execution failed:"):
                return render_template('compile_error.html', error_message=c_output)
            
            # 実行データの解析
            execution_data = parse_output_to_json(c_output, line_mapping)
            save_execution_data(execution_data, EXECUTION_DATA_PATH)
            
            # 問題生成
            question_patterns = load_question_patterns()
            questions = generate_questions(execution_data, question_patterns, comment_mapping, 
                                         macro_locations, line_mapping, code)
            save_generated_questions(questions, QUESTION_SAVE_PATH)
            
            # コードサンプルとして保存
            code_sample = CodeSample(
                title=title,
                description=description,
                code=code,
                created_by=current_user.id
            )
            db.session.add(code_sample)
            db.session.commit()
            
            # 問題をデータベースに保存
            save_questions_to_db(questions, code_sample.id)
            
            flash(f'コードサンプル "{title}" を追加しました', 'success')
            return redirect(f'/sample/{code_sample.id}')
            
        return render_template('admin/input.html', form=form)
    
    """
check_answer関数の主な問題点:
1. イテレーションごとの正解データの取得が不正確
2. 変数ごとの正解の判定がカンマ区切りを前提としている
3. 正解情報がフロントエンドと共有されていない

以下は改善したコード:
"""

    @app.route('/check_answer', methods=['POST'])
    @login_required
    def check_answer():
        """回答チェック処理 - 改善版"""
        try:
            print("\n===== 回答チェックデバッグ =====")
            print(f"ユーザー: {current_user.username}")
            print(f"管理者?: {current_user.is_admin}")
            
            data = request.json
            question_index = data['question_index']  # 0ベースのインデックス
            user_answer = data['user_answer']
            iteration = data.get('iteration', 1)
            code_sample_id = data.get('code_sample_id')
            
            print(f"コードサンプルID: {code_sample_id}")
            
            # 問題データを取得
            question_data = None
            if code_sample_id:
                try:
                    question = Question.query.filter_by(code_sample_id=code_sample_id).offset(question_index).first()
                    if question:
                        question_data = [
                            question.question_text,
                            question.correct_answer,
                            json.loads(question.variables) if question.variables else [],
                            json.loads(question.loop_info) if question.loop_info else None
                        ]
                except Exception as e:
                    print(f"データベース問題検索エラー: {str(e)}")
            
            if not question_data:
                with open(QUESTION_SAVE_PATH, 'r') as f:
                    questions = json.load(f)
                question_data = questions[question_index]
            
            print(f"問題データ: {question_data}")
            
            loop_info = question_data[3] if len(question_data) > 3 else None
            
            # 変数ごとの正解を取得
            correct_answers_by_var = {}
            
            if loop_info and loop_info.get('is_loop'):
                # ループ問題の場合
                iteration_index = iteration - 1
                all_iterations = loop_info['all_iterations']
                
                if 0 <= iteration_index < len(all_iterations):
                    # 現在のイテレーションの変数ごとの正解を取得
                    current_iteration = all_iterations[iteration_index]
                    for var_data in current_iteration:
                        correct_answers_by_var[var_data['variable']] = var_data['value']
                    
                    # コンマ区切りの全体の正解も作成
                    correct_answer = ', '.join(str(v['value']) for v in current_iteration)
                    print(f"イテレーション{iteration}の正解: {correct_answer}")
                    print(f"変数ごとの正解: {correct_answers_by_var}")
                else:
                    print(f"警告: イテレーションインデックスが範囲外です: {iteration_index}")
                    return jsonify({'error': 'Invalid iteration'}), 400
            
            elif loop_info and loop_info.get('answers_by_var'):
                # answers_by_var が直接指定されている場合
                correct_answers_by_var = loop_info['answers_by_var']
                correct_answer = question_data[1]
                print(f"answers_by_varから取得した正解: {correct_answers_by_var}")
            
            # ユーザーの回答を変数ごとに分割
            user_answers_by_var = {}
            
            if ',' in user_answer:
                # ユーザーの回答をカンマで分割
                user_answer_parts = user_answer.strip().split(',')
                var_names = question_data[2]  # variables から変数名を取得
                
                # 変数名が十分にある場合のみ処理
                if len(var_names) >= len(user_answer_parts):
                    for i, part in enumerate(user_answer_parts):
                        user_answers_by_var[var_names[i]] = part.strip()
                else:
                    print(f"警告: 変数名({len(var_names)})よりユーザー回答({len(user_answer_parts)})が多いです")
                    return jsonify({'error': 'Invalid answer format'}), 400
            else:
                # 単一の回答の場合、最初の変数名を使用
                if len(question_data[2]) > 0:
                    user_answers_by_var[question_data[2][0]] = user_answer.strip()
            
            # 変数ごとの正誤判定
            is_correct = True
            correct_vars = []
            partial_correct_info = {}
            
            if user_answers_by_var and correct_answers_by_var:
                # 変数ごとの正誤判定
                total_vars = len(correct_answers_by_var)
                
                for var_name, correct_value in correct_answers_by_var.items():
                    if var_name in user_answers_by_var:
                        user_value = user_answers_by_var[var_name]
                        # 配列の場合はリスト同士で比較
                        if isinstance(correct_value, list):
                            # ユーザー入力が文字列ならリストに変換
                            if isinstance(user_value, str):
                                try:
                                    user_value = [int(v.strip()) for v in user_value.replace("[", "").replace("]", "").replace("{", "").replace("}", "").split(",") if v.strip()]
                                except ValueError:
                                    is_correct = False
                                    continue
                            var_is_correct = user_value == correct_value
                        else:
                            formatted_user_value = format_number(user_value)
                            formatted_correct_value = format_number(str(correct_value))
                            var_is_correct = formatted_user_value == formatted_correct_value
                        
                        # partial_correct_infoに結果を保存
                        partial_correct_info[var_name] = {
                            'user_value': user_value,
                            'correct_value': str(correct_value),
                            'is_correct': var_is_correct
                        }
                        
                        if var_is_correct:
                            correct_vars.append(var_name)
                            print(f"変数 {var_name} は正解")
                        else:
                            is_correct = False
                    else:
                        is_correct = False
                
                # 全ての変数が正解なら正解
                is_correct = len(correct_vars) == total_vars
            else:
                # 全体の回答でチェック（従来の方法）
                formatted_user_answer = format_number(user_answer.strip())
                formatted_correct_answer = format_number(correct_answer.strip())
                
                print(f"全体回答の比較: ユーザー='{formatted_user_answer}', 正解='{formatted_correct_answer}'")
                is_correct = formatted_user_answer == formatted_correct_answer
            
            # 回答履歴をデータベースに保存
            if current_user.is_authenticated and code_sample_id and not current_user.is_admin:
                try:
                    # 正解値や部分正解情報がlist/dictならjson.dumpsで文字列化
                    save_correct_answer = correct_answer
                    save_partial_info = partial_correct_info
                    if isinstance(save_correct_answer, (list, dict)):
                        save_correct_answer = json.dumps(save_correct_answer, ensure_ascii=False)
                    if isinstance(save_partial_info, (list, dict)):
                        save_partial_info = json.dumps(save_partial_info, ensure_ascii=False)
                    
                    # データベースに回答を記録
                    save_answer_to_db(
                        user_id=current_user.id,
                        question_id=question_index + 1,  # DBではIDは1から始まる
                        code_sample_id=code_sample_id,
                        user_answer=user_answer,
                        correct_answer=save_correct_answer,
                        is_correct=is_correct,
                        iteration=iteration,
                        partial_correct_info=save_partial_info
                    )
                    print(f"回答保存完了: user_id={current_user.id}, question_id={question_index + 1}, is_correct={is_correct}")
                except Exception as e:
                    print(f"回答保存エラー: {str(e)}")
            
            return jsonify({
                'is_correct': is_correct,
                'correct_answer': correct_answer,
                'partial_correct_info': partial_correct_info
            })
        
        except Exception as e:
            print(f"回答チェックエラー: {str(e)}")
            return jsonify({'error': str(e)}), 500
    
    @app.route('/next_iteration', methods=['POST'])
    @login_required
    def next_iteration():
        """次の繰り返し取得処理"""
        try:
            data = request.json
            iteration = int(data['iteration'])
            line = int(data['line'])
            code_sample_id = data.get('code_sample_id')
            
            print(f"次のイテレーション要求: 現在={iteration}, 行番号={line}")
            if code_sample_id:
                print(f"コードサンプルID: {code_sample_id}")
            
            if code_sample_id:
                # データベースから問題を取得
                try:
                    questions = Question.query.filter_by(code_sample_id=code_sample_id).all()
                    question_data_list = []
                    
                    for q in questions:
                        loop_info = json.loads(q.loop_info) if q.loop_info else None
                        if loop_info and loop_info.get('is_loop') and loop_info.get('line') == line:
                            question_data_list.append([
                                q.question_text,
                                q.correct_answer,
                                json.loads(q.variables),
                                loop_info
                            ])
                            print(f"一致する問題を見つけました: ID={q.id}")
                            
                    if not question_data_list:
                        # 行番号が一致する問題が見つからない場合、全問題を取得
                        for q in questions:
                            loop_info = json.loads(q.loop_info) if q.loop_info else None
                            if loop_info and loop_info.get('is_loop'):
                                question_data_list.append([
                                    q.question_text,
                                    q.correct_answer,
                                    json.loads(q.variables),
                                    loop_info
                                ])
                                print(f"ループ問題を見つけました: ID={q.id}, 行={loop_info.get('line', 'unknown')}")
                except Exception as e:
                    print(f"データベース検索エラー: {str(e)}")
                    # JSONファイルへのフォールバック
                    with open(QUESTION_SAVE_PATH, 'r') as f:
                        question_data_list = json.load(f)
            else:
                # 一時的なJSONファイルから問題を取得
                with open(QUESTION_SAVE_PATH, 'r') as f:
                    question_data_list = json.load(f)
            
            # 行番号が一致する問題を探す
            matched_question_data = None
            
            for question_data in question_data_list:
                loop_info = question_data[3] if len(question_data) > 3 else None
                
                if not loop_info or not loop_info.get('is_loop'):
                    continue
                
                # 文字列比較問題とループ問題の両方に対応
                question_line = loop_info.get('line')
                
                if question_line == line:
                    matched_question_data = question_data
                    break
            
            if not matched_question_data:
                print(f"一致する問題が見つかりません: 行={line}")
                return jsonify({
                    'status': 'error',
                    'message': '問題が見つかりません'
                })
                    
            question_data = matched_question_data
            loop_info = question_data[3]
            
            # 繰り返し回数が上限を超えている場合の処理
            all_iterations = loop_info['all_iterations']
            total_iterations = loop_info['total_iterations']
            
            if iteration >= total_iterations:
                # 上限に達した場合でも次のイテレーション情報を提供
                # 最後のイテレーションデータを使用
                next_iteration_data = all_iterations[-1] if all_iterations else []
                var_names = [v['variable'] for v in next_iteration_data]
                var_values = [str(v['value']) for v in next_iteration_data]
                
                # outside_controlのフォーマットでループ終了後の問題を生成
                loop_end_question = f"行番号 {line} の(A)時点での {', '.join(var_names)} の値は何ですか？"
                
                # 各変数ごとの正解を取得
                answers_by_var = {}
                for var_data in next_iteration_data:
                    answers_by_var[var_data['variable']] = var_data['value']
                
                return jsonify({
                    'status': 'end',
                    'is_loop_end': True,  # ループ終了後の問題であることを示す
                    'message': 'ループが終了しました',
                    'question': loop_end_question,
                    'answer': ', '.join(var_values),
                    'iteration': iteration + 1,
                    'vars': var_names,
                    'total_iterations': total_iterations,
                    'answers_by_var': answers_by_var,  # 変数ごとの正解を追加
                    'count_as_separate_problems': True  # 別問題としてカウント
                })
            
            # 通常の処理（イテレーション数が上限内の場合）
            next_iteration_data = all_iterations[iteration]
            var_names = [v['variable'] for v in next_iteration_data]
            var_values = [str(v['value']) for v in next_iteration_data]
            
            # 問題文の生成（種類によって分岐）
            next_question = generate_next_iteration_question(
                loop_info, question_data, var_names, iteration
            )
            
            # 各変数ごとの正解を取得
            answers_by_var = {}
            for var_data in next_iteration_data:
                answers_by_var[var_data['variable']] = var_data['value']
            
            return jsonify({
                'status': 'success',
                'question': next_question,
                'answer': ', '.join(var_values),
                'iteration': iteration + 1,
                'vars': var_names,
                'total_iterations': total_iterations,
                'answers_by_var': answers_by_var,  # 変数ごとの正解を追加
                'count_as_separate_problems': True  # 別問題としてカウント
            })
            
        except Exception as e:
            print(f"次のイテレーション取得エラー: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'status': 'error',
                'message': str(e)
            }), 500
        

    @app.route('/admin/db_integrity_check')
    @login_required
    @admin_required
    def db_integrity_check():
        """データベースの整合性をチェックする管理者用ページ"""
        try:
            integrity_data = {}
            
            # 1. 問題テーブルの確認
            questions = Question.query.all()
            question_count = len(questions)
            integrity_data['question_count'] = question_count
            
            # 2. コードサンプルの確認
            code_samples = CodeSample.query.all()
            sample_count = len(code_samples)
            integrity_data['sample_count'] = sample_count
            
            # 3. 問題とコードサンプルのマッピングを確認
            orphaned_questions = []
            for question in questions:
                if not CodeSample.query.get(question.code_sample_id):
                    orphaned_questions.append({
                        'id': question.id, 
                        'text': question.question_text[:50], 
                        'code_sample_id': question.code_sample_id
                    })
            integrity_data['orphaned_questions'] = orphaned_questions
            
            # 4. 回答と問題のマッピングを確認
            answers = Answer.query.limit(100).all()  # 最初の100件のみ
            answer_count = Answer.query.count()
            integrity_data['answer_count'] = answer_count
            
            orphaned_answers = []
            for answer in answers:
                if not Question.query.get(answer.question_id):
                    orphaned_answers.append({
                        'id': answer.id,
                        'question_id': answer.question_id,
                        'user_id': answer.user_id
                    })
            integrity_data['orphaned_answers'] = orphaned_answers
            
            # 5. UserProgress テーブルの確認
            progress_records = UserProgress.query.all()
            progress_count = len(progress_records)
            integrity_data['progress_count'] = progress_count
            
            orphaned_progress = []
            for progress in progress_records:
                if not CodeSample.query.get(progress.code_sample_id):
                    orphaned_progress.append({
                        'id': progress.id,
                        'user_id': progress.user_id,
                        'code_sample_id': progress.code_sample_id
                    })
            integrity_data['orphaned_progress'] = orphaned_progress
            
            # 結果をJSON形式で返す（管理者向け簡易API）
            return jsonify(integrity_data)
        
        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500
        
    @app.route('/admin/test_query')
    @login_required
    @admin_required
    def test_query():
        """データベースの一貫性をチェックするページ"""
        user_id = request.args.get('user_id', None)
        code_id = request.args.get('code_id', None)
        
        if user_id:
            try:
                # 特定ユーザーの最新の回答を10件取得
                answers = safe_query_answer(user_id=int(user_id))[:10]
                return jsonify({
                    'answers_count': len(answers),
                    'answers': answers
                })
            except Exception as e:
                return jsonify({'error': str(e)})
        
        return jsonify({'message': 'user_id parameter required'})
    
    

    def generate_next_iteration_question_with_custom_iteration(loop_info, question_data, var_names, custom_iteration):
        """カスタムイテレーション番号を使用して次の繰り返し用の問題文を生成する"""
        # 問題パターンを読み込む
        question_patterns = load_question_patterns()
        
        if 'line1' in loop_info:  # 文字列比較問題の場合
            template = next(t for t in question_patterns if t['structure'] == 'string_char_comparison')
            
            return template['question_template'].format(
                iteration=custom_iteration,
                line1=loop_info['line1'],
                line2=loop_info['line2'],
                comment1=f"({question_data[0].split('(')[1].split(')')[0]})",
                comment2=f"({question_data[0].split('(')[2].split(')')[0]})",
                var1=var_names[0].split(' ')[0],  # "(line X)" を除去
                var2=var_names[1].split(' ')[0]   # "(line X)" を除去
            )
        else:  # 通常のループ問題
            loop_template = next(t for t in question_patterns if t['structure'] == 'loops')
            
            return loop_template['question_template'].format(
                line=loop_info['line'],
                iteration=custom_iteration,
                vars=', '.join(var_names),
                comment=question_data[0].split('(')[1].split(')')[0] if '(' in question_data[0] else ''
            )
    
    @app.route('/samples')
    def list_samples():
        """コードサンプル一覧表示"""
        samples = CodeSample.query.order_by(CodeSample.created_at.desc()).all()
        return render_template('samples.html', samples=samples)
    
    @app.route('/sample/<int:sample_id>')
    def view_sample(sample_id):
        """コードサンプル詳細表示 - 正解情報の表示を改善"""
        sample = CodeSample.query.get_or_404(sample_id)
        
        # ユーザーがログインしていれば進捗情報を取得
        progress = None
        if current_user.is_authenticated and not current_user.is_admin:
            progress = UserProgress.query.filter_by(
                user_id=current_user.id,
                code_sample_id=sample_id
            ).first()
            
            # 進捗情報がない場合は新規作成
            if not progress:
                progress = UserProgress(
                    user_id=current_user.id,
                    code_sample_id=sample_id,
                    total_questions=Question.query.filter_by(code_sample_id=sample_id).count()
                )
                db.session.add(progress)
                db.session.commit()
        
        # 整形されたコードを生成
        user_friendly_code, _, _ = create_user_friendly_code(sample.code)
        
        # 問題を取得
        questions = Question.query.filter_by(code_sample_id=sample_id).all()
        
        # 問題データを整形
        formatted_questions = []
        for q in questions:
            # ループ情報の取得
            loop_info = json.loads(q.loop_info) if q.loop_info else None
            
            # ループ情報が存在する場合、イテレーションごとの正解を設定
            if loop_info and loop_info.get('is_loop') and loop_info.get('all_iterations'):
                # イテレーションごとの正解を辞書に変換して保存
                iteration_answers = {}
                for i, iteration_data in enumerate(loop_info.get('all_iterations', []), 1):
                    iteration_answers[i] = {}
                    for var_data in iteration_data:
                        iteration_answers[i][var_data['variable']] = var_data['value']
                
                # loop_infoにイテレーションごとの正解を追加
                loop_info['iteration_answers'] = iteration_answers
                
            formatted_questions.append([
                q.question_text,
                q.correct_answer,
                json.loads(q.variables) if q.variables else [],
                loop_info
            ])
        
        return render_template('sample_view.html', 
                            sample=sample, 
                            progress=progress,
                            code=user_friendly_code,
                            questions=enumerate(formatted_questions, 1))
    
    @app.route('/progress')
    @login_required
    def user_progress():
        """ユーザー進捗一覧表示"""
        # 管理者は進捗ページにアクセスできない
        if current_user.is_admin:
            flash('管理者は進捗ページにアクセスできません', 'warning')
            return redirect('/')
            
        progress_list = UserProgress.query.filter_by(user_id=current_user.id).all()
        
        # コードサンプル情報を含めて取得
        progress_data = []
        for progress in progress_list:
            sample = CodeSample.query.get(progress.code_sample_id)
            if sample:
                progress_data.append({
                    'progress': progress,
                    'sample': sample,
                    'percentage': round((progress.correct_count / progress.total_questions) * 100) if progress.total_questions > 0 else 0
                })
                
        return render_template('progress.html', progress_data=progress_data)
    
    # 管理者統計ページの回答表示の修正

 

    # app.py の admin_user_statistics 関数を修正
    @app.template_filter('is_dict')
    def is_dict(obj):
        """オブジェクトが辞書かどうかを判定するフィルター"""
        return isinstance(obj, dict)

    @app.template_filter('get_attribute_safely')
    def get_attribute_safely(obj, attr, default=None):
        """安全に属性またはキーにアクセスするフィルター"""
        if isinstance(obj, dict):
            return obj.get(attr, default)
        else:
            return getattr(obj, attr, default)
   

    # app.py の関連する管理者統計表示部分を修正

    # admin_statistics 関数を完全に修正

    @app.route('/admin/statistics')
    @login_required
    @admin_required
    def admin_statistics():
        """学習統計表示（管理者向け）- コードサンプル別表示に改善"""
        users = User.query.filter_by(is_admin=False).all()
        
        # 各ユーザーの詳細情報を収集
        user_stats = []
        for user in users:
            try:
                # コードサンプルごとの回答データを取得
                all_samples = CodeSample.query.all()
                user_samples = {}
                
                for sample in all_samples:
                    # このサンプルに対する回答を取得
                    answers = safe_query_answer(user_id=user.id, code_sample_id=sample.id)
                    
                    if answers:
                        user_samples[sample.id] = {
                            'sample_id': sample.id,
                            'sample_title': sample.title,
                            'answer_count': len(answers),
                            'correct_count': sum(1 for a in answers if a['is_correct']),
                            'last_accessed': max(a['created_at'] for a in answers) if answers else None
                        }
                
                # 総回答数と正答率を計算
                total_answers = sum(sample_data['answer_count'] for sample_data in user_samples.values())
                correct_answers = sum(sample_data['correct_count'] for sample_data in user_samples.values())
                correct_rate = round((correct_answers / total_answers) * 100) if total_answers > 0 else 0
                
                # 最新の回答時間を取得
                accessed_samples = [s for s in user_samples.values() if s['last_accessed']]
                last_accessed = max(s['last_accessed'] for s in accessed_samples) if accessed_samples else None
                
                user_stats.append({
                    'user': user,
                    'total_answers': total_answers,
                    'correct_answers': correct_answers,
                    'correct_rate': correct_rate,
                    'solved_samples_count': len(user_samples),
                    'last_accessed': last_accessed,
                    'samples': user_samples
                })
            except Exception as e:
                print(f"ユーザー {user.username} の統計取得エラー: {str(e)}")
                import traceback
                traceback.print_exc()
                # エラーがあっても処理を続行
        
        # コードサンプルの統計
        sample_stats = []
        code_samples = CodeSample.query.all()
        
        for sample in code_samples:
            try:
                # このサンプルの問題数
                questions = Question.query.filter_by(code_sample_id=sample.id).all()
                question_count = len(questions)
                
                # このサンプルに対する回答を取得
                all_answers = Answer.query.filter_by(code_sample_id=sample.id).all()
                answer_count = len(all_answers)
                correct_count = sum(1 for a in all_answers if a.is_correct)
                correct_rate = round((correct_count / answer_count) * 100) if answer_count > 0 else 0
                
                # 回答したユーザー数（重複なし）
                unique_users = set(a.user_id for a in all_answers)
                user_count = len(unique_users)
                
                sample_stats.append({
                    'sample': sample,
                    'question_count': question_count,
                    'answer_count': answer_count,
                    'correct_count': correct_count,
                    'correct_rate': correct_rate,
                    'user_count': user_count
                })
            except Exception as e:
                print(f"サンプル {sample.id} の統計収集エラー: {str(e)}")
                # エラーがあってもスキップして次のサンプルを処理
        
        return render_template('admin/statistics.html',
                        users=users,
                        user_stats=user_stats, 
                        sample_stats=sample_stats)

    # admin_user_statistics 関数を修正して、すべての解答を表示できるようにする

    # print文を追加してデバッグ情報を出力する admin_user_statistics 関数

    @app.route('/admin/user_statistics/<int:user_id>')
    @login_required
    @admin_required
    def admin_user_statistics(user_id):
        """特定ユーザーの詳細統計表示 - コードサンプル別に整理"""
        user = User.query.get_or_404(user_id)
        
        if user.is_admin:
            flash('管理者ユーザーの統計は表示できません', 'warning')
            return redirect('/admin/statistics')
        
        # ユーザーのコードサンプルごとの統計情報を取得
        samples = CodeSample.query.all()
        sample_stats = {}
        
        total_answers = 0
        total_correct = 0
        
        for sample in samples:
            # このサンプルに対する回答を取得
            answers = Answer.query.filter_by(
                user_id=user_id,
                code_sample_id=sample.id
            ).all()
            
            if not answers:
                continue
            
            answer_count = len(answers)
            correct_count = sum(1 for a in answers if a.is_correct)
            correct_rate = round((correct_count / answer_count) * 100) if answer_count > 0 else 0
            
            # 問題ごとのデータを整理
            questions = Question.query.filter_by(code_sample_id=sample.id).all()
            question_data = {}
            
            for question in questions:
                question_answers = [a for a in answers if a.question_id == question.id]
                if not question_answers:
                    continue
                
                # 最新の回答日時
                last_answer_date = max(a.created_at for a in question_answers)
                
                # イテレーションの情報を整理
                iterations = {}
                for answer in question_answers:
                    iter_num = answer.iteration or 1
                    if iter_num not in iterations:
                        iterations[iter_num] = {
                            'answers': [],
                            'correct_count': 0,
                            'answer_count': 0
                        }
                    
                    iterations[iter_num]['answers'].append(answer)
                    iterations[iter_num]['answer_count'] += 1
                    if answer.is_correct:
                        iterations[iter_num]['correct_count'] += 1
                
                question_data[question.id] = {
                    'question_text': question.question_text,
                    'iterations': iterations,
                    'last_answered': last_answer_date
                }
            
            # サンプルの最終回答日時
            last_accessed = max(a.created_at for a in answers) if answers else None
            
            sample_stats[sample.id] = {
                'sample_id': sample.id,
                'sample_title': sample.title,
                'answer_count': answer_count,
                'correct_count': correct_count,
                'correct_rate': correct_rate,
                'last_accessed': last_accessed,
                'questions': question_data
            }
            
            total_answers += answer_count
            total_correct += correct_count
        
        # 全体の正答率
        overall_correct_rate = round((total_correct / total_answers) * 100) if total_answers > 0 else 0
        
        # 統計サマリー
        stats_summary = {
            'total_answers': total_answers,
            'correct_answers': total_correct,
            'correct_rate': overall_correct_rate,
            'answered_samples': len(sample_stats)
        }
        
        return render_template('admin/user_statistics.html',
                            user=user,
                            sample_stats=sample_stats,
                            stats_summary=stats_summary)

    # admin_user_sample_details 関数を app.py に追加（エラー修正版）


    # admin_user_sample_details 関数で正解データを取得・表示する修正
    # admin_user_sample_details 関数のさらなる修正
    @app.route('/admin/user_sample_details/<int:user_id>/sample/<int:sample_id>')
    @login_required
    @admin_required
    def admin_user_sample_details(user_id, sample_id):
        """特定ユーザーの特定サンプルの詳細統計表示 - 表示形式の一貫性を修正"""
        import traceback
        
        try:
            # ユーザー情報とコードサンプル情報の取得
            user = User.query.get_or_404(user_id)
            code_sample = CodeSample.query.get_or_404(sample_id)
            
            if user.is_admin:
                flash('管理者ユーザーの統計は表示できません', 'warning')
                return redirect('/admin/statistics')
            
            print(f"\n====== ユーザー {user.username} (ID: {user.id}) のサンプル {code_sample.title} (ID: {sample_id}) の詳細ページにアクセスされました ======")
            
            # 問題の取得とマッピング情報の作成
            questions = Question.query.filter_by(code_sample_id=sample_id).order_by(Question.id).all()
            question_ids = [q.id for q in questions]
            
            print(f"このサンプルの問題ID一覧: {question_ids}")
            
            # このサンプルに関する全ての回答を取得
            db_answers = Answer.query.filter_by(
                user_id=user_id,
                code_sample_id=sample_id
            ).order_by(Answer.created_at.desc()).all()
            
            print(f"ユーザーID {user_id} の回答数（コードサンプルID {sample_id}）: {len(db_answers)}")
            
            # 問題IDごとの回答数を集計
            answer_count_by_question = {}
            for answer in db_answers:
                q_id = answer.question_id
                if q_id not in answer_count_by_question:
                    answer_count_by_question[q_id] = 0
                answer_count_by_question[q_id] += 1
            
            # 問題の正解情報と回答データを統合
            question_data = {}
            for question in questions:
                # まずループ情報を取得
                loop_info = None
                if question.loop_info:
                    try:
                        loop_info = json.loads(question.loop_info)
                    except:
                        print(f"問題ID {question.id} のループ情報のJSONパースエラー")
                        loop_info = None
                
                # 問題データ構造を初期化
                question_data[question.id] = {
                    'id': question.id,
                    'question_text': question.question_text,
                    'correct_answer': question.correct_answer,
                    'variables': json.loads(question.variables) if question.variables else [],
                    'loop_info': loop_info,
                    'iterations': {}
                }
                
                # ループ情報があればイテレーションごとの正解を設定
                if loop_info and loop_info.get('is_loop') and loop_info.get('all_iterations'):
                    for i, iteration_data in enumerate(loop_info.get('all_iterations'), 1):
                        iter_key = str(i)
                        
                        # 変数ごとの正解を作成
                        correct_values = {}
                        for var_data in iteration_data:
                            var_name = var_data['variable']
                            var_value = var_data['value']
                            correct_values[var_name] = var_value
                        
                        # 全体の正解テキストを作成
                        correct_text = ", ".join(str(v['value']) for v in iteration_data)
                        
                        # イテレーションデータを初期化
                        question_data[question.id]['iterations'][iter_key] = {
                            'correct_values': correct_values,
                            'correct_text': correct_text,
                            'answers': {}
                        }
                        
                        print(f"問題 {question.id}, イテレーション {i} の正解: {correct_text}")
            
            # 回答データを問題とイテレーションごとにグループ化
            for answer in db_answers:
                q_id = answer.question_id
                if q_id not in question_data:
                    print(f"警告: 問題ID {q_id} のデータが見つかりません。回答をスキップします。")
                    continue
                
                iteration = answer.iteration or 1
                iter_key = str(iteration)
                var_name = answer.variable_name or "全体"
                
                # イテレーションがまだ作成されていない場合は作成
                if iter_key not in question_data[q_id]['iterations']:
                    # 正解値を取得（ある場合）
                    correct_values = {}
                    correct_text = ""
                    
                    if question_data[q_id]['loop_info'] and question_data[q_id]['loop_info'].get('all_iterations'):
                        all_iterations = question_data[q_id]['loop_info']['all_iterations']
                        if 0 <= iteration - 1 < len(all_iterations):
                            iteration_data = all_iterations[iteration - 1]
                            for var_data in iteration_data:
                                var_name_loop = var_data['variable']
                                var_value = var_data['value']
                                correct_values[var_name_loop] = var_value
                            correct_text = ", ".join(str(v['value']) for v in iteration_data)
                    
                    question_data[q_id]['iterations'][iter_key] = {
                        'correct_values': correct_values,
                        'correct_text': correct_text,
                        'answers': {}
                    }
                
                # 正解値を取得
                correct_answer = ""
                if var_name == "全体":
                    correct_answer = question_data[q_id]['iterations'][iter_key]['correct_text']
                else:
                    correct_values = question_data[q_id]['iterations'][iter_key]['correct_values']
                    if var_name in correct_values:
                        correct_answer = str(correct_values[var_name])
                    elif answer.correct_answer:
                        correct_answer = answer.correct_answer
                
                # 変数の回答データを保存
                if var_name not in question_data[q_id]['iterations'][iter_key]['answers']:
                    question_data[q_id]['iterations'][iter_key]['answers'][var_name] = []
                
                question_data[q_id]['iterations'][iter_key]['answers'][var_name].append({
                    'user_answer': answer.user_answer,
                    'correct_answer': correct_answer or answer.correct_answer or "",
                    'is_correct': answer.is_correct,
                    'created_at': answer.created_at.strftime('%Y-%m-%d %H:%M:%S')
                })
            
            # 各問題の答えがあるイテレーションとない場合の処理
            for q_id, q_data in question_data.items():
                # イテレーションに回答がない場合、あるかどうかのフラグを設定
                has_answers = {}
                
                # 全てのループイテレーション情報を確認
                if q_data['loop_info'] and q_data['loop_info'].get('all_iterations'):
                    max_iterations = len(q_data['loop_info']['all_iterations'])
                    
                    # 全イテレーションに対するエントリを作成
                    for i in range(1, max_iterations + 1):
                        iter_key = str(i)
                        
                        # まだイテレーションエントリがなければ追加
                        if iter_key not in q_data['iterations']:
                            correct_values = {}
                            correct_text = ""
                            
                            # イテレーションデータがあれば正解値を設定
                            if i <= len(q_data['loop_info']['all_iterations']):
                                iteration_data = q_data['loop_info']['all_iterations'][i-1]
                                for var_data in iteration_data:
                                    var_name = var_data['variable']
                                    var_value = var_data['value']
                                    correct_values[var_name] = var_value
                                correct_text = ", ".join(str(v['value']) for v in iteration_data)
                            
                            q_data['iterations'][iter_key] = {
                                'correct_values': correct_values,
                                'correct_text': correct_text,
                                'answers': {}
                            }
                        
                        # 回答があるかどうかを確認
                        has_answers[iter_key] = bool(q_data['iterations'][iter_key]['answers'])
                    
                    # 各イテレーションに回答があるかどうかを保存
                    q_data['has_answers'] = has_answers
                else:
                    # 非ループ問題の場合
                    iter_key = "1"  # デフォルトイテレーション
                    if iter_key not in q_data['iterations']:
                        q_data['iterations'][iter_key] = {
                            'correct_values': {},
                            'correct_text': q_data['correct_answer'],
                            'answers': {}
                        }
                    has_answers[iter_key] = bool(q_data['iterations'][iter_key]['answers'])
                    q_data['has_answers'] = has_answers
                
                # イテレーションをソート
                sorted_iterations = {}
                for key in sorted(q_data['iterations'].keys(), key=int):
                    sorted_iterations[key] = q_data['iterations'][key]
                q_data['iterations'] = sorted_iterations
                
                # 各イテレーション内の回答データから最新のものだけを取得
                for iter_key, iter_data in q_data['iterations'].items():
                    for var_name, answers in iter_data['answers'].items():
                        if answers:
                            # 最新の回答だけを残す（作成日時でソート）
                            sorted_answers = sorted(answers, key=lambda x: x['created_at'], reverse=True)
                            iter_data['answers'][var_name] = sorted_answers[0]
                        else:
                            iter_data['answers'][var_name] = None
            
            # 全体の統計情報を計算
            total_answers = len(db_answers)
            total_correct = sum(1 for a in db_answers if a.is_correct)
            correct_rate = round((total_correct / total_answers) * 100) if total_answers > 0 else 0
            
            sample_data = {
                'sample_id': sample_id,
                'sample_title': code_sample.title,
                'total_answers': total_answers,
                'correct_answers': total_correct,
                'correct_rate': correct_rate
            }
            
            print(f"サンプル統計情報: 回答数={total_answers}, 正答数={total_correct}, 正答率={correct_rate}%")
            print(f"====== 詳細統計情報処理完了 ======\n")
            
            # テンプレートに渡す
            return render_template('admin/user_sample_details.html',
                                user=user,
                                sample_data=sample_data,
                                question_data=question_data,
                                code_sample=code_sample,
                                answer_count_by_question=answer_count_by_question)
        
        except Exception as e:
            print(f"サンプル詳細表示エラー: {str(e)}")
            traceback.print_exc()
            flash(f'詳細情報の取得中にエラーが発生しました: {str(e)}', 'danger')
            return redirect(url_for('admin_user_statistics', user_id=user_id))

    @app.route('/admin/delete_questions', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def admin_delete_questions():
        """管理者用の問題削除ページ"""
        
        # コードサンプル一覧を取得
        code_samples = CodeSample.query.all()
        
        if request.method == 'POST':
            action = request.form.get('action', '')
            
            if action == 'delete_all':
                # すべての問題と回答を削除
                try:
                    # デバッグ情報
                    answer_count = Answer.query.count()
                    question_count = Question.query.count()
                    print(f"削除前: {answer_count}件の回答、{question_count}件の問題")
                    
                    # 外部キー制約のため、先に子テーブル(Answer)から削除する
                    # text()関数でSQLをラップ
                    db.session.execute(text("DELETE FROM answer"))
                    
                    # 次に親テーブル(Question)から削除
                    db.session.execute(text("DELETE FROM question"))
                    
                    # ユーザーの進捗情報をリセット
                    db.session.execute(text("UPDATE user_progress SET correct_count = 0, completed = 0"))
                    
                    # JSONファイルをリセット
                    try:
                        with open(QUESTION_SAVE_PATH, 'w') as f:
                            json.dump([], f)
                        with open(EXECUTION_DATA_PATH, 'w') as f:
                            json.dump({}, f)
                        print("JSONファイルをリセットしました")
                    except Exception as e:
                        print(f"JSONファイルリセット中にエラーが発生: {str(e)}")
                    
                    # 変更を確定
                    db.session.commit()
                    
                    # 確認のため再度カウント
                    answer_count = Answer.query.count()
                    question_count = Question.query.count()
                    print(f"削除後: {answer_count}件の回答、{question_count}件の問題")
                    
                    flash('すべての問題と回答履歴を削除しました。', 'success')
                except Exception as e:
                    db.session.rollback()
                    print(f"削除中にエラーが発生: {str(e)}")
                    flash(f'エラーが発生しました: {str(e)}', 'danger')
                
                return redirect('/admin/delete_questions')
                
            elif action == 'delete_sample':
                # 特定のコードサンプルの問題と回答を削除
                sample_id = request.form.get('sample_id')
                if not sample_id:
                    flash('コードサンプルIDが指定されていません。', 'warning')
                    return redirect('/admin/delete_questions')
                

                try:
                    sample_id = int(sample_id)
                    sample = CodeSample.query.get(sample_id)
                    
                    if not sample:
                        flash('指定されたコードサンプルが見つかりません。', 'warning')
                        return redirect('/admin/delete_questions')
                    
                    # デバッグ情報
                    questions = Question.query.filter_by(code_sample_id=sample_id).all()
                    question_ids = [q.id for q in questions]
                    print(f"削除対象の問題ID: {question_ids}")
                    
                    answer_count = Answer.query.filter(Answer.question_id.in_(question_ids)).count() if question_ids else 0
                    question_count = len(question_ids)
                    print(f"削除前: {answer_count}件の回答、{question_count}件の問題")
                    
                    # このサンプルに関連する回答を削除
                    if question_ids:
                        # BindParameterを使用した安全なSQLの実行
                        for q_id in question_ids:
                            db.session.execute(
                                text("DELETE FROM answer WHERE question_id = :q_id"),
                                {"q_id": q_id}
                            )
                    
                    # このサンプルに関連する問題を削除
                    db.session.execute(
                        text("DELETE FROM question WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # このサンプルに関連する進捗情報をリセット
                    db.session.execute(
                        text("UPDATE user_progress SET correct_count = 0, completed = 0 WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # 変更を確定
                    db.session.commit()
                    
                    # 確認のため再度カウント
                    new_question_count = Question.query.filter_by(code_sample_id=sample_id).count()
                    print(f"削除後: 残り{new_question_count}件の問題")
                    
                    flash(f'コードサンプル "{sample.title}" に関連する {question_count} 問の問題と回答履歴を削除しました。', 'success')
                except ValueError:
                    flash('無効なコードサンプルIDです。', 'danger')
                except Exception as e:
                    db.session.rollback()
                    print(f"削除中にエラーが発生: {str(e)}")
                    flash(f'エラーが発生しました: {str(e)}', 'danger')
                
                return redirect('/admin/delete_questions')
            
            elif action == 'delete_sample_with_data':
                # コードサンプル自体も削除
                sample_id = request.form.get('sample_id')
                if not sample_id:
                    flash('コードサンプルIDが指定されていません。', 'warning')
                    return redirect('/admin/delete_questions')
                
                try:
                    sample_id = int(sample_id)
                    sample = CodeSample.query.get(sample_id)
                    
                    if not sample:
                        flash('指定されたコードサンプルが見つかりません。', 'warning')
                        return redirect('/admin/delete_questions')
                    
                    # デバッグ情報
                    questions = Question.query.filter_by(code_sample_id=sample_id).all()
                    question_ids = [q.id for q in questions]
                    print(f"削除対象の問題ID: {question_ids}")
                    
                    # このサンプルに関連する回答を削除
                    if question_ids:
                        # IN句で複数の値を指定する場合の特別な構文
                        placeholders = ','.join([f':q{i}' for i, _ in enumerate(question_ids)])
                        params = {f'q{i}': q_id for i, q_id in enumerate(question_ids)}
                        db.session.execute(
                            text(f"DELETE FROM answer WHERE question_id IN ({placeholders})"),
                            params
                        )
                    
                    # このサンプルに関連する問題を削除
                    db.session.execute(
                        text("DELETE FROM question WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # このサンプルに関連する進捗情報を削除
                    db.session.execute(
                        text("DELETE FROM user_progress WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # コードサンプル自体を削除
                    sample_title = sample.title
                    # ORMオブジェクトを削除（直接SQLの代わりに）
                    db.session.delete(sample)
                    
                    # 変更を確定
                    db.session.commit()
                    
                    # 確認のため再度チェック
                    sample_exists = CodeSample.query.get(sample_id) is not None
                    print(f"削除後: コードサンプルの存在: {sample_exists}")
                    
                    flash(f'コードサンプル "{sample_title}" とそれに関連するすべてのデータを削除しました。', 'success')
                except ValueError:
                    flash('無効なコードサンプルIDです。', 'danger')
                except Exception as e:
                    db.session.rollback()
                    print(f"削除中にエラーが発生: {str(e)}")
                    flash(f'エラーが発生しました: {str(e)}', 'danger')
                
                return redirect('/admin/delete_questions')
        
        # GETリクエストの場合、削除ページを表示
        # 統計情報を追加して表示
        stats = {
            'total_questions': Question.query.count(),
            'total_answers': Answer.query.count(),
            'total_users': User.query.filter_by(is_admin=False).count()
        }
        
        return render_template('admin/delete_questions.html', 
                            code_samples=code_samples,
                            stats=stats)
    
    
    # ユーティリティ関数
    # def save_questions_to_db(questions, code_sample_id):
    #     """問題をデータベースに保存する"""
    #     for i, question_data in enumerate(questions):
    #         question_text, correct_answer, variables, loop_info = (
    #             question_data[0],
    #             question_data[1],
    #             question_data[2] if len(question_data) > 2 else [],
    #             question_data[3] if len(question_data) > 3 else None
    #         )
            
    #         # 問題タイプを判断
    #         question_type = 'value'  # デフォルト
    #         if loop_info and loop_info.get('is_loop'):
    #             question_type = 'loop'
    #         elif '文字列' in question_text:
    #             question_type = 'string'
    #         elif '配列' in question_text:
    #             question_type = 'array'
    #         elif '指す先' in question_text:
    #             question_type = 'pointer'
                    
    #         # 行番号を抽出
    #         line_number = None
    #         if '行番号' in question_text:
    #             try:
    #                 line_number = int(question_text.split('行番号')[1].split()[0])
    #             except:
    #                 pass
                        
    #         # コメントマーカーを抽出
    #         comment_marker = None
    #         if '(' in question_text and ')' in question_text:
    #             try:
    #                 comment_marker = question_text.split('(')[1].split(')')[0]
    #             except:
    #                 pass
            
    #         # 正解データを文字列に変換（必要な場合のみ）
    #         if not isinstance(correct_answer, str):
    #             if isinstance(correct_answer, (list, tuple)):
    #                 correct_answer = ', '.join(str(item) for item in correct_answer)
    #             else:
    #                 correct_answer = str(correct_answer)
                        
    #         # データベースに保存
    #         question = Question(
    #             code_sample_id=code_sample_id,
    #             question_text=question_text,
    #             correct_answer=correct_answer,
    #             question_type=question_type,
    #             line_number=line_number,
    #             comment_marker=comment_marker,
    #             variables=json.dumps(variables),
    #             loop_info=json.dumps(loop_info) if loop_info else None
    #         )
                
    #         db.session.add(question)
            
    #     db.session.commit()
    
    # app.py の save_answer_to_db 関数を修正
    def save_answer_to_db(user_id, question_id, code_sample_id, user_answer, correct_answer='', is_correct=False, iteration=1, partial_correct_info=None):
        """回答をデータベースに保存する"""
        try:
            # 同じ質問に対する以前の回答を検索
            prev_answer = Answer.query.filter_by(
                user_id=user_id,
                question_id=question_id,
                code_sample_id=code_sample_id,  # code_sample_idも条件に追加
                iteration=iteration
            ).order_by(Answer.created_at.desc()).first()
            
            # 試行回数を計算
            attempt_count = 1
            if prev_answer:
                attempt_count = prev_answer.attempt_count + 1
            
            # 正解データと変数ごとの正誤情報をJSON形式で保存
            partial_correct_json = None
            if partial_correct_info:
                try:
                    partial_correct_json = json.dumps(partial_correct_info, ensure_ascii=False)
                except:
                    partial_correct_json = None
            
            # 安全なSQL実行（テーブル構造の変化に対応）
            try:
                # 存在するカラムを確認
                columns_result = db.session.execute(text("PRAGMA table_info(answer)"))
                existing_columns = [row[1] for row in columns_result]
                
                # 基本パラメータ
                params = {
                    "user_id": user_id,
                    "question_id": question_id,
                    "code_sample_id": code_sample_id,  # 必ず保存
                    "user_answer": user_answer,
                    "is_correct": 1 if is_correct else 0,
                    "iteration": iteration,
                    "attempt_count": attempt_count,
                    "created_at": datetime.utcnow()
                }
                
                # カラムが存在する場合のみ追加
                if 'correct_answer' in existing_columns:
                    params["correct_answer"] = correct_answer
                
                if 'partial_correct_info' in existing_columns:
                    params["partial_correct_info"] = partial_correct_json
                
                # INSERTステートメントを動的に作成
                columns = list(params.keys())
                placeholders = [f":{col}" for col in columns]
                
                insert_stmt = text(f"INSERT INTO answer ({', '.join(columns)}) VALUES ({', '.join(placeholders)})")
                
                # クエリの実行
                db.session.execute(insert_stmt, params)
                
            except Exception as sql_error:
                print(f"SQL実行エラー: {str(sql_error)}")
                # 従来の方法でフォールバック
                answer = Answer(
                    user_id=user_id,
                    question_id=question_id,
                    code_sample_id=code_sample_id,  # 必ず設定
                    user_answer=user_answer,
                    is_correct=is_correct,
                    iteration=iteration,
                    attempt_count=attempt_count
                )
                
                # correct_answerフィールドが存在すれば設定
                if hasattr(Answer, 'correct_answer'):
                    answer.correct_answer = correct_answer
                
                # partial_correct_infoフィールドが存在すれば設定
                if hasattr(Answer, 'partial_correct_info'):
                    answer.partial_correct_info = partial_correct_json
                
                db.session.add(answer)
            
            # 進捗情報を更新
            progress = UserProgress.query.filter_by(
                user_id=user_id,
                code_sample_id=code_sample_id
            ).first()
            
            if not progress:
                # 進捗レコードがない場合は新規作成
                total_questions = Question.query.filter_by(code_sample_id=code_sample_id).count()
                
                progress = UserProgress(
                    user_id=user_id,
                    code_sample_id=code_sample_id,
                    total_questions=total_questions,
                    correct_count=0,
                    completed=False
                )
                db.session.add(progress)
            
            if progress:
                # 進捗を更新
                if is_correct and not Answer.query.filter_by(
                    user_id=user_id,
                    question_id=question_id,
                    code_sample_id=code_sample_id,  # code_sample_idも条件に追加
                    iteration=iteration,
                    is_correct=True
                ).first():
                    progress.correct_count += 1
                    
                # 全問正解したかチェック
                if progress.correct_count >= progress.total_questions:
                    progress.completed = True
                    
                progress.last_accessed = datetime.utcnow()
            
            db.session.commit()
            return True
        except Exception as e:
            print(f"回答保存エラー: {str(e)}")
            db.session.rollback()
            return False
    # データベーススキーマの確認用スクリプト
# 実装してapp.pyのルートに追加することで、データベースの構造を確認できます

    @app.route('/admin/db_schema', methods=['GET'])
    @login_required
    @admin_required
    def admin_db_schema():
        """データベースのスキーマと外部キー制約を確認するページ"""
        schema_info = {}
        foreign_keys = {}
        
        try:
            # SQLiteデータベースの場合
            # テーブル一覧を取得
            tables = db.session.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            table_names = [table[0] for table in tables]
            
            for table_name in table_names:
                # テーブルの構造を取得
                columns = db.session.execute(f"PRAGMA table_info({table_name})").fetchall()
                schema_info[table_name] = [
                    {
                        'cid': col[0],
                        'name': col[1],
                        'type': col[2],
                        'notnull': col[3],
                        'dflt_value': col[4],
                        'pk': col[5]
                    }
                    for col in columns
                ]
                
                # 外部キー制約を取得
                fks = db.session.execute(f"PRAGMA foreign_key_list({table_name})").fetchall()
                if fks:
                    foreign_keys[table_name] = [
                        {
                            'id': fk[0],
                            'seq': fk[1],
                            'table': fk[2],
                            'from': fk[3],
                            'to': fk[4],
                            'on_update': fk[5],
                            'on_delete': fk[6],
                            'match': fk[7]
                        }
                        for fk in fks
                    ]
            
            # 外部キー制約が有効かどうかを確認
            fk_enabled = db.session.execute("PRAGMA foreign_keys").fetchone()[0]
            
            return render_template('admin/db_schema.html',
                                schema_info=schema_info,
                                foreign_keys=foreign_keys,
                                fk_enabled=fk_enabled)
        
        except Exception as e:
            flash(f'データベーススキーマの取得中にエラーが発生しました: {str(e)}', 'danger')
            return redirect('/admin/delete_questions')

    # テンプレート: templates/admin/db_schema.html
    """
    {% extends "base.html" %}

    {% block title %}データベーススキーマ{% endblock %}

    {% block content %}
    <div class="container mt-4">
        <h1>データベーススキーマ</h1>
        
        <div class="alert alert-info">
            外部キー制約の有効状態: <strong>{{ "有効" if fk_enabled else "無効" }}</strong>
        </div>
        
        <h2>テーブル構造</h2>
        
        {% for table_name, columns in schema_info.items() %}
        <div class="card mb-4">
            <div class="card-header">
                <h3 class="card-title">{{ table_name }}</h3>
            </div>
            <div class="card-body">
                <table class="table table-striped">
                    <thead>
                        <tr>
                            <th>列名</th>
                            <th>データ型</th>
                            <th>NULL可</th>
                            <th>デフォルト値</th>
                            <th>主キー</th>
                        </tr>
                    </thead>
                    <tbody>
                        {% for col in columns %}
                        <tr>
                            <td>{{ col.name }}</td>
                            <td>{{ col.type }}</td>
                            <td>{{ "いいえ" if col.notnull else "はい" }}</td>
                            <td>{{ col.dflt_value if col.dflt_value else "-" }}</td>
                            <td>{{ "はい" if col.pk else "いいえ" }}</td>
                        </tr>
                        {% endfor %}
                    </tbody>
                </table>
            </div>
        </div>
        {% endfor %}
        
        <h2>外部キー制約</h2>
        
        {% if foreign_keys %}
            {% for table_name, fks in foreign_keys.items() %}
            <div class="card mb-4">
                <div class="card-header">
                    <h3 class="card-title">{{ table_name }}の外部キー</h3>
                </div>
                <div class="card-body">
                    <table class="table table-striped">
                        <thead>
                            <tr>
                                <th>ID</th>
                                <th>自テーブル列</th>
                                <th>参照先テーブル</th>
                                <th>参照先列</th>
                                <th>更新時</th>
                                <th>削除時</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for fk in fks %}
                            <tr>
                                <td>{{ fk.id }}</td>
                                <td>{{ fk.from }}</td>
                                <td>{{ fk.table }}</td>
                                <td>{{ fk.to }}</td>
                                <td>{{ fk.on_update }}</td>
                                <td>{{ fk.on_delete }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
            {% endfor %}
        {% else %}
            <div class="alert alert-warning">
                外部キー制約が定義されていません。
            </div>
        {% endif %}
        
        <div class="mt-4 mb-5">
            <a href="/admin/delete_questions" class="btn btn-secondary">問題削除ページに戻る</a>
        </div>
    </div>
    {% endblock %}
    """

    

    # 外部キー制約が有効であることを確認し、必要に応じて有効化するコマンド
    @app.cli.command('enable-fk')
    def enable_foreign_keys():
        """外部キー制約を有効にするコマンド"""
        try:
            # 現在の状態を確認
            with app.app_context():
                result = db.session.execute("PRAGMA foreign_keys").fetchone()
                current_state = result[0] if result else 0
                
                if current_state:
                    print("外部キー制約は既に有効です。")
                else:
                    # 外部キー制約を有効化
                    db.session.execute("PRAGMA foreign_keys = ON")
                    db.session.commit()
                    
                    # 再確認
                    result = db.session.execute("PRAGMA foreign_keys").fetchone()
                    new_state = result[0] if result else 0
                    
                    if new_state:
                        print("外部キー制約を有効化しました。")
                    else:
                        print("外部キー制約の有効化に失敗しました。")
        except Exception as e:
            print(f"エラーが発生しました: {str(e)}")

    @app.route('/admin/manual_delete', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def admin_manual_delete():
        """管理者用の手動SQL実行ページ"""
        
        if request.method == 'POST':
            action = request.form.get('action', '')
            
            if action == 'delete_all_questions':
                try:
                    # 関連データを削除する順序に注意
                    # 1. 回答を削除
                    db.session.execute(text("DELETE FROM answer"))
                    
                    # 2. 問題を削除
                    db.session.execute(text("DELETE FROM question"))
                    
                    # 3. 進捗情報をリセット
                    db.session.execute(text("UPDATE user_progress SET correct_count = 0, completed = 0"))
                    
                    # コミット
                    db.session.commit()
                    
                    flash('すべての問題と回答を削除しました。', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'エラーが発生しました: {str(e)}', 'danger')
            
            elif action == 'delete_sample_questions':
                sample_id = request.form.get('sample_id')
                try:
                    sample_id = int(sample_id)
                    
                    # 1. まず問題IDのリストを取得
                    question_ids_result = db.session.execute(
                        text("SELECT id FROM question WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    ).fetchall()
                    
                    question_ids = [row[0] for row in question_ids_result]
                    
                    if question_ids:
                        # 2. 回答を削除 - 問題IDごとに個別に削除
                        for q_id in question_ids:
                            db.session.execute(
                                text("DELETE FROM answer WHERE question_id = :q_id"),
                                {"q_id": q_id}
                            )
                    
                    # 3. 問題を削除
                    db.session.execute(
                        text("DELETE FROM question WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # 4. 進捗情報をリセット
                    db.session.execute(
                        text("UPDATE user_progress SET correct_count = 0, completed = 0 WHERE code_sample_id = :sample_id"),
                        {"sample_id": sample_id}
                    )
                    
                    # コミット
                    db.session.commit()
                    
                    flash(f'コードサンプルID {sample_id} の問題と回答を削除しました。', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'エラーが発生しました: {str(e)}', 'danger')
            
            elif action == 'custom_sql':
                sql = request.form.get('sql', '')
                if not sql:
                    flash('SQLが入力されていません。', 'warning')
                else:
                    try:
                        # SQLを実行 - 明示的にtext()関数を使用
                        result = db.session.execute(text(sql))
                        if sql.lower().startswith(('select', 'pragma')):
                            # SELECTクエリの場合、結果を表示
                            rows = result.fetchall()
                            columns = result.keys()
                            flash(f'{len(rows)}件のデータが取得されました。', 'success')
                            return render_template('admin/manual_delete.html', 
                                                sql_result=True, 
                                                columns=columns, 
                                                rows=rows,
                                                code_samples=CodeSample.query.all())
                        else:
                            # 変更系SQLの場合、コミット
                            db.session.commit()
                            affected = result.rowcount if hasattr(result, 'rowcount') else '未知'
                            flash(f'SQLを実行しました。影響を受けた行数: {affected}', 'success')
                    except Exception as e:
                        db.session.rollback()
                        flash(f'SQLの実行中にエラーが発生しました: {str(e)}', 'danger')
        
        # コードサンプル一覧を取得
        code_samples = CodeSample.query.all()
        
        # テーブルの統計情報を取得
        stats = {
            'questions': db.session.query(db.func.count(Question.id)).scalar() or 0,
            'answers': db.session.query(db.func.count(Answer.id)).scalar() or 0,
            'users': db.session.query(db.func.count(User.id)).scalar() or 0,
            'code_samples': db.session.query(db.func.count(CodeSample.id)).scalar() or 0,
            'progress': db.session.query(db.func.count(UserProgress.id)).scalar() or 0
        }
        
        return render_template('admin/manual_delete.html', 
                            code_samples=code_samples,
                            stats=stats)
    
    def generate_next_iteration_question(loop_info, question_data, var_names, iteration):
        """次の繰り返し用の問題文を生成する"""
        # 問題テンプレートを読み込む
        try:
            question_patterns = load_question_patterns()
        except:
            # 読み込みに失敗した場合はデフォルトのテンプレートを使用
            question_patterns = [
                {
                    "structure": "loops",
                    "question_template": "行番号 {line} の{comment}時点で{iteration}回目の繰り返し時の {vars} の値は何ですか？"
                }
            ]
        
        if 'line1' in loop_info and 'line2' in loop_info:  # 文字列比較問題の場合
            template = next((t for t in question_patterns if t['structure'] == 'string_char_comparison'), None)
            
            if template:
                # コメント部分を抽出
                comment1 = ""
                comment2 = ""
                try:
                    if '(' in question_data[0] and ')' in question_data[0]:
                        parts = question_data[0].split('(')
                        if len(parts) > 1:
                            comment1 = f"({parts[1].split(')')[0]})"
                        if len(parts) > 2:
                            comment2 = f"({parts[2].split(')')[0]})"
                except:
                    pass
                
                # 変数名を処理 - スペースなどが含まれている場合は取り除く
                var1 = var_names[0].split(' ')[0] if ' ' in var_names[0] else var_names[0]
                var2 = var_names[1].split(' ')[0] if len(var_names) > 1 and ' ' in var_names[1] else var_names[-1]
                
                return template['question_template'].format(
                    iteration=iteration + 1,
                    line1=loop_info['line1'],
                    line2=loop_info['line2'],
                    comment1=comment1,
                    comment2=comment2,
                    var1=var1,
                    var2=var2
                )
        else:  # 通常のループ問題
            loop_template = next((t for t in question_patterns if t['structure'] == 'loops'), None)
            
            if loop_template:
                # コメント部分を抽出
                comment_part = ""
                try:
                    if '(' in question_data[0] and ')' in question_data[0]:
                        comment_part = f"({question_data[0].split('(')[1].split(')')[0]})"
                except:
                    pass
                
                # 変数名が複数ある場合はカンマ区切りで結合
                vars_str = ', '.join(var_names)
                
                return loop_template['question_template'].format(
                    line=loop_info['line'],
                    iteration=iteration + 1,
                    vars=vars_str,
                    comment=comment_part
                )
        
        # デフォルトの問題文（テンプレートが見つからない場合）
        return f"繰り返し{iteration + 1}回目での {', '.join(var_names)} の値は何ですか？"
        
    # submit_answers関数の修正：ユーザー情報のログ出力を追加
    @app.route('/submit_answers', methods=['POST'])
    @login_required
    def submit_answers():
        """すべての回答をチェックして結果を保存する - コードサンプルIDを考慮した処理に改善"""
        try:
            data = request.json
            results = data.get('results', {})
            correct_count = data.get('correct_count', 0)
            total_count = data.get('total_count', 0)
            code_sample_id = data.get('code_sample_id')
            
            print(f"回答提出: {len(results)} 問")
            print(f"ユーザー: {current_user.username}")
            print(f"管理者?: {current_user.is_admin}")
            print(f"コードサンプルID: {code_sample_id}")
            print(f"計算された総問題数（イテレーション含む）: {total_count}")
            print(f"正解数: {correct_count}")
            
            # すべて正解かどうか
            all_correct = correct_count == total_count and total_count > 0
            
            # 結果を保存（必要に応じて）
            if current_user.is_authenticated and code_sample_id and not current_user.is_admin:
                try:
                    # 進捗情報を更新
                    progress = UserProgress.query.filter_by(
                        user_id=current_user.id,
                        code_sample_id=code_sample_id
                    ).first()
                    
                    if not progress:
                        # 進捗レコードがない場合は新規作成
                        progress = UserProgress(
                            user_id=current_user.id,
                            code_sample_id=code_sample_id,
                            total_questions=total_count,
                            correct_count=0,
                            completed=False
                        )
                        db.session.add(progress)
                    
                    # 正解数を更新
                    progress.correct_count = correct_count
                    
                    # 総問題数も更新
                    progress.total_questions = total_count
                    
                    # 全問正解したかチェック
                    if all_correct:
                        progress.completed = True
                        
                    progress.last_accessed = datetime.utcnow()
                    db.session.commit()
                    print(f"進捗を更新: user_id={current_user.id}, code_sample_id={code_sample_id}, correct_count={correct_count}/{total_count}")
                except Exception as e:
                    print(f"進捗更新エラー: {str(e)}")
                    # エラーがあっても続行
            
            # 結果をセッションに保存
            session['results'] = results
            session['correct_count'] = correct_count
            session['total_count'] = total_count
            session['all_correct'] = all_correct
            session['code_sample_id'] = code_sample_id
            
            # 結果画面に直接リダイレクト
            return jsonify({
                'status': 'success',
                'redirect': '/results',
                'results': results,
                'correct_count': correct_count,
                'total_count': total_count,
                'all_correct': all_correct,
                'code_sample_id': code_sample_id
            })
        
        except Exception as e:
            print(f"回答提出エラー: {str(e)}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'status': 'error',
                'message': str(e)
            }), 400
        # app.pyに追加する新しいルート

    def parse_user_array_answer(user_answer):
        try:
            if isinstance(user_answer, list):
                return user_answer
            if user_answer.startswith("[") and user_answer.endswith("]"):
                return ast.literal_eval(user_answer)
            return [x.strip().strip("'").strip('"') for x in user_answer.split(",")]
        except Exception:
            return [user_answer]

    @app.route('/check_variable_answer', methods=['POST'])
    @login_required
    def check_variable_answer():
        """変数ごとの回答チェック処理 - 改善版"""
        try:
            data = request.json
            question_index = data['question_index']  # 0ベースのインデックス
            variable_name = data['variable_name']
            user_answer = data['user_answer']
            iteration = data.get('iteration', 1)
            code_sample_id = data.get('code_sample_id')
            
            print(f"変数ごとのチェック回答リクエスト: index={question_index}, var={variable_name}, answer={user_answer}, iteration={iteration}")
            if code_sample_id:
                print(f"コードサンプルID: {code_sample_id}")
            
            # 問題データを取得
            question_data = None
            actual_question_id = None
            
            if code_sample_id:
                try:
                    # 実際のデータベース上の問題IDを取得
                    question = Question.query.filter_by(code_sample_id=code_sample_id).offset(question_index).first()
                    if question:
                        actual_question_id = question.id
                        question_data = [
                            question.question_text,
                            question.correct_answer,
                            json.loads(question.variables) if question.variables else [],
                            json.loads(question.loop_info) if question.loop_info else None
                        ]
                        print(f"問題データ: {question_data}")
                except Exception as e:
                    print(f"データベース問題検索エラー: {str(e)}")
            
            if not question_data:
                with open(QUESTION_SAVE_PATH, 'r') as f:
                    questions = json.load(f)
                question_data = questions[question_index]
                print(f"JSONから取得した問題データ: {question_data}")
            
            # デフォルト値として、データベースから取得できなかった場合は元のインデックス+1
            if actual_question_id is None:
                actual_question_id = question_index + 1
            
            loop_info = question_data[3] if len(question_data) > 3 else None
            
            # 特定の変数とイテレーションの正解を取得
            correct_answer_for_var = get_correct_answer_for_variable(question_data, variable_name, iteration, loop_info)
            
            if correct_answer_for_var is None:
                print(f"警告: 変数 {variable_name} の正解が見つかりません")
                return jsonify({'error': 'Correct answer not found'}), 400
            
            # 正解フォーマットを統一
            formatted_user_answer = format_number(user_answer.strip())
            formatted_correct_answer = format_number(str(correct_answer_for_var).strip())
            
            print(f"変数 {variable_name} の比較: ユーザー値='{formatted_user_answer}', 正解='{formatted_correct_answer}'")
            
            # 正誤判定
            is_correct = formatted_user_answer == formatted_correct_answer
            if is_correct:
                print(f"変数 {variable_name} は正解")
            
            # 回答履歴をデータベースに保存
            if current_user.is_authenticated and code_sample_id and not current_user.is_admin:
                try:
                    save_correct_answer = correct_answer_for_var
                    if isinstance(save_correct_answer, (list, dict)):
                        save_correct_answer = json.dumps(save_correct_answer, ensure_ascii=False)
                    
                    # 同じ変数に対する以前の回答を検索
                    prev_answer = Answer.query.filter_by(
                        user_id=current_user.id,
                        question_id=actual_question_id,
                        code_sample_id=code_sample_id,
                        variable_name=variable_name,
                        iteration=iteration
                    ).order_by(Answer.created_at.desc()).first()
                    
                    # 試行回数を計算
                    attempt_count = 1
                    if prev_answer:
                        attempt_count = prev_answer.attempt_count + 1
                    
                    # 新しい回答を保存
                    answer = Answer(
                        user_id=current_user.id,
                        question_id=actual_question_id,
                        code_sample_id=code_sample_id,
                        user_answer=formatted_user_answer,
                        correct_answer=save_correct_answer,
                        is_correct=is_correct,
                        iteration=iteration,
                        attempt_count=attempt_count,
                        variable_name=variable_name,
                        partial_correct_info=json.dumps({
                            'variable_name': variable_name,
                            'correct_answer': save_correct_answer,
                            'attempt_count': attempt_count
                        }, ensure_ascii=False)
                    )
                    db.session.add(answer)
                    db.session.commit()
                    print(f"変数回答をデータベースに保存しました: user_id={current_user.id}, question_id={actual_question_id}, var={variable_name}, is_correct={is_correct}")
                except Exception as e:
                    print(f"変数回答保存エラー: {str(e)}")
                    db.session.rollback()
                    return jsonify({'error': 'Database error'}), 500
            
            return jsonify({
                'is_correct': is_correct,
                'correct_answer': formatted_correct_answer,
                'variable_name': variable_name
            })
        
        except Exception as e:
            print(f"変数回答チェックエラー: {str(e)}")
            return jsonify({'error': str(e)}), 500
        
    # 変数ごとの回答を保存する新しい関数
    # app.py の save_variable_answer_to_db 関数を修正
    def save_variable_answer_to_db(user_id, question_id, code_sample_id, variable_name, user_answer, correct_answer, is_correct, iteration=1):
        """変数ごとの回答をデータベースに保存する - 正解情報も保存"""
        try:
            # この変数とイテレーションに対する以前の回答を検索
            prev_answer = Answer.query.filter_by(
                user_id=user_id,
                question_id=question_id,
                code_sample_id=code_sample_id,
                iteration=iteration
            ).filter(
                (Answer.variable_name == variable_name) | 
                (Answer.user_answer.like(f"{variable_name}=%"))
            ).order_by(Answer.created_at.desc()).first()
            
            # 試行回数を計算
            attempt_count = 1
            if prev_answer:
                attempt_count = prev_answer.attempt_count + 1
            
            # 変数の値の形式に変換
            formatted_user_answer = f"{variable_name}={user_answer}"
            # 正解値がlist/dictならjson.dumpsで文字列化
            save_correct_answer = correct_answer
            if isinstance(save_correct_answer, (list, dict)):
                save_correct_answer = json.dumps(save_correct_answer, ensure_ascii=False)
            # メタデータの作成（変数名と正解を含む）
            metadata = {
                'variable_name': variable_name,
                'correct_answer': save_correct_answer,
                'attempt_count': attempt_count
            }
            # 新しい回答を保存
            answer = Answer(
                user_id=user_id,
                question_id=question_id,
                code_sample_id=code_sample_id,
                user_answer=formatted_user_answer,
                correct_answer=save_correct_answer,  # 正解も保存
                is_correct=is_correct,
                iteration=iteration,
                attempt_count=attempt_count,
                variable_name=variable_name,  # 変数名を明示的に保存
                partial_correct_info=json.dumps(metadata, ensure_ascii=False)  # メタデータをJSON形式で保存
            )
            db.session.add(answer)
            db.session.commit()
            print(f"変数回答をデータベースに保存しました: user_id={user_id}, question_id={question_id}, code_sample_id={code_sample_id}, var={variable_name}, is_correct={is_correct}")
            return True
        except Exception as e:
            print(f"変数回答保存エラー: {str(e)}")
            db.session.rollback()
            return False
        
    def update_progress_for_variable(user_id, question_id, code_sample_id, variable_name, iteration, is_correct):
        """変数ごとの解答に基づいて進捗情報を更新する"""
        # 進捗情報を取得
        progress = UserProgress.query.filter_by(
            user_id=user_id,
            code_sample_id=code_sample_id
        ).first()
        
        if not progress:
            # 進捗レコードがない場合は新規作成
            question_count = Question.query.filter_by(code_sample_id=code_sample_id).count()
            progress = UserProgress(
                user_id=user_id,
                code_sample_id=code_sample_id,
                total_questions=question_count,
                correct_count=0,
                completed=False
            )
            db.session.add(progress)
        
        # この変数に対する初めての正解かどうかを確認
        first_correct = is_correct and not Answer.query.filter_by(
            user_id=user_id,
            question_id=question_id,
            code_sample_id=code_sample_id,
            variable_name=variable_name,
            iteration=iteration,
            is_correct=True
        ).first()
        
        # もし初めての正解なら、正解数を増やす
        if first_correct:
            # 変数ごとの正解数を追跡するためのデータ構造
            var_progress = json.loads(progress.variable_progress) if progress.variable_progress else {}
            key = f"q{question_id}_i{iteration}"
            
            if key not in var_progress:
                var_progress[key] = []
            
            if variable_name not in var_progress[key]:
                var_progress[key].append(variable_name)
                progress.correct_count += 1
                progress.variable_progress = json.dumps(var_progress)
                
                # 完了状態を確認
                if progress.correct_count >= progress.total_questions:
                    progress.completed = True

    # 特定の変数の正解を取得する関数の改善
    def get_correct_answer_for_variable(question_data, variable_name, iteration, loop_info=None):
        """特定の変数とイテレーションに対する正解値を取得する - 改良版"""
        # ループ情報が引数で与えられていない場合に取得
        if loop_info is None and len(question_data) > 3:
            loop_info = question_data[3]
        # ループ問題の場合
        if loop_info and loop_info.get('is_loop'):
            iteration_index = iteration - 1
            all_iterations = loop_info['all_iterations']
            if iteration_index >= len(all_iterations):
                # ループ終了後の状態を参照
                if 'after_loop' in loop_info:
                    print("[DEBUG] ループ終了後の配列状態を参照")
                    for var_data in loop_info['after_loop']:
                        if var_data['variable'] == variable_name:
                            return var_data['value']
                # フォールバック: 最後のイテレーション
                iteration_index = len(all_iterations) - 1
            current_iteration = all_iterations[iteration_index]
            print(f"[DEBUG] (END) current_iteration: {current_iteration}")
            for var_data in current_iteration:
                print(f"[DEBUG] (END) var_data: {var_data}")
                # 変数名が完全一致する場合
                if var_data['variable'] == variable_name:
                    print(f"[DEBUG] (END) 一致: {var_data['variable']} == {variable_name}, value={var_data['value']}")
                    return var_data['value']
                # 変数名の一部が一致する場合（例: "i"と"i (line X)"）
                var_base_name = var_data['variable'].split(' ')[0]  # 括弧以前の部分
                if var_base_name == variable_name:
                    print(f"[DEBUG] (END) 部分一致: {var_base_name} == {variable_name}, value={var_data['value']}")
                    return var_data['value']
            print(f"[DEBUG] (END) 変数 {variable_name} がイテレーション {iteration} に見つかりません")
            print(f"[DEBUG] (END) 利用可能な変数: {[v['variable'] for v in current_iteration]}")
            return None
        # 通常の問題の場合
        else:
            # カンマ区切りの回答からパースする
            correct_answer = question_data[1]
            var_names = question_data[2]
            if ',' in correct_answer and len(var_names) > 0:
                # カンマ区切りの回答を分解
                answer_parts = [part.strip() for part in correct_answer.split(',')]
                
                # 変数名の位置を特定
                try:
                    var_index = var_names.index(variable_name)
                    if var_index < len(answer_parts):
                        return answer_parts[var_index]
                except ValueError:
                    # 変数名が正確に一致しない場合、部分一致を試みる
                    for i, name in enumerate(var_names):
                        if variable_name in name or name in variable_name:
                            if i < len(answer_parts):
                                return answer_parts[i]
            
            # 単一の回答の場合
            if len(var_names) == 1:
                return correct_answer.strip()
            
            # 変数が見つからない場合は最初の値を返す
            print(f"警告: 変数 {variable_name} が問題の変数リスト {var_names} に見つかりません")
            if ',' in correct_answer:
                return correct_answer.split(',')[0].strip()
            return correct_answer.strip()

    # # submit_answers ルートを変更
    # @app.route('/submit_answers', methods=['POST'])
    # @login_required
    # def submit_answers():
    #     """すべての回答をチェックして結果を保存する"""
    #     try:
    #         data = request.json
    #         results = data.get('results', {})
    #         correct_count = data.get('correct_count', 0)
    #         total_count = data.get('total_count', 0)
    #         code_sample_id = data.get('code_sample_id')
            
    #         # デバッグ情報を出力
    #         print(f"回答提出: {len(results)} 問")
    #         print(f"正解数: {correct_count}/{total_count}")
    #         if code_sample_id:
    #             print(f"コードサンプルID: {code_sample_id}")
            
    #         # 全て正解かどうか
    #         all_correct = correct_count == total_count and total_count > 0
            
    #         # 結果を保存（必要に応じて）
    #         if current_user.is_authenticated and code_sample_id:
    #             try:
    #                 # 進捗情報を更新
    #                 progress = UserProgress.query.filter_by(
    #                     user_id=current_user.id,
    #                     code_sample_id=code_sample_id
    #                 ).first()
                    
    #                 if progress:
    #                     # 正解数を更新
    #                     progress.correct_count = correct_count
                        
    #                     # イテレーションを含めた総問題数も更新
    #                     progress.total_questions = total_count
                        
    #                     # 全問正解したかチェック
    #                     if all_correct:
    #                         progress.completed = True
                            
    #                     progress.last_accessed = datetime.utcnow()
    #                     db.session.commit()
    #                     print(f"進捗を更新: user_id={current_user.id}, code_sample_id={code_sample_id}, correct_count={correct_count}/{total_count}")
    #             except Exception as e:
    #                 print(f"進捗更新エラー: {str(e)}")
    #                 # エラーがあっても続行
            
    #         # 結果をセッションに保存
    #         session['results'] = results
    #         session['correct_count'] = correct_count
    #         session['total_count'] = total_count
    #         session['all_correct'] = all_correct
    #         session['code_sample_id'] = code_sample_id
            
    #         # 結果画面に直接リダイレクト
    #         return jsonify({
    #             'status': 'success',
    #             'redirect': '/results',
    #             'results': results,
    #             'correct_count': correct_count,
    #             'total_count': total_count,
    #             'all_correct': all_correct,
    #             'code_sample_id': code_sample_id
    #         })
        
    #     except Exception as e:
    #         print(f"回答提出エラー: {str(e)}")
    #         import traceback
    #         traceback.print_exc()
    #         return jsonify({
    #             'status': 'error',
    #             'message': str(e)
    #         }), 400
        
    # show_results 関数を修正して、古い形式と新しい形式の両方をサポート

    @app.route('/results', methods=['GET', 'POST'])
    @login_required
    def show_results():
        """結果表示ページ"""
        # GET リクエストの場合はセッションからデータを取得
        if request.method == 'GET':
            results = session.get('results', {})
            correct_count = session.get('correct_count', 0)
            total_count = session.get('total_count', 0)
            all_correct = session.get('all_correct', False)
            code_sample_id = session.get('code_sample_id')
            
            # データが存在する場合は表示
            if results:
                # デバッグのため結果構造を確認
                print(f"結果データ構造: {type(results)}")
                if isinstance(results, dict):
                    for key, value in results.items():
                        print(f"  キー: {key}, 値の型: {type(value)}")
                        if isinstance(value, dict):
                            print(f"    サブキー: {list(value.keys())}")
                
                # 現在のデータ構造がどちらの形式かをチェック
                first_problem_data = next(iter(results.values()), {}) if results else {}
                uses_new_format = 'iterations' in first_problem_data
                
                print(f"新しい形式を使用: {uses_new_format}")
                
                return render_template('results.html',
                                    results=results,
                                    correct_count=correct_count,
                                    total_count=total_count,
                                    all_correct=all_correct,
                                    code_sample_id=code_sample_id,
                                    uses_new_format=uses_new_format)
            else:
                # データがない場合は、安全に処理
                flash('結果データが見つかりません。問題に再挑戦してください。', 'warning')
                return redirect('/')
                    
        # POST リクエストの場合は新しいデータを取得して保存
        else:
            try:
                results_json = request.form.get('results', '{}')
                results = json.loads(results_json)
                correct_count = int(request.form.get('correct_count', 0))
                total_count = int(request.form.get('total_count', 0))
                all_correct = request.form.get('all_correct') == 'true'
                code_sample_id = request.form.get('code_sample_id')
                
                # セッションに保存
                session['results'] = results
                session['correct_count'] = correct_count
                session['total_count'] = total_count
                session['all_correct'] = all_correct
                session['code_sample_id'] = code_sample_id
                
                # 現在のデータ構造がどちらの形式かをチェック
                first_problem_data = next(iter(results.values()), {}) if results else {}
                uses_new_format = 'iterations' in first_problem_data
                
                return render_template('results.html',
                                    results=results,
                                    correct_count=correct_count,
                                    total_count=total_count,
                                    all_correct=all_correct,
                                    code_sample_id=code_sample_id,
                                    uses_new_format=uses_new_format)
            except Exception as e:
                print(f"結果処理エラー: {str(e)}")
                import traceback
                traceback.print_exc()
                flash('結果の処理中にエラーが発生しました。', 'danger')
                return redirect('/')
    
    # 例外ハンドラ
    @app.errorhandler(404)
    def page_not_found(e):
        """404エラーハンドラ"""
        return render_template('errors/404.html'), 404
        
    @app.errorhandler(500)
    def internal_server_error(e):
        """500エラーハンドラ"""
        return render_template('errors/500.html'), 500
    
    

    def safe_query_answer(user_id=None, question_id=None, code_sample_id=None, iteration=None):
        """
        Answerモデルに対して安全にクエリを実行するヘルパー関数
        コードサンプルIDも条件に追加
        """
        try:
            # 列の存在を確認
            columns_result = db.session.execute(text("PRAGMA table_info(answer)"))
            existing_columns = [row[1] for row in columns_result]
            
            # 基本列は必ず含める
            base_columns = ["id", "user_id", "question_id", "user_answer", 
                        "is_correct", "iteration", "attempt_count", "created_at"]
            
            # 新しい列があれば追加
            if 'code_sample_id' in existing_columns:
                base_columns.append('code_sample_id')
            if 'correct_answer' in existing_columns:
                base_columns.append('correct_answer')
            if 'partial_correct_info' in existing_columns:
                base_columns.append('partial_correct_info')
            if 'variable_name' in existing_columns:
                base_columns.append('variable_name')
            
            # SQLステートメントの構築
            stmt = text(f"SELECT {', '.join(base_columns)} FROM answer")
            
            # 条件の追加
            conditions = []
            params = {}
            if user_id is not None:
                conditions.append("user_id = :user_id")
                params["user_id"] = user_id
            if question_id is not None:
                conditions.append("question_id = :question_id")
                params["question_id"] = question_id
            if code_sample_id is not None:
                conditions.append("code_sample_id = :code_sample_id")
                params["code_sample_id"] = code_sample_id
            if iteration is not None:
                conditions.append("iteration = :iteration")
                params["iteration"] = iteration
            
            if conditions:
                stmt = text(f"{stmt} WHERE {' AND '.join(conditions)}")
            
            # ソート順を追加（最新順）
            stmt = text(f"{stmt} ORDER BY created_at DESC")
            
            # クエリ情報をログ出力
            print(f"実行するSQLクエリ: {stmt}")
            print(f"パラメータ: {params}")
            
            # クエリを実行
            result = db.session.execute(stmt, params)
            
            # 結果を辞書のリストに変換
            answers = []
            column_names = result.keys()
            for row in result:
                answer_dict = {}
                for i, column in enumerate(column_names):
                    value = row[i]
                    
                    # 特殊な型の処理
                    if column == 'partial_correct_info' and value:
                        try:
                            value = json.loads(value)
                        except:
                            pass
                    
                    if column == 'created_at' and isinstance(value, str):
                        try:
                            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
                        except:
                            pass
                    
                    if column == 'is_correct':
                        value = bool(value)
                    
                    answer_dict[column] = value
                answers.append(answer_dict)
            
            return answers
        except Exception as e:
            print(f"安全なクエリ実行エラー: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
           
    
    

    

    def compare_answer(user, correct):
        print(f"[DEBUG] compare_answer: user={user} ({type(user)}), correct={correct} ({type(correct)})")
        if isinstance(correct, list):
            if isinstance(user, str):
                try:
                    user_list = [int(v.strip()) for v in user.replace("[", "").replace("]", "").replace("{", "").replace("}", "").split(",") if v.strip()]
                    print(f"[DEBUG] user(str)→list: {user_list}")
                    user = user_list
                except Exception as e:
                    print(f"[DEBUG] 配列パース失敗: {e}")
            result = user == correct
            print(f"[DEBUG] 配列比較結果: {result}")
            return result
        result = str(user).strip() == str(correct).strip()
        print(f"[DEBUG] 通常値比較結果: {result}")
        return result

    def generate_string_questions(execution_data, question_patterns, comment_mapping, macro_locations, line_mapping, code):
        questions = []
        # 1. 文字配列全体を問う問題
        # 例: 行番号19 の(C)時点で文字配列s の値はなんですか？
        for line, vars_data in sorted(execution_data.items(), key=lambda x: int(x[0])):
            for var_data in vars_data:
                if var_data['type'] == 'array_variable':
                    array_list = parse_array_value(var_data['value'])
                    var_names = [f"{var_data['variable']}[{i}]" for i in range(len(array_list))]
                    correct_answer = array_list
                    answers_by_var = {f"{var_data['variable']}[{i}]": v for i, v in enumerate(array_list)}
                    comment_letter = comment_mapping.get(int(line), '')
                    question_text = f"行番号 {line} の{f'({comment_letter})' if comment_letter else ''}時点で文字配列{var_data['variable']} の値はなんですか？"
                    questions.append((
                        question_text,
                        correct_answer,
                        var_names,
                        {'answers_by_var': answers_by_var}
                    ))

        # 2. ループ内の各イテレーションでのs[i]の値
        # 例: 行番号9 の(A)時点と行番号16 の(B)時点の1回目の繰り返し時のs[i] の値はなんですか？
        # ループ内の行を特定
        loop_lines = [line for line, vars_data in execution_data.items()
                      if any(v['variable'].startswith('s[') for v in vars_data)]
        if len(loop_lines) >= 2:
            first_line, second_line = loop_lines[:2]
            # イテレーション数を決定
            iter_count = min(len([v for v in execution_data[first_line] if v['variable'].startswith('s[')]),
                             len([v for v in execution_data[second_line] if v['variable'].startswith('s[')]))
            for i in range(iter_count):
                var_names = [f"s[i]@{first_line}", f"s[i]@{second_line}"]
                correct_answer = [
                    execution_data[first_line][i]['value'],
                    execution_data[second_line][i]['value']
                ]
                answers_by_var = {
                    f"s[i]@{first_line}": execution_data[first_line][i]['value'],
                    f"s[i]@{second_line}": execution_data[second_line][i]['value']
                }
                comment1 = comment_mapping.get(int(first_line), '')
                comment2 = comment_mapping.get(int(second_line), '')
                question_text = (
                    f"行番号{first_line} の{f'({comment1})' if comment1 else ''}時点と"
                    f"行番号{second_line} の{f'({comment2})' if comment2 else ''}時点の"
                    f"{i+1}回目の繰り返し時のs[i] の値はなんですか？"
                )
                questions.append((
                    question_text,
                    correct_answer,
                    var_names,
                    {'answers_by_var': answers_by_var}
                ))
        return questions

    def export_question_statistics_to_csv():
        """問題統計をCSVファイルにエクスポートする"""
        try:
            # staticディレクトリが存在することを確認
            static_dir = os.path.join(app.static_folder, 'exports')
            os.makedirs(static_dir, exist_ok=True)
            
            # 基本統計を取得
            basic_stats = get_question_statistics()
            
            # 詳細統計を取得
            detailed_stats = get_detailed_question_statistics()
            
            # 現在の日時を取得
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            
            # 基本統計をCSVに保存
            basic_df = pd.DataFrame(basic_stats)
            basic_filename = f'question_statistics_basic_{timestamp}.csv'
            basic_path = os.path.join(static_dir, basic_filename)
            basic_df.to_csv(basic_path, index=False, encoding='utf-8-sig')
            
            # 詳細統計をCSVに保存
            detailed_df = pd.DataFrame(detailed_stats)
            detailed_filename = f'question_statistics_detailed_{timestamp}.csv'
            detailed_path = os.path.join(static_dir, detailed_filename)
            detailed_df.to_csv(detailed_path, index=False, encoding='utf-8-sig')
            
            return {
                'basic_file': f'exports/{basic_filename}',
                'detailed_file': f'exports/{detailed_filename}'
            }
        except Exception as e:
            print(f"CSVエクスポートエラー: {str(e)}")
            return None

    def generate_statistics_plots():
        """統計データのグラフを生成する（日本語フォント対応）"""
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            from matplotlib import font_manager
            import os

            # macOSの日本語フォントパス
            jp_font_path = '/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc'
            if not os.path.exists(jp_font_path):
                jp_font_path = '/System/Library/Fonts/Osaka.ttf'
            # Linux用のIPAexGothicも一応候補に
            if not os.path.exists(jp_font_path):
                jp_font_path = '/usr/share/fonts/opentype/ipaexg/ipaexg.ttf'
            # Windows用
            if not os.path.exists(jp_font_path):
                jp_font_path = 'C:/Windows/Fonts/msgothic.ttc'

            # フォントが存在すれば設定
            if os.path.exists(jp_font_path):
                font_prop = font_manager.FontProperties(fname=jp_font_path)
                plt.rcParams['font.family'] = font_prop.get_name()
                plt.rcParams['font.sans-serif'] = [font_prop.get_name()]
            else:
                plt.rcParams['font.family'] = 'sans-serif'

            # 基本統計を取得
            stats = get_question_statistics()

            # グラフのスタイル設定
            plt.style.use('default')
            plt.rcParams['figure.figsize'] = [12, 6]
            plt.rcParams['font.size'] = 10

            # 1. 正答率の棒グラフ
            fig = plt.figure()
            bars = plt.bar([s['sample_title'] for s in stats], [s['correct_rate'] for s in stats])
            plt.xticks(rotation=45, ha='right')
            plt.title('各問題の正答率', fontproperties=font_prop)
            plt.xlabel('問題', fontproperties=font_prop)
            plt.ylabel('正答率 (%)', fontproperties=font_prop)
            plt.tight_layout()

            buffer = BytesIO()
            fig.savefig(buffer, format='png', dpi=300, bbox_inches='tight')
            buffer.seek(0)
            correct_rate_plot = base64.b64encode(buffer.getvalue()).decode()
            plt.close(fig)

            # 2. 回答者数の棒グラフ
            fig = plt.figure()
            bars = plt.bar([s['sample_title'] for s in stats], [s['total_users'] for s in stats])
            plt.xticks(rotation=45, ha='right')
            plt.title('各問題の回答者数', fontproperties=font_prop)
            plt.xlabel('問題', fontproperties=font_prop)
            plt.ylabel('回答者数', fontproperties=font_prop)
            plt.tight_layout()

            buffer = BytesIO()
            fig.savefig(buffer, format='png', dpi=300, bbox_inches='tight')
            buffer.seek(0)
            users_plot = base64.b64encode(buffer.getvalue()).decode()
            plt.close(fig)

            # 3. 総回答数と正解数の比較グラフ
            fig = plt.figure()
            x = range(len(stats))
            width = 0.35

            plt.bar([i - width/2 for i in x], [s['total_answers'] for s in stats], 
                    width, label='総回答数')
            plt.bar([i + width/2 for i in x], [s['correct_answers'] for s in stats], 
                    width, label='正解数')

            plt.xticks(x, [s['sample_title'] for s in stats], rotation=45, ha='right')
            plt.title('各問題の回答数と正解数', fontproperties=font_prop)
            plt.xlabel('問題', fontproperties=font_prop)
            plt.ylabel('数', fontproperties=font_prop)
            plt.legend()
            plt.tight_layout()

            buffer = BytesIO()
            fig.savefig(buffer, format='png', dpi=300, bbox_inches='tight')
            buffer.seek(0)
            answers_plot = base64.b64encode(buffer.getvalue()).decode()
            plt.close(fig)

            return {
                'correct_rate_plot': correct_rate_plot,
                'users_plot': users_plot,
                'answers_plot': answers_plot
            }
        except Exception as e:
            print(f"グラフ生成エラー: {str(e)}")
            return None

    @app.route('/admin/logs', methods=['GET'])
    @login_required
    @admin_required
    def view_logs():
        """ログファイルの内容を表示（管理者向け）"""
        log_type = request.args.get('type', 'access')  # access, error, app
        lines = int(request.args.get('lines', 100))  # 表示行数
        
        log_files = {
            'access': 'logs/access.log',
            'error': 'logs/error.log',
            'app': 'logs/app.log'
        }
        
        log_file = log_files.get(log_type, 'logs/access.log')
        
        if not os.path.exists(log_file):
            return jsonify({
                'error': f'Log file not found: {log_file}',
                'available_types': list(log_files.keys())
            }), 404
        
        try:
            # ファイルの最後のN行を読み取る
            with open(log_file, 'r', encoding='utf-8') as f:
                all_lines = f.readlines()
                recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
            
            # 負荷統計情報
            request_rate_1min = get_request_rate(60)
            request_rate_5min = get_request_rate(300)
            active_count = get_active_request_count()
            
            return jsonify({
                'log_type': log_type,
                'log_file': log_file,
                'total_lines': len(all_lines),
                'displayed_lines': len(recent_lines),
                'lines': recent_lines,
                'stats': {
                    'request_rate_1min': round(request_rate_1min, 2),
                    'request_rate_5min': round(request_rate_5min, 2),
                    'active_requests': active_count,
                    'timestamp': datetime.now().isoformat()
                }
            })
        except Exception as e:
            app.logger.error(f'Error reading log file: {str(e)}')
            return jsonify({
                'error': f'Error reading log file: {str(e)}'
            }), 500
    
    @app.route('/admin/logs/stats', methods=['GET'])
    @login_required
    @admin_required
    def log_stats():
        """ログ統計情報を取得（管理者向け）"""
        try:
            stats = {
                'request_rate_1min': round(get_request_rate(60), 2),
                'request_rate_5min': round(get_request_rate(300), 2),
                'request_rate_15min': round(get_request_rate(900), 2),
                'active_requests': get_active_request_count(),
                'recent_requests_count': len(request_times),
                'timestamp': datetime.now().isoformat()
            }
            
            # ログファイルのサイズ情報
            log_files = {
                'access': 'logs/access.log',
                'error': 'logs/error.log',
                'app': 'logs/app.log'
            }
            
            file_sizes = {}
            for log_type, log_file in log_files.items():
                if os.path.exists(log_file):
                    file_sizes[log_type] = {
                        'size_bytes': os.path.getsize(log_file),
                        'size_mb': round(os.path.getsize(log_file) / (1024 * 1024), 2)
                    }
            
            stats['log_file_sizes'] = file_sizes
            
            return jsonify(stats)
        except Exception as e:
            app.logger.error(f'Error getting log stats: {str(e)}')
            return jsonify({
                'error': f'Error getting log stats: {str(e)}'
            }), 500
    
    @app.route('/admin/export_statistics', methods=['GET'])
    @login_required
    @admin_required
    def export_statistics():
        """統計データのエクスポートとグラフ表示"""
        try:
            # CSVファイルのエクスポート
            csv_files = export_question_statistics_to_csv()
            
            # グラフの生成
            plots = generate_statistics_plots()
            
            if not csv_files or not plots:
                flash('統計データの生成に失敗しました', 'danger')
                return redirect(url_for('admin_statistics'))
            
            return render_template('admin/export_statistics.html',
                                csv_files=csv_files,
                                plots=plots)
        except Exception as e:
            flash(f'エラーが発生しました: {str(e)}', 'danger')
            return redirect(url_for('admin_statistics'))

    def get_question_statistics():
        """全ユーザーの大問ごとの正答率を取得する"""
        try:
            # コードサンプルごとの統計を取得
            stats = db.session.execute(text("""
                SELECT 
                    cs.id as sample_id,
                    cs.title as sample_title,
                    COUNT(DISTINCT a.user_id) as total_users,
                    COUNT(a.id) as total_answers,
                    SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) as correct_answers,
                    ROUND(CAST(SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) AS FLOAT) / 
                          CAST(COUNT(a.id) AS FLOAT) * 100, 2) as correct_rate
                FROM code_sample cs
                LEFT JOIN question q ON cs.id = q.code_sample_id
                LEFT JOIN answer a ON q.id = a.question_id
                WHERE a.user_id IN (SELECT id FROM user WHERE is_admin = 0)
                GROUP BY cs.id, cs.title
                ORDER BY cs.id
            """)).fetchall()

            # 結果を整形
            results = []
            for row in stats:
                results.append({
                    'sample_id': row[0],
                    'sample_title': row[1],
                    'total_users': row[2],
                    'total_answers': row[3],
                    'correct_answers': row[4],
                    'correct_rate': row[5]
                })

            return results

        except Exception as e:
            print(f"統計取得エラー: {str(e)}")
            return []

    def get_detailed_question_statistics():
        """より詳細な問題統計を取得する"""
        try:
            # 問題ごとの詳細統計を取得
            stats = db.session.execute(text("""
                SELECT 
                    cs.id as sample_id,
                    cs.title as sample_title,
                    q.id as question_id,
                    q.question_text,
                    COUNT(DISTINCT a.user_id) as total_users,
                    COUNT(a.id) as total_answers,
                    SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) as correct_answers,
                    ROUND(CAST(SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) AS FLOAT) / 
                          CAST(COUNT(a.id) AS FLOAT) * 100, 2) as correct_rate,
                    AVG(a.attempt_count) as avg_attempts
                FROM code_sample cs
                LEFT JOIN question q ON cs.id = q.code_sample_id
                LEFT JOIN answer a ON q.id = a.question_id
                WHERE a.user_id IN (SELECT id FROM user WHERE is_admin = 0)
                GROUP BY cs.id, cs.title, q.id, q.question_text
                ORDER BY cs.id, q.id
            """)).fetchall()

            # 結果を整形
            results = []
            for row in stats:
                results.append({
                    'sample_id': row[0],
                    'sample_title': row[1],
                    'question_id': row[2],
                    'question_text': row[3],
                    'total_users': row[4],
                    'total_answers': row[5],
                    'correct_answers': row[6],
                    'correct_rate': row[7],
                    'avg_attempts': row[8]
                })

            return results

        except Exception as e:
            print(f"詳細統計取得エラー: {str(e)}")
            return []

    return app
    
    

# 直接実行時はデフォルト設定でアプリを作成
if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)


#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import shutil
import app
from models import db, User, CodeSample, Question, UserProgress
import json
import sys

def init_system():
    """システムの初期化処理を行う"""
    print("C Code Quizシステムの初期化を開始します...")
    
    # 必要なディレクトリの作成
    directories = [
        'json',
        'static',
        'static/css',
        'templates',
        'templates/auth',
        'templates/admin',
        'templates/errors'
    ]
    
    for directory in directories:
        os.makedirs(directory, exist_ok=True)
        print(f"ディレクトリを確認/作成しました: {directory}")
    
    # CSSが正しく配置されているか確認
    css_file = 'static/css/style.css'
    if not os.path.exists(css_file):
        print(f"警告: {css_file} が存在しません。CSSファイルを確認してください。")
    else:
        print(f"CSSファイルを確認しました: {css_file}")
    
    # アプリケーションの初期化
    flask_app = app.create_app()
    
    # データベースの初期化
    with flask_app.app_context():
        db.create_all()
        print("データベーステーブルを作成しました。")
        
        # 管理者ユーザーが存在するか確認
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(username='admin', email='admin@example.com', is_admin=True)
            admin.set_password('admin')
            db.session.add(admin)
            db.session.commit()
            print("管理者ユーザーを作成しました:")
            print("- ユーザー名: admin")
            print("- パスワード: admin")
        else:
            print("管理者ユーザーが既に存在します。")
    
    print("初期化が完了しました。以下のコマンドでアプリケーションを起動できます:")
    print("python run.py start")

def fix_templates():
    """テンプレートファイルの問題を修正する"""
    print("テンプレートファイルの修正を開始します...")
    
    templates = [
        'templates/sample_view.html',
        'templates/questions.html'
    ]
    
    for template in templates:
        if os.path.exists(template):
            with open(template, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # ボタンテキストの修正
            content = content.replace('実行する</button>', '実行される</button>')
            content = content.replace('実行しない</button>', '実行されない</button>')
            
            # JavaScript部分の修正（loop-continueの部分）
            start_marker = "// 「実行する」ボタンの処理"
            if start_marker in content:
                start_marker_fixed = "// 「実行される」ボタンの処理"
                content = content.replace(start_marker, start_marker_fixed)
            
            # nextData.status === 'end'の処理を修正
            end_status_marker = "nextData.status === 'end'"
            if end_status_marker in content:
                # この部分の周辺コードを検査して修正が必要かチェック
                if "loopControls.style.display = 'none'" in content:
                    print(f"  - {template}のループ上限処理を修正")
                    old_lines = [
                        "loopMessage.textContent = 'これ以上繰り返しはありません';",
                        "loopControls.style.display = 'none';"
                    ]
                    new_lines = [
                        "// 上限に達した場合も継続して処理する（変更点）",
                        "// ループ回数が上限に達したことをメッセージで表示するが、ボタンは無効にしない",
                        "loopMessage.textContent = '繰り返し回数が上限に達しましたが、引き続き実行できます';",
                        "",
                        "// 履歴を追加",
                        "card.parentNode.insertBefore(currentQuestion, card);",
                        "",
                        "// 次のイテレーション番号を設定（現在の数字に1を加える）",
                        "const nextIteration = currentIteration + 1;",
                        "card.dataset.currentIteration = nextIteration;",
                        "",
                        "// 質問文を更新（繰り返し回数を反映）",
                        "const questionText = card.querySelector('p');",
                        "if (questionText) {",
                        "    const baseQuestion = questionText.textContent;",
                        "    // 質問文中の「X回目」の部分を更新",
                        "    const updatedQuestion = baseQuestion.replace(/(\d+)回目/, `${nextIteration}回目`);",
                        "    questionText.textContent = updatedQuestion;",
                        "}",
                        "",
                        "// 入力欄をクリア",
                        "card.querySelectorAll('input[type=\"text\"]').forEach(input => input.value = '');",
                        "",
                        "// 結果表示をクリア",
                        "resultDiv.textContent = '';",
                        "resultDiv.className = 'result';"
                    ]
                    
                    for old_line in old_lines:
                        if old_line in content:
                            content = content.replace(old_line, "")
                    
                    # 挿入ポイントを見つける
                    insert_point = content.find(end_status_marker) + len(end_status_marker) + 2  # "}) {"の後
                    if insert_point > len(end_status_marker) + 2:
                        # コンテンツを挿入
                        new_content = content[:insert_point] + "\n                    " + "\n                    ".join(new_lines) + content[insert_point:]
                        content = new_content
            
            # 更新されたコンテンツを書き込む
            with open(template, 'w', encoding='utf-8') as f:
                f.write(content)
            
            print(f"テンプレートを修正しました: {template}")
        else:
            print(f"警告: {template} が見つかりません。")
    
    print("テンプレートの修正が完了しました。")

def debug_database():
    """データベースの問題をデバッグする"""
    print("データベースの診断を開始...")
    
    flask_app = app.create_app()
    
    with flask_app.app_context():
        # コードサンプルの確認
        samples = CodeSample.query.all()
        print(f"コードサンプル数: {len(samples)}")
        for sample in samples:
            print(f"  - ID: {sample.id}, タイトル: {sample.title}, 作成者: {sample.created_by}")
            
            # 問題の確認
            questions = Question.query.filter_by(code_sample_id=sample.id).all()
            print(f"    問題数: {len(questions)}")
            for question in questions:
                print(f"      - ID: {question.id}, タイプ: {question.question_type}, 行番号: {question.line_number}")
                
                # ループ情報の確認
                if question.loop_info:
                    loop_info = json.loads(question.loop_info)
                    if loop_info and loop_info.get('is_loop'):
                        print(f"        * ループ問題: 行={loop_info.get('line')}, 繰り返し回数={loop_info.get('total_iterations')}")
            
            # 進捗データの確認
            progress_records = UserProgress.query.filter_by(code_sample_id=sample.id).all()
            print(f"    進捗レコード数: {len(progress_records)}")
            for progress in progress_records:
                print(f"      - ユーザーID: {progress.user_id}, 正解数: {progress.correct_count}/{progress.total_questions}")
        
        # 問題データのない進捗レコードの修正
        progress_records = UserProgress.query.all()
        for progress in progress_records:
            if progress.total_questions == 0:
                question_count = Question.query.filter_by(code_sample_id=progress.code_sample_id).count()
                if question_count > 0:
                    progress.total_questions = question_count
                    print(f"進捗レコードの問題数を修正: user_id={progress.user_id}, code_sample_id={progress.code_sample_id}, total_questions={question_count}")
                    db.session.commit()

def start_app():
    """アプリケーションの起動"""
    flask_app = app.create_app()
    flask_app.debug = True
    print("アプリケーションを起動します...")
    print("http://127.0.0.1:5000/ にアクセスしてください")
    flask_app.run(host='0.0.0.0', port=5000)

def reset_database():
    """データベースをリセットする（開発用）"""
    if input("データベースをリセットします。全てのデータが失われます。続行しますか？ (y/n): ").lower() != 'y':
        print("操作をキャンセルしました。")
        return
    
    print("データベースをリセットしています...")
    
    flask_app = app.create_app()
    
    with flask_app.app_context():
        db.drop_all()
        print("全てのテーブルを削除しました。")
        
        db.create_all()
        print("テーブルを再作成しました。")
        
        # 管理者ユーザーの作成
        admin = User(
            username='admin',
            email='admin@example.com',
            is_admin=True
        )
        admin.set_password('admin')
        db.session.add(admin)
        db.session.commit()
        print("管理者ユーザーを作成しました。")
    
    print("データベースのリセットが完了しました。")

if __name__ == '__main__':
    if len(sys.argv) > 1:
        command = sys.argv[1]
        if command == 'init':
            init_system()
        elif command == 'start':
            start_app()
        elif command == 'reset':
            reset_database()
        elif command == 'debug':
            debug_database()
        elif command == 'fix':
            fix_templates()
        else:
            print("無効なコマンドです。'init', 'start', 'reset', 'debug', 'fix' を使用してください。")
    else:
        print("使用方法:")
        print("  python run.py init   - システムの初期化")
        print("  python run.py start  - アプリケーションの起動")
        print("  python run.py reset  - データベースのリセット")
        print("  python run.py debug  - データベースの診断")
        print("  python run.py fix    - テンプレートファイルの修正")
# models.py の修正
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from flask_login import UserMixin
from sqlalchemy.orm import deferred

db = SQLAlchemy()

class User(db.Model, UserMixin):
    """ユーザーモデル"""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # リレーションシップ
    answers = db.relationship('Answer', backref='user', lazy='dynamic')
    # 追加: UserProgressとのリレーションシップ
    progress = db.relationship('UserProgress', backref='user', lazy='dynamic')
    
    def set_password(self, password):
        """パスワードをハッシュ化して保存する"""
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        """パスワードをチェックする"""
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<User {self.username}>'


class CodeSample(db.Model):
    """Cコードサンプルモデル"""
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    code = db.Column(db.Text, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # リレーションシップ
    questions = db.relationship('Question', backref='code_sample', lazy='dynamic')
    
    def __repr__(self):
        return f'<CodeSample {self.title}>'


class Question(db.Model):
    """問題モデル"""
    id = db.Column(db.Integer, primary_key=True)
    code_sample_id = db.Column(db.Integer, db.ForeignKey('code_sample.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    correct_answer = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(50))  # 'value', 'loop', 'pointer', 'array', etc.
    line_number = db.Column(db.Integer)
    comment_marker = db.Column(db.String(10))
    variables = db.Column(db.Text)  # JSON文字列として変数名を保存
    
    # ループ問題の場合、ループ情報をJSON文字列として保存
    loop_info = db.Column(db.Text)  
    
    # リレーションシップ
    answers = db.relationship('Answer', backref='question', lazy='dynamic')
    
    def __repr__(self):
        return f'<Question {self.id} for CodeSample {self.code_sample_id}>'


# models.py の Answer クラスを修正
# models.py の Answer モデルを修正
class Answer(db.Model):
    """回答履歴モデル"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)
    code_sample_id = db.Column(db.Integer, db.ForeignKey('code_sample.id'), nullable=False)  # 追加
    user_answer = db.Column(db.Text)
    is_correct = db.Column(db.Boolean, default=False)
    iteration = db.Column(db.Integer, default=1)  # ループ問題の場合の繰り返し回数
    attempt_count = db.Column(db.Integer, default=1)  # 同じ問題に対する挑戦回数
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    variable_name = db.Column(db.String(50), nullable=True)  # 変数名を追加
    
    # 既存のカラム
    correct_answer = db.Column(db.Text, nullable=True)
    partial_correct_info = db.Column(db.Text, nullable=True)
    
    # リレーションシップを追加
    code_sample = db.relationship('CodeSample', backref='answers', lazy='joined')

    
    def __repr__(self):
        return f'<Answer {self.id} by User {self.user_id} for Question {self.question_id}>'


# models.py の UserProgress クラスを修正
class UserProgress(db.Model):
    """ユーザー進捗モデル"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    code_sample_id = db.Column(db.Integer, db.ForeignKey('code_sample.id'), nullable=False)
    completed = db.Column(db.Boolean, default=False)
    correct_count = db.Column(db.Integer, default=0)
    total_questions = db.Column(db.Integer, default=0)
    last_accessed = db.Column(db.DateTime, default=datetime.utcnow)
    variable_progress = db.Column(db.Text, default='{}')  # 変数ごとの進捗を追加
    
    # 追加: CodeSampleとのリレーションシップ
    sample = db.relationship('CodeSample', backref='progress_records', lazy='joined')
    
    # ユニーク制約
    __table_args__ = (db.UniqueConstraint('user_id', 'code_sample_id'),)
    
    def __repr__(self):
        return f'<UserProgress for User {self.user_id} on CodeSample {self.code_sample_id}>'
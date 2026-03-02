import os
from datetime import timedelta

class Config:
    """アプリケーション設定クラス"""
    # 基本設定
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    
    # データベース設定
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///app.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # セッション設定
    PERMANENT_SESSION_LIFETIME = timedelta(days=31)
    
    # アップロード設定
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 最大16MB
    
    # 管理者設定
    ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME') or 'admin'
    ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL') or 'admin@example.com'
    ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD') or 'admin'


class DevelopmentConfig(Config):
    """開発環境設定"""
    DEBUG = True
    

class TestingConfig(Config):
    """テスト環境設定"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False


class ProductionConfig(Config):
    """本番環境設定"""
    DEBUG = False
    TESTING = False
    
    # 本番環境ではより強力なシークレットキーを使用
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'very-secure-production-key'
    
    # 本番環境ではPostgreSQLを使用
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'postgresql://user:pass@localhost/cquiz'


# 環境ごとの設定を辞書で管理
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
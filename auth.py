from flask import Blueprint, render_template, redirect, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from urllib.parse import urlparse
from models import db, User
from forms import LoginForm, RegistrationForm

# 認証用のBlueprintを作成
auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """ログイン処理"""
    # すでにログインしている場合はリダイレクト
    if current_user.is_authenticated:
        return redirect('/')
        
    form = LoginForm()
    if form.validate_on_submit():
        # ユーザー検索
        user = User.query.filter_by(username=form.username.data).first()
        
        # ユーザーが存在しないか、パスワードが間違っている場合
        if user is None or not user.check_password(form.password.data):
            flash('ユーザー名またはパスワードが無効です', 'danger')
            return redirect('/auth/login')
            
        # ログイン処理
        login_user(user, remember=form.remember_me.data)
        
        # リダイレクト先の処理
        next_page = request.args.get('next')
        if not next_page or urlparse(next_page).netloc != '':
            next_page = '/'
            
        flash(f'ようこそ {user.username} さん', 'success')
        return redirect(next_page)
        
    return render_template('auth/login.html', title='ログイン', form=form)


@auth_bp.route('/logout')
def logout():
    """ログアウト処理"""
    logout_user()
    flash('ログアウトしました', 'info')
    return redirect('/')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """ユーザー登録処理"""
    # すでにログインしている場合はリダイレクト
    if current_user.is_authenticated:
        return redirect('/')
        
    form = RegistrationForm()
    if form.validate_on_submit():
        # 新規ユーザーの作成
        user = User(
            username=form.username.data,
            email=form.email.data,
            is_admin=form.is_admin.data
        )
        user.set_password(form.password.data)
        
        # データベースに保存
        db.session.add(user)
        db.session.commit()
        
        flash('アカウントが作成されました。ログインしてください。', 'success')
        return redirect('/auth/login')
        
    return render_template('auth/register.html', title='ユーザー登録', form=form)


@auth_bp.route('/profile')
@login_required
def profile():
    """ユーザープロフィール表示"""
    return render_template('auth/profile.html', title='プロフィール')
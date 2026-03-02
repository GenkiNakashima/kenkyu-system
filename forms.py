from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError
from models import User

class LoginForm(FlaskForm):
    """ログインフォーム"""
    username = StringField('ユーザー名', validators=[DataRequired()])
    password = PasswordField('パスワード', validators=[DataRequired()])
    remember_me = BooleanField('ログインを記憶する')
    submit = SubmitField('ログイン')


class RegistrationForm(FlaskForm):
    """ユーザー登録フォーム"""
    username = StringField('ユーザー名', validators=[DataRequired(), Length(min=3, max=64)])
    email = StringField('メールアドレス', validators=[DataRequired(), Email()])
    password = PasswordField('パスワード', validators=[DataRequired(), Length(min=6)])
    password2 = PasswordField(
        'パスワード（確認）', 
        validators=[DataRequired(), EqualTo('password', message='パスワードが一致しません')]
    )
    is_admin = BooleanField('管理者としての登録')
    submit = SubmitField('登録')

    def validate_username(self, username):
        """ユーザー名の重複チェック"""
        user = User.query.filter_by(username=username.data).first()
        if user is not None:
            raise ValidationError('このユーザー名は既に使用されています。別のユーザー名を選択してください。')

    def validate_email(self, email):
        """メールアドレスの重複チェック"""
        user = User.query.filter_by(email=email.data).first()
        if user is not None:
            raise ValidationError('このメールアドレスは既に登録されています。別のメールアドレスを使用してください。')


class CodeSampleForm(FlaskForm):
    """Cコードサンプル登録フォーム"""
    title = StringField('タイトル', validators=[DataRequired(), Length(max=100)])
    description = TextAreaField('説明', validators=[Length(max=500)])
    code = TextAreaField('コード', validators=[DataRequired()])
    submit = SubmitField('登録')


class SearchForm(FlaskForm):
    """検索フォーム"""
    query = StringField('検索キーワード', validators=[DataRequired()])
    submit = SubmitField('検索')
import os

from dotenv import load_dotenv
from flask import Flask, render_template
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app():
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    default_db = "sqlite:///" + os.path.join(base_dir, "instance", "finance.db")

    secret_key = os.environ.get("SECRET_KEY")
    if not secret_key:
        if os.environ.get("FLASK_ENV") == "production":
            raise RuntimeError("SECRET_KEY is not set")
        secret_key = "dev-secret-change-me"

    app.config.update(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", default_db),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    # Railway/Render иногда отдают postgres:// — SQLAlchemy 2 требует postgresql://
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgres://"):
        app.config["SQLALCHEMY_DATABASE_URI"] = app.config[
            "SQLALCHEMY_DATABASE_URI"
        ].replace("postgres://", "postgresql://", 1)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Войдите, чтобы продолжить."
    login_manager.login_message_category = "warning"

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from .auth import auth_bp
    from .routes import main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    from .seed import seed_command

    app.cli.add_command(seed_command)

    @app.template_filter("money")
    def money(value):
        try:
            number = float(value or 0)
        except (TypeError, ValueError):
            number = 0.0
        text = f"{number:,.2f}".replace(",", " ").replace(".", ",")
        return f"{text} ₽"

    @app.template_filter("dt")
    def dt(value, fmt="%d.%m.%Y"):
        return value.strftime(fmt) if value else ""

    @app.template_filter("initials")
    def initials(name):
        parts = [p for p in (name or "").split() if p]
        return "".join(p[0].upper() for p in parts[:2]) or "?"

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("403.html"), 403

    with app.app_context():
        db.create_all()

        # Автозапуск демо-данных для отдельного стенда (SEED_DEMO=1)
        if os.environ.get("SEED_DEMO") == "1":
            from .seed import ensure_demo_data
            ensure_demo_data()

    return app

# Main entry point of the Personal Assistant Application.
# Run: python app.py  ->  Open: http://127.0.0.1:5000

import os

from flask import Flask, flash, redirect, request, session, url_for

from controllers import current_user, get_db, get_now, run_system_clock
from controllers.auth_controller import auth_bp
from controllers.dashboard_controller import dashboard_bp
from controllers.finance_controller import finance_bp
from controllers.planner_controller import planner_bp
from models.database import Database, StorageInterface
from models.notification import format_money

PUBLIC_ENDPOINTS = ["auth.login", "auth.register", "auth.logout", "static"]


def create_app(db_or_path=None):
    app = Flask(__name__)
    app.secret_key = "personal-assistant-student-project-key"

    # Dependency Injection (SOLID — DIP): accepts any StorageInterface or a file path.
    if isinstance(db_or_path, StorageInterface):
        app.config["DATABASE"] = db_or_path
    else:
        if db_or_path is None:
            db_or_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "app_data.json")
        app.config["DATABASE"] = Database(db_or_path)

    app.register_blueprint(auth_bp)
    app.register_blueprint(planner_bp)
    app.register_blueprint(finance_bp)
    app.register_blueprint(dashboard_bp)
    app.jinja_env.filters["money"] = format_money

    @app.before_request
    def check_clock_and_session():
        if request.endpoint == "static":
            return
        db, now = get_db(), get_now()
        new_reminders = run_system_clock(db, now)

        sid = session.get("session_id")
        if sid:
            s = db.find_session(sid)
            if s is None:
                session.clear()
            elif s.is_expired(now):
                s.end()
                db.save()
                session.clear()
                if request.endpoint not in PUBLIC_ENDPOINTS:
                    flash("Session expired after 30 minutes of inactivity. Please log in again.", "info")
                    return redirect(url_for("auth.login"))
            else:
                s.touch(now)
                db.save()

        user = current_user()
        if request.endpoint not in PUBLIC_ENDPOINTS and user is None:
            return redirect(url_for("auth.login"))
        if user:
            for r in new_reminders:
                if r.user_id == user.user_id:
                    flash(r.build_message(), "notification")

    @app.context_processor
    def inject_user():
        user = current_user()
        unread = len(get_db().undismissed_notifications(user.user_id)) if user else 0
        return {"current_user": user, "unread_notifications_count": unread}

    @app.errorhandler(403)
    def access_denied(_):
        return "<h1>403 - Access Denied</h1><p>You can only access your own data.</p>", 403

    return app


if __name__ == "__main__":
    create_app().run(debug=True)

import os

from flask import Flask, flash, redirect, request, session, url_for

from controllers import current_user, get_db, get_now, run_system_clock
from controllers.auth_controller import auth_bp
from controllers.dashboard_controller import dashboard_bp
from controllers.finance_controller import finance_bp
from controllers.planner_controller import planner_bp
from models.database import Database, StorageInterface
from models.notification import format_money

PUBLIC_PAGES = ["auth.login", "auth.register", "auth.logout", "static"]


def create_app(db_or_path=None):
    app = Flask(__name__)
    app.secret_key = "my_secret_123"

    if isinstance(db_or_path, StorageInterface):
        app.config["DATABASE"] = db_or_path
    else:
        if db_or_path is None:
            folder = os.path.dirname(os.path.abspath(__file__))
            db_or_path = os.path.join(folder, "data", "app_data.json")
        app.config["DATABASE"] = Database(db_or_path)

    app.register_blueprint(auth_bp)
    app.register_blueprint(planner_bp)
    app.register_blueprint(finance_bp)
    app.register_blueprint(dashboard_bp)

    @app.template_filter("money")
    def money_filter(value):
        return format_money(value)

    @app.before_request
    def check_clock_and_session():
        if request.endpoint == "static":
            return
        db = get_db()
        now = get_now()
        new_reminders = run_system_clock(db, now)

        session_id = session.get("session_id")
        if session_id is not None:
            user_session = db.find_session(session_id)
            if user_session is None:
                session.clear()
            elif user_session.is_expired(now):
                user_session.end()
                db.save()
                session.clear()
                if request.endpoint not in PUBLIC_PAGES:
                    flash("Session expired after 30 minutes of inactivity. Please log in again.", "info")
                    return redirect(url_for("auth.login"))
            else:
                user_session.touch(now)
                db.save()

        user = current_user()
        if request.endpoint not in PUBLIC_PAGES and user is None:
            return redirect(url_for("auth.login"))

        if user is not None:
            for rem in new_reminders:
                if rem.user_id == user.user_id:
                    flash(rem.build_message(), "notification")

    @app.context_processor
    def share_user():
        user = current_user()
        unread = 0
        if user is not None:
            unread = len(get_db().find_undismissed_notifications(user.user_id))
        return {"current_user": user, "unread_notifications_count": unread}

    @app.errorhandler(403)
    def access_denied(err):
        return "<h2>403 Forbidden</h2><p>You cannot open this item.</p>", 403

    return app


if __name__ == "__main__":
    create_app().run(debug=True)

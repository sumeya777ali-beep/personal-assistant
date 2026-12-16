from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from controllers import current_user, get_db, get_now, today_str
from models.user import CURRENCIES, Session, User

auth_bp = Blueprint("auth", __name__)
LOGIN_ERROR = "Invalid email or password"


@auth_bp.route("/")
def home():
    return redirect(url_for("dashboard.dashboard"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    errors = []
    if request.method == "POST":
        db = get_db()
        name = request.form.get("full_name", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm = request.form.get("confirmation", "")

        user = User(0, name, email)
        errors = user.register(name, email, password, confirm)
        if email.strip() != "" and db.find_user_by_email(email) is not None:
            errors.append("This email is already registered.")
        if len(errors) == 0:
            user.user_id = db.next_id()
            db.users.append(user)
            db.save()
            flash("Account created successfully. Please log in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("register.html", errors=errors, form=request.form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        db = get_db()
        now = get_now()
        user = db.find_user_by_email(request.form.get("email", ""))
        password = request.form.get("password", "")

        if user is None:
            error = LOGIN_ERROR
        elif user.is_locked(now):
            minutes = user.remaining_lock_minutes(now)
            error = "Account locked. Try again in " + str(minutes) + " minute(s)."
        elif not user.verify_password(password):
            user.record_failed_attempt()
            if user.get_failed_attempts() >= 5:
                user.lock(now)
                minutes = user.remaining_lock_minutes(now)
                error = "Account locked. Try again in " + str(minutes) + " minute(s)."
            else:
                error = LOGIN_ERROR
            db.save()
        else:
            user.reset_failed_attempts()
            new_session = Session.start(user, now)
            db.sessions.append(new_session)
            db.save()
            session.clear()
            session["session_id"] = new_session.session_id
            unread = len(db.find_undismissed_notifications(user.user_id))
            if unread > 0:
                flash("You have " + str(unread) + " notification(s).", "notification")
            return redirect(url_for("dashboard.dashboard"))
    return render_template("login.html", error=error, form=request.form)


@auth_bp.route("/logout")
def logout():
    db = get_db()
    user_session = db.find_session(session.get("session_id"))
    if user_session is not None:
        user_session.end()
        db.save()
    session.clear()
    flash("Logged out.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile():
    user = current_user()
    errors = []
    if request.method == "POST":
        errors = user.update_profile(
            request.form.get("full_name", ""),
            request.form.get("phone", ""),
            request.form.get("date_of_birth", ""),
            request.form.get("currency", ""),
            today_str(),
        )
        if len(errors) == 0:
            get_db().save()
            flash("Profile saved.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("profile.html", user=user, errors=errors, pw_errors=[],
                           form=request.form, currencies=CURRENCIES)


@auth_bp.route("/change-password", methods=["POST"])
def change_password():
    user = current_user()
    db = get_db()
    pw_errors = user.change_password(
        request.form.get("current_password", ""),
        request.form.get("new_password", ""),
        request.form.get("confirmation", ""),
    )
    if len(pw_errors) == 0:
        db.end_all_user_sessions(user.user_id)
        db.save()
        session.clear()
        flash("Password changed. Please log in with your new password.", "success")
        return redirect(url_for("auth.login"))
    return render_template("profile.html", user=user, errors=[], pw_errors=pw_errors,
                           form=request.form, currencies=CURRENCIES)

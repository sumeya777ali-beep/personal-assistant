# DashboardController: Dashboard, Filtered Summaries & Notifications (FR9, FR10).

from datetime import timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import budget_info, current_user, get_db, get_now, period_dates
from models.planner import GoalStatus, TaskStatus

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
def dashboard():
    user, db, now = current_user(), get_db(), get_now()
    week_ahead = now + timedelta(days=7)

    appts = [a for a in db.user_items(db.appointments, user.user_id)
             if now <= a.start_datetime() <= week_ahead]
    appts.sort(key=lambda a: a.start_datetime())

    events = [e for e in db.user_items(db.events, user.user_id)
              if now <= e.get_datetime() <= week_ahead]
    events.sort(key=lambda e: e.get_datetime())

    tasks = [t for t in db.user_items(db.tasks, user.user_id) if t.get_status() != TaskStatus.COMPLETED]
    tasks.sort(key=lambda t: f"{t.due_date} {t.due_time}")

    goals = [g for g in db.user_items(db.goals, user.user_id) if g.get_status() == GoalStatus.ACTIVE]

    exps = db.user_items(db.expenses, user.user_id)
    today = now.date().isoformat()
    open_budgets = [budget_info(db, b, exps) for b in db.user_items(db.budgets, user.user_id)
                    if b.is_open() and b.start_date <= today <= b.end_date]

    return render_template("dashboard.html",
                           upcoming_appointments=appts[:5],
                           upcoming_events=events[:5],
                           pending_tasks=tasks,
                           active_goals=goals,
                           open_budgets=open_budgets,
                           notification_count=len(db.undismissed_notifications(user.user_id)))


@dashboard_bp.route("/summaries")
def summaries():
    user, db = current_user(), get_db()
    period = request.args.get("period", "month")
    cat_filter = request.args.get("category", "all")
    st, et = request.args.get("start_date", ""), request.args.get("end_date", "")

    sd, ed, f_err = period_dates(period, st, et, get_now().date())
    categories = db.user_categories(user.user_id)
    cid = next((c.category_id for c in categories if str(c.category_id) == cat_filter), None)
    if period not in ("week", "month", "custom"):
        f_err = "Choose a valid period."
    if not f_err and cat_filter != "all" and cid is None:
        f_err = "Please choose a valid category."

    goals, active_cnt, completed_cnt = [], 0, 0
    for g in db.user_items(db.goals, user.user_id):
        if not f_err and (g.target_date == "" or (sd <= g.target_date <= ed)):
            goals.append(g)
            if g.get_status() == GoalStatus.COMPLETED:
                completed_cnt += 1
            else:
                active_cnt += 1

    exps = db.user_items(db.expenses, user.user_id)
    total_exp, cat_totals = Decimal("0.00"), {}
    for e in exps:
        if not f_err and (sd <= e.date <= ed) and (cid is None or e.category_id == cid):
            total_exp += e.amount
            cname = db.category_name(e.category_id)
            cat_totals[cname] = cat_totals.get(cname, Decimal("0.00")) + e.amount

    matching_budgets = []
    for b in db.user_items(db.budgets, user.user_id):
        if not f_err and b.start_date <= ed and sd <= b.end_date:
            if cid is None or b.category_id is None or b.category_id == cid:
                matching_budgets.append(budget_info(db, b, exps))

    return render_template("summaries.html", period=period, category_filter=cat_filter,
                           start_date=st, end_date=et, display_start=sd, display_end=ed,
                           filter_error=f_err, categories=categories,
                           matching_goals=goals, active_count=active_cnt, completed_count=completed_cnt,
                           total_expenses=total_exp, category_totals=cat_totals,
                           matching_budgets=matching_budgets)


@dashboard_bp.route("/notifications")
def list_notifications():
    user, db = current_user(), get_db()
    notes = list(reversed(db.undismissed_notifications(user.user_id)))
    return render_template("notifications.html", notifications=notes)


@dashboard_bp.route("/notifications/<int:notification_id>/dismiss", methods=["POST"])
def dismiss_notification(notification_id):
    user, db = current_user(), get_db()
    note = db.find_owned(db.notifications, "notification_id", notification_id, user.user_id)
    if note is None:
        abort(403)
    note.dismiss()
    db.save()
    flash("Notification dismissed.", "success")
    return redirect(url_for("dashboard.list_notifications"))

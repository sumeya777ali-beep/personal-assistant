from datetime import timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import budget_info, current_user, get_db, get_now, period_dates
from models.planner import GoalStatus, ReminderScheduler, TaskStatus

dashboard_bp = Blueprint("dashboard", __name__)


def appt_time_key(appt):
    return appt.start_datetime()


def event_time_key(event):
    return event.get_datetime()


def task_due_key(task):
    return task.due_date + " " + task.due_time


@dashboard_bp.route("/dashboard")
def dashboard():
    user = current_user()
    db = get_db()
    now = get_now()
    week_ahead = now + timedelta(days=7)

    appts = []
    for appt in db.user_items(db.appointments, user.user_id):
        if now <= appt.start_datetime() <= week_ahead:
            appts.append(appt)
    appts.sort(key=appt_time_key)

    events = []
    for ev in db.user_items(db.events, user.user_id):
        if now <= ev.get_datetime() <= week_ahead:
            events.append(ev)
    events.sort(key=event_time_key)

    tasks = []
    for task in db.user_items(db.tasks, user.user_id):
        if task.get_status() != TaskStatus.COMPLETED:
            tasks.append(task)
    tasks.sort(key=task_due_key)

    goals = []
    for goal in db.user_items(db.goals, user.user_id):
        if goal.get_status() == GoalStatus.ACTIVE:
            goals.append(goal)

    expenses = db.user_items(db.expenses, user.user_id)
    today = now.strftime("%Y-%m-%d")
    open_budgets = []
    for budget in db.user_items(db.budgets, user.user_id):
        if budget.is_open() and budget.start_date <= today <= budget.end_date:
            open_budgets.append(budget_info(db, budget, expenses))

    unread_count = len(db.find_undismissed_notifications(user.user_id))
    return render_template(
        "dashboard.html",
        upcoming_appointments=appts[:5],
        upcoming_events=events[:5],
        pending_tasks=tasks,
        active_goals=goals,
        open_budgets=open_budgets,
        notification_count=unread_count,
    )


@dashboard_bp.route("/summaries")
def summaries():
    user = current_user()
    db = get_db()
    period = request.args.get("period", "month")
    cat_filter = request.args.get("category", "all")
    start_text = request.args.get("start_date", "")
    end_text = request.args.get("end_date", "")

    start_date, end_date, filter_error = period_dates(period, start_text, end_text, get_now().date())
    categories = db.user_categories(user.user_id)

    cat_id = None
    for cat in categories:
        if str(cat.category_id) == cat_filter:
            cat_id = cat.category_id
            break

    invalid_category = False
    if cat_filter != "all" and cat_id is None:
        invalid_category = True

    if period not in ["week", "month", "custom"]:
        filter_error = "Choose a valid period."
    if filter_error == "" and invalid_category:
        filter_error = "Please choose a valid category."

    goals = []
    active_count = 0
    completed_count = 0
    for goal in db.user_items(db.goals, user.user_id):
        if filter_error == "" and (goal.target_date == "" or (start_date <= goal.target_date <= end_date)):
            goals.append(goal)
            if goal.get_status() == GoalStatus.COMPLETED:
                completed_count = completed_count + 1
            else:
                active_count = active_count + 1

    expenses = db.user_items(db.expenses, user.user_id)
    total_exp = Decimal("0.00")
    cat_totals = {}
    for exp in expenses:
        if filter_error == "" and (start_date <= exp.date <= end_date):
            if cat_id is None or exp.category_id == cat_id:
                total_exp = total_exp + exp.amount
                cname = db.category_name(exp.category_id)
                if cname not in cat_totals:
                    cat_totals[cname] = Decimal("0.00")
                cat_totals[cname] = cat_totals[cname] + exp.amount

    matching_budgets = []
    for budget in db.user_items(db.budgets, user.user_id):
        if filter_error == "" and budget.start_date <= end_date and start_date <= budget.end_date:
            if cat_id is None or budget.category_id is None or budget.category_id == cat_id:
                matching_budgets.append(budget_info(db, budget, expenses))

    return render_template(
        "summaries.html",
        period=period,
        category_filter=cat_filter,
        invalid_category=invalid_category,
        start_date=start_text,
        end_date=end_text,
        display_start=start_date,
        display_end=end_date,
        filter_error=filter_error,
        categories=categories,
        matching_goals=goals,
        active_count=active_count,
        completed_count=completed_count,
        total_expenses=total_exp,
        category_totals=cat_totals,
        matching_budgets=matching_budgets,
    )


@dashboard_bp.route("/notifications")
def list_notifications():
    user = current_user()
    db = get_db()
    notes = db.find_undismissed_notifications(user.user_id)
    notes.reverse()
    scheduler = ReminderScheduler()
    refresh_seconds = scheduler.check_interval_minutes * 60
    return render_template("notifications.html", notifications=notes, refresh_seconds=refresh_seconds)


@dashboard_bp.route("/notifications/<int:notification_id>/dismiss", methods=["POST"])
def dismiss_notification(notification_id):
    user = current_user()
    db = get_db()
    note = db.find_owned(db.notifications, "notification_id", notification_id, user.user_id)
    if note is None:
        abort(403)
    note.dismiss()
    db.save()
    flash("Notification dismissed.", "success")
    return redirect(url_for("dashboard.list_notifications"))

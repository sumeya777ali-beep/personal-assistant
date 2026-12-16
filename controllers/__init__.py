import calendar
from datetime import datetime, timedelta
from decimal import Decimal

from flask import current_app, session

from models.finance import BudgetCalculator, BudgetStatus, read_date
from models.notification import BudgetExceededAlert, ThresholdAlert
from models.planner import ReminderScheduler


def get_db():
    return current_app.config["DATABASE"]


def get_now():
    test_clock = current_app.config.get("TEST_NOW")
    if test_clock is not None:
        return test_clock
    return datetime.now()


def today_str():
    return get_now().strftime("%Y-%m-%d")


def current_user():
    session_id = session.get("session_id")
    if not session_id:
        return None
    user_session = get_db().find_session(session_id)
    if user_session is None:
        return None
    return get_db().find_user_by_id(user_session.user_id)


def to_int(text):
    clean = str(text).strip()
    if clean == "":
        return None
    for ch in clean:
        if ch not in "0123456789":
            return None
    return int(clean)


def run_system_clock(db, now):
    for task in db.tasks:
        task.mark_overdue_if_past(now)
    today = now.strftime("%Y-%m-%d")
    for budget in db.budgets:
        budget.close_if_ended(today)
    scheduler = ReminderScheduler()
    new_notes = scheduler.check_due_reminders(db.events, now)
    for note in new_notes:
        note.notification_id = db.next_id()
        db.notifications.append(note)
    db.save()
    return new_notes


def remove_budget_alerts(db, budget_id, alert_type):
    kept = []
    for note in db.notifications:
        if isinstance(note, alert_type) and note.budget_id == budget_id:
            continue
        kept.append(note)
    db.notifications = kept


def refresh_budgets(db, user_id, now):
    calc = BudgetCalculator()
    expenses = db.user_items(db.expenses, user_id)
    created = []
    for budget in db.user_items(db.budgets, user_id):
        new_alerts = calc.evaluate_alerts(budget, expenses, now)
        for alert in new_alerts:
            alert.notification_id = db.next_id()
            db.notifications.append(alert)
            created.append(alert)
        if budget.status == BudgetStatus.NORMAL:
            remove_budget_alerts(db, budget.budget_id, ThresholdAlert)
            remove_budget_alerts(db, budget.budget_id, BudgetExceededAlert)
        elif budget.status == BudgetStatus.THRESHOLD_REACHED:
            remove_budget_alerts(db, budget.budget_id, BudgetExceededAlert)
    db.save()
    return created


def budget_info(db, budget, expenses):
    calc = BudgetCalculator()
    spent = calc.total_expenses(budget, expenses)
    over = spent - budget.amount
    if over < Decimal("0.00"):
        over = Decimal("0.00")
    return {
        "budget": budget,
        "category_name": db.category_name(budget.category_id),
        "spent": spent,
        "remaining": calc.remaining(budget, expenses),
        "percent": calc.percent_used(budget, expenses),
        "exceeded": over,
    }


def period_dates(period, start_text, end_text, today):
    if period == "week":
        monday = today - timedelta(days=today.weekday())
        sunday = monday + timedelta(days=6)
        return monday.strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d"), ""
    if period == "month":
        last_day = calendar.monthrange(today.year, today.month)[1]
        first_date = today.replace(day=1).strftime("%Y-%m-%d")
        last_date = today.replace(day=last_day).strftime("%Y-%m-%d")
        return first_date, last_date, ""
    if period == "custom":
        start_val = read_date(start_text)
        end_val = read_date(end_text)
        if start_val is None or end_val is None:
            return "", "", "Enter both start date and end date."
        if end_text < start_text:
            return "", "", "End date cannot be before start date."
        return start_text, end_text, ""
    if period == "all":
        return "", "", ""
    return "", "", "Choose a valid period."

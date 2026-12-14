# Shared helper functions for the Controller layer (C in MVC).

import calendar
from datetime import datetime, timedelta

from flask import current_app, session

from models.finance import BudgetCalculator, BudgetStatus
from models.notification import BudgetExceededAlert, ThresholdAlert
from models.planner import ReminderScheduler
from models.user import is_valid_date


def get_db():
    return current_app.config["DATABASE"]


def get_now():
    return current_app.config.get("TEST_NOW") or datetime.now()


def today_str():
    return get_now().strftime("%Y-%m-%d")


def current_user():
    sid = session.get("session_id")
    if not sid:
        return None
    s = get_db().find_session(sid)
    return get_db().find_user_by_id(s.user_id) if s else None


def to_int(text):
    t = str(text).strip()
    return int(t) if t.isdigit() else None


def run_system_clock(db, now):
    for task in db.tasks:
        task.mark_overdue_if_past(now)
    today = now.strftime("%Y-%m-%d")
    for budget in db.budgets:
        budget.close_if_ended(today)
    new_notes = ReminderScheduler().check_due_reminders(db.events, now)
    for note in new_notes:
        note.notification_id = db.next_id()
        db.notifications.append(note)
    db.save()
    return new_notes


def remove_budget_alerts(db, budget_id, cls):
    db.notifications = [n for n in db.notifications
                        if not (isinstance(n, cls) and n.budget_id == budget_id)]


def refresh_budgets(db, uid, now):
    calc = BudgetCalculator()
    expenses = db.user_items(db.expenses, uid)
    created = []
    for b in db.user_items(db.budgets, uid):
        for alert in calc.evaluate_alerts(b, expenses, now):
            alert.notification_id = db.next_id()
            db.notifications.append(alert)
            created.append(alert)
        if b.status == BudgetStatus.NORMAL:
            remove_budget_alerts(db, b.budget_id, ThresholdAlert)
            remove_budget_alerts(db, b.budget_id, BudgetExceededAlert)
        elif b.status == BudgetStatus.THRESHOLD_REACHED:
            remove_budget_alerts(db, b.budget_id, BudgetExceededAlert)
    db.save()
    return created


def budget_info(db, budget, expenses):
    calc = BudgetCalculator()
    spent = calc.total_expenses(budget, expenses)
    return {
        "budget": budget,
        "category_name": db.category_name(budget.category_id),
        "spent": spent,
        "remaining": calc.remaining(budget, expenses),
        "percent": calc.percent_used(budget, expenses),
        "exceeded": max(spent - budget.amount, 0),
    }


def period_dates(period, start_text, end_text, today):
    if period == "week":
        mon = today - timedelta(days=today.weekday())
        return mon.strftime("%Y-%m-%d"), (mon + timedelta(days=6)).strftime("%Y-%m-%d"), ""
    if period == "month":
        last = calendar.monthrange(today.year, today.month)[1]
        return today.replace(day=1).strftime("%Y-%m-%d"), today.replace(day=last).strftime("%Y-%m-%d"), ""
    if period == "custom":
        if (not is_valid_date(start_text) or not is_valid_date(end_text)
                or datetime.strptime(start_text, "%Y-%m-%d").date().isoformat() != start_text
                or datetime.strptime(end_text, "%Y-%m-%d").date().isoformat() != end_text):
            return "", "", "Enter both start date and end date."
        if end_text < start_text:
            return "", "", "End date cannot be before start date."
        return start_text, end_text, ""
    if period == "all":  # Used by the Expenses page.
        return "", "", ""
    return "", "", "Choose a valid period."

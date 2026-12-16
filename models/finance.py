# Category, Budget, Expense and BudgetCalculator (FR5, FR6 — Decimal arithmetic C4).

import calendar
import re
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from models.notification import BudgetExceededAlert, ThresholdAlert
from models.user import DT_FMT, is_valid_date

DEFAULT_CATEGORIES = ["Food and Groceries", "Transport", "Rent and Utilities",
                      "Education", "Entertainment", "Health", "Shopping", "Other"]


def parse_amount(text):
    # Plain decimal input only; do not accept exponents, NaN or infinity.
    t = str(text).strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", t):
        return None
    try:
        val = Decimal(t)
        if val <= 0 or val != val.quantize(Decimal("0.01")):
            return None
        return val
    except InvalidOperation:
        return None


def parse_threshold(text):
    t = str(text).strip()
    if t == "":
        return 80
    if not re.fullmatch(r"[0-9]{1,3}", t):
        return None
    value = int(t)
    return value if 1 <= value <= 100 else None


def _budget_date(text):
    # Canonical ISO dates allow reliable inclusive range comparisons.
    try:
        value = datetime.strptime(text, "%Y-%m-%d").date()
        return value if value.isoformat() == text else None
    except (TypeError, ValueError):
        return None


class PeriodType:
    WEEKLY, MONTHLY, CUSTOM = "Weekly", "Monthly", "Custom"
    ALL = [WEEKLY, MONTHLY, CUSTOM]


class BudgetStatus:
    NORMAL = "Normal"
    THRESHOLD_REACHED = "Threshold reached"
    OVERSPENT = "Overspent"
    CLOSED = "Closed"


class Category:
    def __init__(self, category_id, user_id, name, is_default=False):
        self.category_id = category_id
        self.user_id = user_id
        self.name = name.strip()
        self.is_default = is_default

    def rename(self, new_name):
        if self.is_default or new_name.strip() == "":
            return False
        self.name = new_name.strip()
        return True

    def has_expenses(self, expenses):
        return any(e.category_id == self.category_id for e in expenses)

    def to_dict(self):
        return {"category_id": self.category_id, "user_id": self.user_id,
                "name": self.name, "is_default": self.is_default}

    @staticmethod
    def from_dict(d):
        return Category(d["category_id"], d["user_id"], d["name"], d["is_default"])


class Budget:
    def __init__(self, budget_id, user_id, name, amount, period_type, start_date,
                 end_date="", category_id=None, threshold_percent=80, status=BudgetStatus.NORMAL):
        self.budget_id = budget_id
        self.user_id = user_id
        self.name = name.strip()
        self.amount = amount
        self.period_type = period_type
        self.start_date = start_date.strip()
        self.end_date = end_date.strip()
        self.category_id = category_id   # None means "All categories"
        self.threshold_percent = threshold_percent
        self.status = status
        start = _budget_date(self.start_date)
        if self.period_type in (PeriodType.WEEKLY, PeriodType.MONTHLY):
            self.end_date = ""
            if start:
                try:
                    if self.period_type == PeriodType.WEEKLY:
                        end = start + timedelta(days=6)
                    else:
                        # Inclusive month: day before next month's anniversary,
                        # or the last day of next month if that day does not exist.
                        year, month = start.year, start.month + 1
                        if month == 13:
                            year, month = year + 1, 1
                        last = calendar.monthrange(year, month)[1]
                        if start.day > last:
                            end = start.replace(year=year, month=month, day=last)
                        else:
                            end = start.replace(year=year, month=month) - timedelta(days=1)
                    self.end_date = end.isoformat()
                except (OverflowError, ValueError):
                    pass

    def validate(self):
        errors = []
        if self.name == "":
            errors.append("Name is required.")
        if parse_amount(self.amount) is None:
            errors.append("Amount must be > 0 with at most 2 decimals.")
        if self.period_type not in PeriodType.ALL:
            errors.append("Invalid period type.")
        start, end = _budget_date(self.start_date), _budget_date(self.end_date)
        if start is None:
            errors.append("Start date is required.")
        if self.period_type == PeriodType.CUSTOM:
            if end is None:
                errors.append("End date is required for custom period.")
            elif start and end < start:
                errors.append("End date cannot be before start date.")
        elif self.period_type in (PeriodType.WEEKLY, PeriodType.MONTHLY) and start and not end:
            errors.append("Budget period exceeds the supported date range.")
        if type(self.threshold_percent) is not int or not (1 <= self.threshold_percent <= 100):
            errors.append("Threshold must be between 1 and 100.")
        return errors

    def overlaps(self, other):
        return (self.budget_id != other.budget_id and self.category_id == other.category_id
                and self.start_date <= other.end_date and other.start_date <= self.end_date)

    def matches(self, expense):
        cat_ok = (self.category_id is None or self.category_id == expense.category_id)
        return cat_ok and (self.start_date <= expense.date <= self.end_date)

    def is_open(self):
        return self.status != BudgetStatus.CLOSED

    def close(self):
        self.status = BudgetStatus.CLOSED

    def close_if_ended(self, today):
        if self.is_open() and self.end_date < today:
            self.close()

    def to_dict(self):
        return {"budget_id": self.budget_id, "user_id": self.user_id, "name": self.name,
                "amount": str(self.amount), "period_type": self.period_type,
                "start_date": self.start_date, "end_date": self.end_date,
                "category_id": self.category_id, "threshold_percent": self.threshold_percent,
                "status": self.status}

    @staticmethod
    def from_dict(d):
        b = Budget(d["budget_id"], d["user_id"], d["name"], Decimal(d["amount"]),
                   d["period_type"], d["start_date"], d["end_date"], d["category_id"],
                   d["threshold_percent"], d["status"])
        b.end_date = d["end_date"]
        return b


class Expense:
    def __init__(self, expense_id, user_id, amount, date, category_id, description=""):
        self.expense_id = expense_id
        self.user_id = user_id
        self.amount = amount
        self.date = date.strip()
        self.category_id = category_id
        self.description = description.strip()

    def validate(self, today):
        errors = []
        if self.amount is None:
            errors.append("Amount: enter a number > 0 with at most 2 decimals.")
        if not is_valid_date(self.date):
            errors.append("Date: required.")
        elif self.date > today:
            errors.append("Date: cannot be in the future.")
        if self.category_id is None:
            errors.append("Category: please choose a category.")
        if len(self.description) > 200:
            errors.append("Description: maximum 200 characters.")
        return errors

    def to_dict(self):
        return {"expense_id": self.expense_id, "user_id": self.user_id, "amount": str(self.amount),
                "date": self.date, "category_id": self.category_id, "description": self.description}

    @staticmethod
    def from_dict(d):
        return Expense(d["expense_id"], d["user_id"], Decimal(d["amount"]),
                       d["date"], d["category_id"], d["description"])


class BudgetCalculator:
    """Calculates spending numbers for a budget and decides which alerts to raise."""

    def total_expenses(self, budget, expenses):
        """Sum of all expenses that belong to this budget (same category + inside its dates)."""
        return sum((e.amount for e in expenses if budget.matches(e)), Decimal("0.00"))

    def remaining(self, budget, expenses):
        return budget.amount - self.total_expenses(budget, expenses)

    def exact_percent_used(self, budget, expenses):
        """Exact percentage (e.g. 79.5). Alerts use THIS value, never the rounded one."""
        return self.total_expenses(budget, expenses) * 100 / budget.amount

    def percent_used(self, budget, expenses):
        """Rounded percentage (79.5 -> 80). For display only."""
        return int(self.exact_percent_used(budget, expenses).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def evaluate_alerts(self, budget, expenses, now):
        """Return the NEW alerts for this budget and update its status.

        An alert is raised only when the status changes, so the same alert never repeats.
        """
        if not budget.is_open():
            return []

        spent = self.total_expenses(budget, expenses)
        reached_threshold = self.exact_percent_used(budget, expenses) >= budget.threshold_percent
        exceeded = spent > budget.amount
        old_status = budget.status
        time_text = now.strftime(DT_FMT)

        alerts = []
        if reached_threshold and old_status == BudgetStatus.NORMAL:
            alerts.append(ThresholdAlert(0, budget.user_id, time_text, budget.budget_id,
                                         budget.name, spent, budget.amount - spent,
                                         budget.threshold_percent))
        if exceeded and old_status != BudgetStatus.OVERSPENT:
            alerts.append(BudgetExceededAlert(0, budget.user_id, time_text, budget.budget_id,
                                              budget.name, spent - budget.amount))

        # Most serious state first.
        if exceeded:
            budget.status = BudgetStatus.OVERSPENT
        elif reached_threshold:
            budget.status = BudgetStatus.THRESHOLD_REACHED
        else:
            budget.status = BudgetStatus.NORMAL
        return alerts

# Category, Budget, Expense and BudgetCalculator (FR5, FR6 — Decimal arithmetic C4).

import calendar
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from models.notification import BudgetExceededAlert, ThresholdAlert
from models.user import DT_FMT, is_valid_date

DEFAULT_CATEGORIES = ["Food and Groceries", "Transport", "Rent and Utilities",
                      "Education", "Entertainment", "Health", "Shopping", "Other"]


def parse_amount(text):
    try:
        val = Decimal(str(text).strip())
        if val <= 0 or val != val.quantize(Decimal("0.01")):
            return None
        return val
    except InvalidOperation:
        return None


def parse_threshold(text):
    t = str(text).strip()
    if t == "":
        return 80
    return int(t) if t.isdigit() else None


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
        if is_valid_date(self.start_date):
            start = datetime.strptime(self.start_date, "%Y-%m-%d").date()
            if self.period_type == PeriodType.WEEKLY:
                self.end_date = (start + timedelta(days=6)).strftime("%Y-%m-%d")
            elif self.period_type == PeriodType.MONTHLY:
                days = calendar.monthrange(start.year, start.month)[1]
                self.end_date = (start + timedelta(days=days - 1)).strftime("%Y-%m-%d")

    def validate(self):
        errors = []
        if self.name == "":
            errors.append("Name is required.")
        if self.amount is None:
            errors.append("Amount must be > 0 with at most 2 decimals.")
        if self.period_type not in PeriodType.ALL:
            errors.append("Invalid period type.")
        if not is_valid_date(self.start_date):
            errors.append("Start date is required.")
        if self.period_type == PeriodType.CUSTOM:
            if not is_valid_date(self.end_date):
                errors.append("End date is required for custom period.")
            elif is_valid_date(self.start_date) and self.end_date < self.start_date:
                errors.append("End date cannot be before start date.")
        if self.threshold_percent is None or not (1 <= self.threshold_percent <= 100):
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
    def __init__(self):
        self.decimal_places = 2

    def total_expenses(self, budget, expenses):
        return sum((e.amount for e in expenses if budget.matches(e)), Decimal("0.00"))

    def remaining(self, budget, expenses):
        return budget.amount - self.total_expenses(budget, expenses)

    def exact_percent_used(self, budget, expenses):
        return self.total_expenses(budget, expenses) * 100 / budget.amount

    def percent_used(self, budget, expenses):
        return int(self.exact_percent_used(budget, expenses).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def evaluate_alerts(self, budget, expenses, now):
        if not budget.is_open():
            return []
        spent = self.total_expenses(budget, expenses)
        exact_pct = self.exact_percent_used(budget, expenses)
        old_status = budget.status
        now_text = now.strftime(DT_FMT)
        alerts = []

        hit_threshold = exact_pct >= budget.threshold_percent
        hit_exceeded = spent > budget.amount

        if hit_threshold and old_status == BudgetStatus.NORMAL:
            alerts.append(ThresholdAlert(0, budget.user_id, now_text, budget.budget_id,
                                         budget.name, spent, budget.amount - spent, budget.threshold_percent))
        if hit_exceeded and old_status != BudgetStatus.OVERSPENT:
            alerts.append(BudgetExceededAlert(0, budget.user_id, now_text, budget.budget_id,
                                              budget.name, spent - budget.amount))

        if hit_exceeded:
            budget.status = BudgetStatus.OVERSPENT
        elif hit_threshold:
            budget.status = BudgetStatus.THRESHOLD_REACHED
        else:
            budget.status = BudgetStatus.NORMAL
        return alerts

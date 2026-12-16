import calendar
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from models.notification import BudgetExceededAlert, ThresholdAlert
from models.user import TIME_FORMAT, is_valid_date

DEFAULT_CATEGORIES = [
    "Food and Groceries",
    "Transport",
    "Rent and Utilities",
    "Education",
    "Entertainment",
    "Health",
    "Shopping",
    "Other",
]


def is_plain_digits(text):
    if text == "":
        return False
    for ch in text:
        if ch not in "0123456789":
            return False
    return True


def parse_amount(text):
    value_text = str(text).strip()
    if "." in value_text:
        parts = value_text.split(".")
        if len(parts) != 2:
            return None
        if not is_plain_digits(parts[0]) or not is_plain_digits(parts[1]):
            return None
        if len(parts[1]) < 1 or len(parts[1]) > 2:
            return None
    else:
        if not is_plain_digits(value_text):
            return None

    try:
        amount = Decimal(value_text)
        if amount <= 0 or amount != amount.quantize(Decimal("0.01")):
            return None
        return amount
    except InvalidOperation:
        return None


def parse_threshold(text):
    value_text = str(text).strip()
    if value_text == "":
        return 80
    if not is_plain_digits(value_text) or len(value_text) > 3:
        return None
    number = int(value_text)
    if number < 1 or number > 100:
        return None
    return number


def read_date(text):
    try:
        date_val = datetime.strptime(text, "%Y-%m-%d").date()
        if date_val.isoformat() == text:
            return date_val
        return None
    except (TypeError, ValueError):
        return None


class PeriodType:
    WEEKLY = "Weekly"
    MONTHLY = "Monthly"
    CUSTOM = "Custom"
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
        for exp in expenses:
            if exp.category_id == self.category_id:
                return True
        return False

    def to_dict(self):
        return {
            "category_id": self.category_id,
            "user_id": self.user_id,
            "name": self.name,
            "is_default": self.is_default,
        }

    @staticmethod
    def from_dict(data):
        return Category(data["category_id"], data["user_id"], data["name"], data["is_default"])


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
        self.category_id = category_id
        self.threshold_percent = threshold_percent
        self.status = status

        start = read_date(self.start_date)
        if self.period_type == PeriodType.WEEKLY or self.period_type == PeriodType.MONTHLY:
            self.end_date = ""
            if start is not None:
                try:
                    if self.period_type == PeriodType.WEEKLY:
                        end = start + timedelta(days=6)
                    else:
                        year = start.year
                        month = start.month + 1
                        if month == 13:
                            year = year + 1
                            month = 1
                        last_day = calendar.monthrange(year, month)[1]
                        if start.day > last_day:
                            end = start.replace(year=year, month=month, day=last_day)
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

        start = read_date(self.start_date)
        end = read_date(self.end_date)
        if start is None:
            errors.append("Start date is required.")

        if self.period_type == PeriodType.CUSTOM:
            if end is None:
                errors.append("End date is required for custom period.")
            elif start is not None and end < start:
                errors.append("End date cannot be before start date.")
        elif self.period_type == PeriodType.WEEKLY or self.period_type == PeriodType.MONTHLY:
            if start is not None and end is None:
                errors.append("Budget period exceeds the supported date range.")

        if type(self.threshold_percent) is not int or self.threshold_percent < 1 or self.threshold_percent > 100:
            errors.append("Threshold must be between 1 and 100.")
        return errors

    def overlaps(self, other):
        if self.budget_id == other.budget_id:
            return False
        if self.category_id != other.category_id:
            return False
        if self.start_date <= other.end_date and other.start_date <= self.end_date:
            return True
        return False

    def matches(self, expense):
        if self.category_id is not None and self.category_id != expense.category_id:
            return False
        if self.start_date <= expense.date <= self.end_date:
            return True
        return False

    def is_open(self):
        return self.status != BudgetStatus.CLOSED

    def close(self):
        self.status = BudgetStatus.CLOSED

    def close_if_ended(self, today):
        if self.is_open() and self.end_date < today:
            self.close()

    def to_dict(self):
        return {
            "budget_id": self.budget_id,
            "user_id": self.user_id,
            "name": self.name,
            "amount": str(self.amount),
            "period_type": self.period_type,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "category_id": self.category_id,
            "threshold_percent": self.threshold_percent,
            "status": self.status,
        }

    @staticmethod
    def from_dict(data):
        budget = Budget(
            data["budget_id"],
            data["user_id"],
            data["name"],
            Decimal(data["amount"]),
            data["period_type"],
            data["start_date"],
            data["end_date"],
            data["category_id"],
            data["threshold_percent"],
            data["status"],
        )
        budget.end_date = data["end_date"]
        return budget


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
        return {
            "expense_id": self.expense_id,
            "user_id": self.user_id,
            "amount": str(self.amount),
            "date": self.date,
            "category_id": self.category_id,
            "description": self.description,
        }

    @staticmethod
    def from_dict(data):
        return Expense(
            data["expense_id"],
            data["user_id"],
            Decimal(data["amount"]),
            data["date"],
            data["category_id"],
            data["description"],
        )


class BudgetCalculator:
    def total_expenses(self, budget, expenses):
        total = Decimal("0.00")
        for exp in expenses:
            if budget.matches(exp):
                total = total + exp.amount
        return total

    def remaining(self, budget, expenses):
        return budget.amount - self.total_expenses(budget, expenses)

    def exact_percent_used(self, budget, expenses):
        return self.total_expenses(budget, expenses) * 100 / budget.amount

    def percent_used(self, budget, expenses):
        exact = self.exact_percent_used(budget, expenses)
        return int(exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def evaluate_alerts(self, budget, expenses, now):
        if not budget.is_open():
            return []

        spent = self.total_expenses(budget, expenses)
        over_threshold = self.exact_percent_used(budget, expenses) >= budget.threshold_percent
        over_limit = spent > budget.amount
        old_status = budget.status
        time_text = now.strftime(TIME_FORMAT)

        alerts = []
        if over_threshold and old_status == BudgetStatus.NORMAL:
            alerts.append(
                ThresholdAlert(
                    0,
                    budget.user_id,
                    time_text,
                    budget.budget_id,
                    budget.name,
                    spent,
                    budget.amount - spent,
                    budget.threshold_percent,
                )
            )
        if over_limit and old_status != BudgetStatus.OVERSPENT:
            alerts.append(
                BudgetExceededAlert(
                    0,
                    budget.user_id,
                    time_text,
                    budget.budget_id,
                    budget.name,
                    spent - budget.amount,
                )
            )

        if over_limit:
            budget.status = BudgetStatus.OVERSPENT
        elif over_threshold:
            budget.status = BudgetStatus.THRESHOLD_REACHED
        else:
            budget.status = BudgetStatus.NORMAL
        return alerts

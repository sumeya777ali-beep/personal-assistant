import calendar
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from models.notification import BudgetExceededAlert, ThresholdAlert
from models.user import TIME_FORMAT


def is_plain_digits(text):
    if text == "":
        return False
    for letter in text:
        if letter not in "0123456789":
            return False
    return True


def parse_amount(text):
    raw_text = str(text).strip()
    if "." in raw_text:
        pieces = raw_text.split(".")
        if len(pieces) != 2:
            return None
        if not is_plain_digits(pieces[0]) or not is_plain_digits(pieces[1]):
            return None
        if len(pieces[1]) < 1 or len(pieces[1]) > 2:
            return None
    else:
        if not is_plain_digits(raw_text):
            return None

    try:
        money_val = Decimal(raw_text)
        if money_val <= 0 or money_val != money_val.quantize(Decimal("0.01")):
            return None
        return money_val
    except InvalidOperation:
        return None


def parse_threshold(text):
    raw_text = str(text).strip()
    if raw_text == "":
        return 80
    if not is_plain_digits(raw_text) or len(raw_text) > 3:
        return None
    pct_val = int(raw_text)
    if pct_val < 1 or pct_val > 100:
        return None
    return pct_val


def read_date(text):
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
        if parsed.isoformat() == text:
            return parsed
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

        start_dt = read_date(self.start_date)
        if self.period_type in [PeriodType.WEEKLY, PeriodType.MONTHLY]:
            self.end_date = ""
            if start_dt is not None:
                try:
                    if self.period_type == PeriodType.WEEKLY:
                        end_dt = start_dt + timedelta(days=6)
                    else:
                        next_year = start_dt.year
                        next_month = start_dt.month + 1
                        if next_month == 13:
                            next_year += 1
                            next_month = 1
                        max_day = calendar.monthrange(next_year, next_month)[1]
                        if start_dt.day > max_day:
                            end_dt = start_dt.replace(year=next_year, month=next_month, day=max_day)
                        else:
                            end_dt = start_dt.replace(year=next_year, month=next_month) - timedelta(days=1)
                    self.end_date = end_dt.isoformat()
                except (OverflowError, ValueError):
                    pass

    def validate(self):
        msgs = []
        if self.name == "":
            msgs.append("Name is required.")
        if parse_amount(self.amount) is None:
            msgs.append("Amount must be > 0 with at most 2 decimals.")
        if self.period_type not in PeriodType.ALL:
            msgs.append("Invalid period type.")

        start_dt = read_date(self.start_date)
        end_dt = read_date(self.end_date)
        if start_dt is None:
            msgs.append("Start date is required.")

        if self.period_type == PeriodType.CUSTOM:
            if end_dt is None:
                msgs.append("End date is required for custom period.")
            elif start_dt is not None and end_dt < start_dt:
                msgs.append("End date cannot be before start date.")
        elif self.period_type in [PeriodType.WEEKLY, PeriodType.MONTHLY]:
            if start_dt is not None and end_dt is None:
                msgs.append("Budget period exceeds the supported date range.")

        if type(self.threshold_percent) is not int or self.threshold_percent < 1 or self.threshold_percent > 100:
            msgs.append("Threshold must be between 1 and 100.")
        return msgs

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
    def from_dict(record):
        obj = Budget(
            record["budget_id"],
            record["user_id"],
            record["name"],
            Decimal(record["amount"]),
            record["period_type"],
            record["start_date"],
            record["end_date"],
            record["category_id"],
            record["threshold_percent"],
            record["status"],
        )
        obj.end_date = record["end_date"]
        return obj


class BudgetCalculator:
    def total_expenses(self, budget, expenses):
        spent_sum = Decimal("0.00")
        for item in expenses:
            if budget.matches(item):
                spent_sum += item.amount
        return spent_sum

    def remaining(self, budget, expenses):
        return budget.amount - self.total_expenses(budget, expenses)

    def exact_percent_used(self, budget, expenses):
        return self.total_expenses(budget, expenses) * 100 / budget.amount

    def percent_used(self, budget, expenses):
        exact_val = self.exact_percent_used(budget, expenses)
        return int(exact_val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def evaluate_alerts(self, budget, expenses, now):
        if not budget.is_open():
            return []

        spent_val = self.total_expenses(budget, expenses)
        reached_threshold = self.exact_percent_used(budget, expenses) >= budget.threshold_percent
        exceeded_limit = spent_val > budget.amount
        prev_status = budget.status
        stamp = now.strftime(TIME_FORMAT)

        new_alerts = []
        if reached_threshold and prev_status == BudgetStatus.NORMAL:
            new_alerts.append(
                ThresholdAlert(
                    0,
                    budget.user_id,
                    stamp,
                    budget.budget_id,
                    budget.name,
                    spent_val,
                    budget.amount - spent_val,
                    budget.threshold_percent,
                )
            )
        if exceeded_limit and prev_status != BudgetStatus.OVERSPENT:
            new_alerts.append(
                BudgetExceededAlert(
                    0,
                    budget.user_id,
                    stamp,
                    budget.budget_id,
                    budget.name,
                    spent_val - budget.amount,
                )
            )

        if exceeded_limit:
            budget.status = BudgetStatus.OVERSPENT
        elif reached_threshold:
            budget.status = BudgetStatus.THRESHOLD_REACHED
        else:
            budget.status = BudgetStatus.NORMAL
        return new_alerts

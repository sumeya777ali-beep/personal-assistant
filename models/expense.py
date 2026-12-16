from decimal import Decimal

from models.user import is_valid_date


class Expense:
    def __init__(self, expense_id, user_id, amount, date, category_id, description=""):
        self.expense_id = expense_id
        self.user_id = user_id
        self.amount = amount
        self.date = date.strip()
        self.category_id = category_id
        self.description = description.strip()

    def validate(self, today):
        msgs = []
        if self.amount is None:
            msgs.append("Amount: enter a number > 0 with at most 2 decimals.")
        if not is_valid_date(self.date):
            msgs.append("Date: required.")
        elif self.date > today:
            msgs.append("Date: cannot be in the future.")
        if self.category_id is None:
            msgs.append("Category: please choose a category.")
        if len(self.description) > 200:
            msgs.append("Description: maximum 200 characters.")
        return msgs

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
    def from_dict(record):
        return Expense(
            record["expense_id"],
            record["user_id"],
            Decimal(record["amount"]),
            record["date"],
            record["category_id"],
            record["description"],
        )

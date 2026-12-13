# Abstract Notification + 3 subclasses (Abstraction, Inheritance, Polymorphism).

from abc import ABC, abstractmethod
from decimal import Decimal


def format_money(amount):
    if amount is None:
        return ""
    return "{:,.2f}".format(Decimal(amount))


class Notification(ABC):
    def __init__(self, notification_id, user_id, created_at, dismissed=False):
        self.notification_id = notification_id
        self.user_id = user_id
        self.created_at = created_at
        self.dismissed = dismissed
        self.message = ""

    def dismiss(self):
        self.dismissed = True

    @abstractmethod
    def build_message(self):
        pass

    @abstractmethod
    def get_kind(self):
        pass

    @abstractmethod
    def to_dict(self):
        pass


class EventReminderNotification(Notification):
    def __init__(self, notification_id, user_id, created_at, event_title, event_date_time, dismissed=False):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.event_title = event_title
        self.event_date_time = event_date_time

    def build_message(self):
        return f"Reminder: '{self.event_title}' on {self.event_date_time}"

    def get_kind(self):
        return "reminder"

    def to_dict(self):
        return {"kind": "reminder", "notification_id": self.notification_id, "user_id": self.user_id,
                "created_at": self.created_at, "dismissed": self.dismissed,
                "event_title": self.event_title, "event_date_time": self.event_date_time}


class ThresholdAlert(Notification):
    def __init__(self, notification_id, user_id, created_at, budget_id, budget_name,
                 amount_spent, amount_remaining, threshold_percent, dismissed=False):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.budget_id = budget_id
        self.budget_name = budget_name
        self.amount_spent = Decimal(amount_spent)
        self.amount_remaining = Decimal(amount_remaining)
        self.threshold_percent = threshold_percent

    def build_message(self):
        return (f"Budget '{self.budget_name}' reached {self.threshold_percent}% threshold: "
                f"spent {format_money(self.amount_spent)}, remaining {format_money(self.amount_remaining)}.")

    def get_kind(self):
        return "threshold"

    def to_dict(self):
        return {"kind": "threshold", "notification_id": self.notification_id, "user_id": self.user_id,
                "created_at": self.created_at, "dismissed": self.dismissed,
                "budget_id": self.budget_id, "budget_name": self.budget_name,
                "amount_spent": str(self.amount_spent), "amount_remaining": str(self.amount_remaining),
                "threshold_percent": self.threshold_percent}


class BudgetExceededAlert(Notification):
    def __init__(self, notification_id, user_id, created_at, budget_id, budget_name,
                 amount_exceeded, dismissed=False):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.budget_id = budget_id
        self.budget_name = budget_name
        self.amount_exceeded = Decimal(amount_exceeded)

    def build_message(self):
        return f"Budget '{self.budget_name}' exceeded by {format_money(self.amount_exceeded)}."

    def get_kind(self):
        return "exceeded"

    def to_dict(self):
        return {"kind": "exceeded", "notification_id": self.notification_id, "user_id": self.user_id,
                "created_at": self.created_at, "dismissed": self.dismissed,
                "budget_id": self.budget_id, "budget_name": self.budget_name,
                "amount_exceeded": str(self.amount_exceeded)}


def notification_from_dict(d):
    if d["kind"] == "reminder":
        return EventReminderNotification(d["notification_id"], d["user_id"], d["created_at"],
                                         d["event_title"], d["event_date_time"], d["dismissed"])
    if d["kind"] == "threshold":
        return ThresholdAlert(d["notification_id"], d["user_id"], d["created_at"], d["budget_id"],
                              d["budget_name"], d["amount_spent"], d["amount_remaining"],
                              d["threshold_percent"], d["dismissed"])
    return BudgetExceededAlert(d["notification_id"], d["user_id"], d["created_at"], d["budget_id"],
                               d["budget_name"], d["amount_exceeded"], d["dismissed"])

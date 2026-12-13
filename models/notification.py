from abc import ABC, abstractmethod
from decimal import Decimal


def format_money(amount):
    if amount is None:
        return ""
    return "{:.2f}".format(Decimal(amount))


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
    def __init__(self, notification_id, user_id, created_at, event_title, event_date_time,
                 dismissed=False, reminder_id=0):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.event_title = event_title
        self.event_date_time = event_date_time
        self.reminder_id = reminder_id
        self.message = self.build_message()

    def build_message(self):
        self.message = "Reminder: '" + self.event_title + "' on " + self.event_date_time
        return self.message

    def get_kind(self):
        return "reminder"

    def to_dict(self):
        return {
            "kind": "reminder",
            "notification_id": self.notification_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "dismissed": self.dismissed,
            "event_title": self.event_title,
            "event_date_time": self.event_date_time,
            "reminder_id": self.reminder_id,
        }


class ThresholdAlert(Notification):
    def __init__(self, notification_id, user_id, created_at, budget_id, budget_name,
                 amount_spent, amount_remaining, threshold_percent, dismissed=False):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.budget_id = budget_id
        self.budget_name = budget_name
        self.amount_spent = Decimal(amount_spent)
        self.amount_remaining = Decimal(amount_remaining)
        self.threshold_percent = threshold_percent
        self.message = self.build_message()

    def build_message(self):
        self.message = (
            "Budget '" + self.budget_name + "' reached "
            + str(self.threshold_percent) + "% threshold: spent "
            + format_money(self.amount_spent) + ", remaining "
            + format_money(self.amount_remaining) + "."
        )
        return self.message

    def get_kind(self):
        return "threshold"

    def to_dict(self):
        return {
            "kind": "threshold",
            "notification_id": self.notification_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "dismissed": self.dismissed,
            "budget_id": self.budget_id,
            "budget_name": self.budget_name,
            "amount_spent": str(self.amount_spent),
            "amount_remaining": str(self.amount_remaining),
            "threshold_percent": self.threshold_percent,
        }


class BudgetExceededAlert(Notification):
    def __init__(self, notification_id, user_id, created_at, budget_id, budget_name,
                 amount_exceeded, dismissed=False):
        super().__init__(notification_id, user_id, created_at, dismissed)
        self.budget_id = budget_id
        self.budget_name = budget_name
        self.amount_exceeded = Decimal(amount_exceeded)
        self.message = self.build_message()

    def build_message(self):
        self.message = "Budget '" + self.budget_name + "' exceeded by " + format_money(self.amount_exceeded) + "."
        return self.message

    def get_kind(self):
        return "exceeded"

    def to_dict(self):
        return {
            "kind": "exceeded",
            "notification_id": self.notification_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "dismissed": self.dismissed,
            "budget_id": self.budget_id,
            "budget_name": self.budget_name,
            "amount_exceeded": str(self.amount_exceeded),
        }


def notification_from_dict(data):
    if data["kind"] == "reminder":
        rid = 0
        if "reminder_id" in data:
            rid = data["reminder_id"]
        return EventReminderNotification(
            data["notification_id"],
            data["user_id"],
            data["created_at"],
            data["event_title"],
            data["event_date_time"],
            data["dismissed"],
            rid,
        )
    if data["kind"] == "threshold":
        return ThresholdAlert(
            data["notification_id"],
            data["user_id"],
            data["created_at"],
            data["budget_id"],
            data["budget_name"],
            data["amount_spent"],
            data["amount_remaining"],
            data["threshold_percent"],
            data["dismissed"],
        )
    return BudgetExceededAlert(
        data["notification_id"],
        data["user_id"],
        data["created_at"],
        data["budget_id"],
        data["budget_name"],
        data["amount_exceeded"],
        data["dismissed"],
    )

from datetime import datetime, timedelta

from models.notification import EventReminderNotification
from models.planner_base import EventType, PlannerItem, ReminderOffset
from models.user import TIME_FORMAT, is_valid_date, is_valid_time


class Reminder:
    def __init__(self, reminder_id, offset, fire_at="", sent=False):
        self.reminder_id = reminder_id
        self.offset = offset
        self.fire_at = fire_at
        self.sent = sent

    def compute_fire_at(self, event_time):
        if self.offset == ReminderOffset.ONE_HOUR_BEFORE:
            when = event_time - timedelta(hours=1)
        elif self.offset == ReminderOffset.ONE_DAY_BEFORE:
            when = event_time - timedelta(days=1)
        else:
            when = event_time
        self.fire_at = when.strftime(TIME_FORMAT)
        return when

    def is_due(self, now):
        if self.sent:
            return False
        target_dt = datetime.strptime(self.fire_at, TIME_FORMAT)
        return now >= target_dt

    def mark_sent(self):
        self.sent = True

    def to_dict(self):
        return {
            "reminder_id": self.reminder_id,
            "offset": self.offset,
            "fire_at": self.fire_at,
            "sent": self.sent,
        }

    @staticmethod
    def from_dict(info):
        rid = 0
        if "reminder_id" in info:
            rid = info["reminder_id"]
        return Reminder(rid, info["offset"], info["fire_at"], info["sent"])


class Event(PlannerItem):
    def __init__(self, item_id, user_id, title, event_date, event_time,
                 event_type=EventType.PERSONAL, description=""):
        super().__init__(item_id, user_id, title, description)
        self.event_date = event_date.strip()
        self.event_time = event_time.strip()
        if event_type in EventType.ALL:
            self.event_type = event_type
        else:
            self.event_type = EventType.PERSONAL
        self.reminders = []

    def get_datetime(self):
        return datetime.strptime(self.event_date + " " + self.event_time, "%Y-%m-%d %H:%M")

    def is_past(self, now):
        return self.get_datetime() < now

    def validate(self, now):
        issues = []
        if self.title == "":
            issues.append("Title is required.")
        if not is_valid_date(self.event_date):
            issues.append("Date is required.")
        if not is_valid_time(self.event_time):
            issues.append("Time is required.")
        if len(issues) == 0 and self.is_past(now):
            issues.append("Event date and time cannot be in the past.")
        return issues

    def add_reminder(self, offset, now, reminder_id=0):
        if offset not in ReminderOffset.ALL:
            return False
        for old in self.reminders:
            if old.offset == offset:
                return False
        rem = Reminder(reminder_id, offset)
        if rem.compute_fire_at(self.get_datetime()) < now:
            return False
        self.reminders.append(rem)
        return True

    def recalculate_reminders(self, offsets, now):
        self.reminders = []
        skipped_offsets = []
        used_offsets = []
        counter = 1
        for off in offsets:
            if off in used_offsets:
                continue
            used_offsets.append(off)
            if not self.add_reminder(off, now, counter):
                skipped_offsets.append(off)
            counter = counter + 1
        return skipped_offsets

    def describe(self):
        return "Event '" + self.title + "' on " + self.event_date + " at " + self.event_time

    def to_dict(self):
        saved_reminders = []
        for rem in self.reminders:
            saved_reminders.append(rem.to_dict())
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "title": self.title,
            "event_date": self.event_date,
            "event_time": self.event_time,
            "event_type": self.event_type,
            "description": self.description,
            "reminders": saved_reminders,
        }

    @staticmethod
    def from_dict(info):
        ev = Event(
            info["item_id"],
            info["user_id"],
            info["title"],
            info["event_date"],
            info["event_time"],
            info["event_type"],
            info["description"],
        )
        for rem_info in info["reminders"]:
            ev.reminders.append(Reminder.from_dict(rem_info))
        return ev


class ReminderScheduler:
    def __init__(self):
        self.check_interval_minutes = 1

    def check_due_reminders(self, events, now):
        ready_notifications = []
        for ev in events:
            for rem in ev.reminders:
                if rem.is_due(now):
                    rem.mark_sent()
                    item = EventReminderNotification(
                        0,
                        ev.user_id,
                        now.strftime(TIME_FORMAT),
                        ev.title,
                        ev.event_date + " " + ev.event_time,
                        False,
                        rem.reminder_id,
                    )
                    ready_notifications.append(item)
        return ready_notifications

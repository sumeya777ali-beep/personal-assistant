# PlannerItem abstract class + Appointment, Task, Goal, Event, Reminder,
# ConflictChecker, ReminderScheduler (FR3, FR4, FR7, FR8 — Class Diagram Section 11).

from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from models.notification import EventReminderNotification
from models.user import DT_FMT, is_valid_date, is_valid_time


class Priority:
    HIGH, MEDIUM, LOW = "High", "Medium", "Low"
    ALL = [HIGH, MEDIUM, LOW]


class TaskStatus:
    TO_DO, IN_PROGRESS, COMPLETED, OVERDUE = "To Do", "In Progress", "Completed", "Overdue"
    ALL = [TO_DO, IN_PROGRESS, COMPLETED, OVERDUE]
    USER_CAN_CHOOSE = [TO_DO, IN_PROGRESS, COMPLETED]


class GoalStatus:
    ACTIVE, COMPLETED = "Active", "Completed"


class EventType:
    PERSONAL, SOCIAL = "Personal", "Social"
    ALL = [PERSONAL, SOCIAL]


class ReminderOffset:
    AT_EVENT_TIME = "At event time"
    ONE_HOUR_BEFORE = "1 hour before"
    ONE_DAY_BEFORE = "1 day before"
    ALL = [AT_EVENT_TIME, ONE_HOUR_BEFORE, ONE_DAY_BEFORE]


class PlannerItem(ABC):
    def __init__(self, item_id, user_id, title, description=""):
        self.item_id = item_id
        self.user_id = user_id
        self.title = title.strip()
        self.description = description.strip()

    def belongs_to(self, user):
        return self.user_id == user.user_id

    @abstractmethod
    def validate(self, now):
        pass

    @abstractmethod
    def describe(self):
        pass

    @abstractmethod
    def to_dict(self):
        pass


class Appointment(PlannerItem):
    def __init__(self, item_id, user_id, title, date, start_time, end_time, location="", notes=""):
        super().__init__(item_id, user_id, title, "")
        self.date = date.strip()
        self.start_time = start_time.strip()
        self.end_time = end_time.strip()
        self.location = location.strip()
        self.notes = notes.strip()

    def validate(self, now=None):
        errors = []
        if self.title == "":
            errors.append("Title is required.")
        if not is_valid_date(self.date):
            errors.append("Date is required.")
        if not is_valid_time(self.start_time) or not is_valid_time(self.end_time):
            errors.append("Start time and end time are required.")
        elif self.end_time <= self.start_time:
            errors.append("End time must be after start time.")
        return errors

    def overlaps_with(self, other):
        return self.date == other.date and self.start_time < other.end_time and other.start_time < self.end_time

    def start_datetime(self):
        return datetime.strptime(f"{self.date} {self.start_time}", "%Y-%m-%d %H:%M")

    def describe(self):
        return f"Appointment '{self.title}' ({self.date} {self.start_time}-{self.end_time})"

    def to_dict(self):
        return {"item_id": self.item_id, "user_id": self.user_id, "title": self.title,
                "date": self.date, "start_time": self.start_time, "end_time": self.end_time,
                "location": self.location, "notes": self.notes}

    @staticmethod
    def from_dict(d):
        return Appointment(d["item_id"], d["user_id"], d["title"], d["date"],
                           d["start_time"], d["end_time"], d["location"], d["notes"])


class Task(PlannerItem):
    def __init__(self, item_id, user_id, title, due_date, due_time="",
                 priority=Priority.MEDIUM, description="", status=TaskStatus.TO_DO):
        super().__init__(item_id, user_id, title, description)
        self.due_date = due_date.strip()
        self.due_time = due_time.strip()
        self.priority = priority
        self.__status = status

    def get_status(self):
        return self.__status

    def has_due_time(self):
        return self.due_time != ""

    def validate(self, now=None):
        errors = []
        if self.title == "":
            errors.append("Title is required.")
        if not is_valid_date(self.due_date):
            errors.append("Due date is required.")
        if self.due_time != "" and not is_valid_time(self.due_time):
            errors.append("Invalid due time.")
        if self.priority not in Priority.ALL:
            errors.append("Invalid priority.")
        return errors

    def is_past_due(self, now):
        end = f"{self.due_date} {self.due_time}:00" if self.has_due_time() else f"{self.due_date} 23:59:59"
        return now > datetime.strptime(end, DT_FMT)

    def change_status(self, new_status, now):
        if new_status not in TaskStatus.USER_CAN_CHOOSE:
            return False
        if self.__status == TaskStatus.OVERDUE and new_status != TaskStatus.COMPLETED and self.is_past_due(now):
            return False
        self.__status = new_status
        return True

    def mark_overdue_if_past(self, now):
        if self.__status in [TaskStatus.TO_DO, TaskStatus.IN_PROGRESS] and self.is_past_due(now):
            self.__status = TaskStatus.OVERDUE

    def describe(self):
        return f"Task '{self.title}' due {self.due_date} {self.due_time}".strip()

    def to_dict(self):
        return {"item_id": self.item_id, "user_id": self.user_id, "title": self.title,
                "due_date": self.due_date, "due_time": self.due_time, "priority": self.priority,
                "description": self.description, "status": self.__status}

    @staticmethod
    def from_dict(d):
        return Task(d["item_id"], d["user_id"], d["title"], d["due_date"], d["due_time"],
                    d["priority"], d["description"], d["status"])


class Goal(PlannerItem):
    def __init__(self, item_id, user_id, title, description="", target_date="", progress=0):
        super().__init__(item_id, user_id, title, description)
        self.target_date = target_date.strip()
        self.__progress = 0
        self.__status = GoalStatus.ACTIVE
        self.update_progress(progress)

    def get_progress(self):
        return self.__progress

    def get_status(self):
        return self.__status

    def validate(self, now=None):
        errors = []
        if self.title == "":
            errors.append("Title is required.")
        if self.target_date != "" and not is_valid_date(self.target_date):
            errors.append("Invalid target date.")
        return errors

    def update_progress(self, value):
        text = str(value).strip()
        if not text.isdigit() or int(text) > 100:
            return False
        self.__progress = int(text)
        self.__status = GoalStatus.COMPLETED if self.__progress == 100 else GoalStatus.ACTIVE
        return True

    def describe(self):
        return f"Goal '{self.title}' ({self.__progress}%)"

    def to_dict(self):
        return {"item_id": self.item_id, "user_id": self.user_id, "title": self.title,
                "description": self.description, "target_date": self.target_date,
                "progress": self.__progress}

    @staticmethod
    def from_dict(d):
        return Goal(d["item_id"], d["user_id"], d["title"], d["description"], d["target_date"], d["progress"])


class Reminder:
    def __init__(self, reminder_id, offset, fire_at="", sent=False):
        self.reminder_id = reminder_id
        self.offset = offset
        self.fire_at = fire_at
        self.sent = sent

    def compute_fire_at(self, event_time):
        if self.offset == ReminderOffset.ONE_HOUR_BEFORE:
            dt = event_time - timedelta(hours=1)
        elif self.offset == ReminderOffset.ONE_DAY_BEFORE:
            dt = event_time - timedelta(days=1)
        else:
            dt = event_time
        self.fire_at = dt.strftime(DT_FMT)
        return dt

    def is_due(self, now):
        return not self.sent and now >= datetime.strptime(self.fire_at, DT_FMT)

    def mark_sent(self):
        self.sent = True

    def to_dict(self):
        return {"reminder_id": self.reminder_id, "offset": self.offset,
                "fire_at": self.fire_at, "sent": self.sent}

    @staticmethod
    def from_dict(d):
        return Reminder(d.get("reminder_id", 0), d["offset"], d["fire_at"], d["sent"])


class Event(PlannerItem):
    def __init__(self, item_id, user_id, title, event_date, event_time,
                 event_type=EventType.PERSONAL, description=""):
        super().__init__(item_id, user_id, title, description)
        self.event_date = event_date.strip()
        self.event_time = event_time.strip()
        self.event_type = event_type if event_type in EventType.ALL else EventType.PERSONAL
        self.reminders = []

    def get_datetime(self):
        return datetime.strptime(f"{self.event_date} {self.event_time}", "%Y-%m-%d %H:%M")

    def is_past(self, now):
        return self.get_datetime() < now

    def validate(self, now):
        errors = []
        if self.title == "":
            errors.append("Title is required.")
        if not is_valid_date(self.event_date):
            errors.append("Date is required.")
        if not is_valid_time(self.event_time):
            errors.append("Time is required.")
        if not errors and self.is_past(now):
            errors.append("Event date and time cannot be in the past.")
        return errors

    def add_reminder(self, offset, now, reminder_id=0):
        if offset not in ReminderOffset.ALL:
            return False
        rem = Reminder(reminder_id, offset)
        if rem.compute_fire_at(self.get_datetime()) < now:
            return False
        self.reminders.append(rem)
        return True

    def recalculate_reminders(self, offsets, now):
        self.reminders = []
        skipped = []
        for idx, offset in enumerate(offsets, start=1):
            if not self.add_reminder(offset, now, idx):
                skipped.append(offset)
        return skipped

    def describe(self):
        return f"Event '{self.title}' on {self.event_date} at {self.event_time}"

    def to_dict(self):
        return {"item_id": self.item_id, "user_id": self.user_id, "title": self.title,
                "event_date": self.event_date, "event_time": self.event_time,
                "event_type": self.event_type, "description": self.description,
                "reminders": [r.to_dict() for r in self.reminders]}

    @staticmethod
    def from_dict(d):
        ev = Event(d["item_id"], d["user_id"], d["title"], d["event_date"],
                   d["event_time"], d["event_type"], d["description"])
        ev.reminders = [Reminder.from_dict(r) for r in d["reminders"]]
        return ev


class ConflictChecker:
    def __init__(self):
        self.back_to_back_is_conflict = False

    def find_appointment_conflicts(self, candidate, existing):
        return [a for a in existing if a.item_id != candidate.item_id and candidate.overlaps_with(a)]

    def find_task_conflicts(self, task, appointments, tasks):
        if not task.has_due_time():
            return []
        conflicts = [a for a in appointments
                     if a.date == task.due_date and a.start_time <= task.due_time < a.end_time]
        if task.priority == Priority.HIGH:
            for t in tasks:
                if (t.item_id != task.item_id and t.priority == Priority.HIGH
                        and t.due_date == task.due_date and t.due_time == task.due_time):
                    conflicts.append(t)
        return conflicts


class ReminderScheduler:
    def __init__(self):
        self.check_interval_minutes = 1

    def check_due_reminders(self, events, now):
        due = []
        for ev in events:
            for rem in ev.reminders:
                if rem.is_due(now):
                    rem.mark_sent()
                    due.append(EventReminderNotification(
                        0, ev.user_id, now.strftime(DT_FMT), ev.title, f"{ev.event_date} {ev.event_time}"))
        return due

from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from models.notification import EventReminderNotification
from models.user import TIME_FORMAT, is_valid_date, is_valid_time


class Priority:
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    ALL = [HIGH, MEDIUM, LOW]


class TaskStatus:
    TO_DO = "To Do"
    IN_PROGRESS = "In Progress"
    COMPLETED = "Completed"
    OVERDUE = "Overdue"
    ALL = [TO_DO, IN_PROGRESS, COMPLETED, OVERDUE]
    USER_CAN_CHOOSE = [TO_DO, IN_PROGRESS, COMPLETED]


class GoalStatus:
    ACTIVE = "Active"
    COMPLETED = "Completed"


class EventType:
    PERSONAL = "Personal"
    SOCIAL = "Social"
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
        if self.date != other.date:
            return False
        if self.start_time < other.end_time and other.start_time < self.end_time:
            return True
        return False

    def start_datetime(self):
        return datetime.strptime(self.date + " " + self.start_time, "%Y-%m-%d %H:%M")

    def describe(self):
        return "Appointment '" + self.title + "' (" + self.date + " " + self.start_time + "-" + self.end_time + ")"

    def to_dict(self):
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "title": self.title,
            "date": self.date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "location": self.location,
            "notes": self.notes,
        }

    @staticmethod
    def from_dict(data):
        return Appointment(
            data["item_id"],
            data["user_id"],
            data["title"],
            data["date"],
            data["start_time"],
            data["end_time"],
            data["location"],
            data["notes"],
        )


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
        if self.has_due_time():
            end_text = self.due_date + " " + self.due_time + ":00"
        else:
            end_text = self.due_date + " 23:59:59"
        return now > datetime.strptime(end_text, TIME_FORMAT)

    def change_status(self, new_status, now):
        if new_status not in TaskStatus.USER_CAN_CHOOSE:
            return False
        if self.__status == TaskStatus.OVERDUE and new_status != TaskStatus.COMPLETED:
            if self.is_past_due(now):
                return False
        self.__status = new_status
        return True

    def mark_overdue_if_past(self, now):
        if self.__status == TaskStatus.TO_DO or self.__status == TaskStatus.IN_PROGRESS:
            if self.is_past_due(now):
                self.__status = TaskStatus.OVERDUE

    def describe(self):
        text = "Task '" + self.title + "' due " + self.due_date
        if self.due_time != "":
            text = text + " " + self.due_time
        return text

    def to_dict(self):
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "title": self.title,
            "due_date": self.due_date,
            "due_time": self.due_time,
            "priority": self.priority,
            "description": self.description,
            "status": self.__status,
        }

    @staticmethod
    def from_dict(data):
        return Task(
            data["item_id"],
            data["user_id"],
            data["title"],
            data["due_date"],
            data["due_time"],
            data["priority"],
            data["description"],
            data["status"],
        )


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
        if not text.isdigit():
            return False
        number = int(text)
        if number > 100:
            return False
        self.__progress = number
        if self.__progress == 100:
            self.__status = GoalStatus.COMPLETED
        else:
            self.__status = GoalStatus.ACTIVE
        return True

    def describe(self):
        return "Goal '" + self.title + "' (" + str(self.__progress) + "%)"

    def to_dict(self):
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "title": self.title,
            "description": self.description,
            "target_date": self.target_date,
            "progress": self.__progress,
        }

    @staticmethod
    def from_dict(data):
        return Goal(
            data["item_id"],
            data["user_id"],
            data["title"],
            data["description"],
            data["target_date"],
            data["progress"],
        )


class Reminder:
    def __init__(self, reminder_id, offset, fire_at="", sent=False):
        self.reminder_id = reminder_id
        self.offset = offset
        self.fire_at = fire_at
        self.sent = sent

    def compute_fire_at(self, event_time):
        if self.offset == ReminderOffset.ONE_HOUR_BEFORE:
            fire_time = event_time - timedelta(hours=1)
        elif self.offset == ReminderOffset.ONE_DAY_BEFORE:
            fire_time = event_time - timedelta(days=1)
        else:
            fire_time = event_time
        self.fire_at = fire_time.strftime(TIME_FORMAT)
        return fire_time

    def is_due(self, now):
        if self.sent:
            return False
        return now >= datetime.strptime(self.fire_at, TIME_FORMAT)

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
    def from_dict(data):
        rem_id = 0
        if "reminder_id" in data:
            rem_id = data["reminder_id"]
        return Reminder(rem_id, data["offset"], data["fire_at"], data["sent"])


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
        errors = []
        if self.title == "":
            errors.append("Title is required.")
        if not is_valid_date(self.event_date):
            errors.append("Date is required.")
        if not is_valid_time(self.event_time):
            errors.append("Time is required.")
        if len(errors) == 0 and self.is_past(now):
            errors.append("Event date and time cannot be in the past.")
        return errors

    def add_reminder(self, offset, now, reminder_id=0):
        if offset not in ReminderOffset.ALL:
            return False
        reminder = Reminder(reminder_id, offset)
        if reminder.compute_fire_at(self.get_datetime()) < now:
            return False
        self.reminders.append(reminder)
        return True

    def recalculate_reminders(self, offsets, now):
        self.reminders = []
        skipped = []
        number = 1
        for offset in offsets:
            if not self.add_reminder(offset, now, number):
                skipped.append(offset)
            number = number + 1
        return skipped

    def describe(self):
        return "Event '" + self.title + "' on " + self.event_date + " at " + self.event_time

    def to_dict(self):
        reminder_list = []
        for rem in self.reminders:
            reminder_list.append(rem.to_dict())
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "title": self.title,
            "event_date": self.event_date,
            "event_time": self.event_time,
            "event_type": self.event_type,
            "description": self.description,
            "reminders": reminder_list,
        }

    @staticmethod
    def from_dict(data):
        event = Event(
            data["item_id"],
            data["user_id"],
            data["title"],
            data["event_date"],
            data["event_time"],
            data["event_type"],
            data["description"],
        )
        for rem_data in data["reminders"]:
            event.reminders.append(Reminder.from_dict(rem_data))
        return event


class ConflictChecker:
    def __init__(self):
        self.back_to_back_is_conflict = False

    def find_appointment_conflicts(self, new_appt, existing):
        conflicts = []
        for appt in existing:
            if appt.item_id != new_appt.item_id and new_appt.overlaps_with(appt):
                conflicts.append(appt)
        return conflicts

    def find_task_conflicts(self, task, appointments, tasks):
        if not task.has_due_time():
            return []
        conflicts = []
        for appt in appointments:
            if appt.date == task.due_date and appt.start_time <= task.due_time < appt.end_time:
                conflicts.append(appt)
        if task.priority == Priority.HIGH:
            for other in tasks:
                if (other.item_id != task.item_id and other.priority == Priority.HIGH
                        and other.due_date == task.due_date and other.due_time == task.due_time):
                    conflicts.append(other)
        return conflicts


class ReminderScheduler:
    def __init__(self):
        self.check_interval_minutes = 1

    def check_due_reminders(self, events, now):
        due_list = []
        for event in events:
            for rem in event.reminders:
                if rem.is_due(now):
                    rem.mark_sent()
                    note = EventReminderNotification(
                        0,
                        event.user_id,
                        now.strftime(TIME_FORMAT),
                        event.title,
                        event.event_date + " " + event.event_time,
                    )
                    due_list.append(note)
        return due_list

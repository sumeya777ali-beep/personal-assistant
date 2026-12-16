from datetime import datetime

from models.planner_base import PlannerItem, Priority
from models.user import is_valid_date, is_valid_time


class Appointment(PlannerItem):
    def __init__(self, item_id, user_id, title, date, start_time, end_time, location="", notes=""):
        super().__init__(item_id, user_id, title, "")
        self.date = date.strip()
        self.start_time = start_time.strip()
        self.end_time = end_time.strip()
        self.location = location.strip()
        self.notes = notes.strip()

    def validate(self, now=None):
        err_list = []
        if not self.title:
            err_list.append("Title is required.")
        if not is_valid_date(self.date):
            err_list.append("Date is required.")
        if not is_valid_time(self.start_time) or not is_valid_time(self.end_time):
            err_list.append("Start time and end time are required.")
        elif self.end_time <= self.start_time:
            err_list.append("End time must be after start time.")
        return err_list

    def overlaps_with(self, other):
        if self.date != other.date:
            return False
        if self.start_time < other.end_time and other.start_time < self.end_time:
            return True
        return False

    def start_datetime(self):
        full_text = f"{self.date} {self.start_time}"
        return datetime.strptime(full_text, "%Y-%m-%d %H:%M")

    def describe(self):
        return f"Appointment '{self.title}' ({self.date} {self.start_time}-{self.end_time})"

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
    def from_dict(row):
        return Appointment(
            row["item_id"],
            row["user_id"],
            row["title"],
            row["date"],
            row["start_time"],
            row["end_time"],
            row["location"],
            row["notes"],
        )


class ConflictChecker:
    def __init__(self):
        self.back_to_back_is_conflict = False

    def find_appointment_conflicts(self, candidate, existing):
        found_conflicts = []
        for item in existing:
            if item.item_id == candidate.item_id:
                continue
            same_day = candidate.date == item.date
            back_to_back = same_day and (candidate.end_time == item.start_time or item.end_time == candidate.start_time)
            if candidate.overlaps_with(item):
                found_conflicts.append(item)
            elif back_to_back and self.back_to_back_is_conflict:
                found_conflicts.append(item)
        return found_conflicts

    def find_task_conflicts(self, task, appointments, tasks):
        if not task.has_due_time():
            return []
        found_conflicts = []
        for appt in appointments:
            if appt.date == task.due_date and appt.start_time <= task.due_time < appt.end_time:
                found_conflicts.append(appt)
        if task.priority == Priority.HIGH:
            for other_task in tasks:
                same_slot = other_task.due_date == task.due_date and other_task.due_time == task.due_time
                if other_task.item_id != task.item_id and other_task.priority == Priority.HIGH and same_slot:
                    found_conflicts.append(other_task)
        return found_conflicts

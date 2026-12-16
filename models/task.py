from datetime import datetime

from models.planner_base import PlannerItem, Priority, TaskStatus
from models.user import TIME_FORMAT, is_valid_date, is_valid_time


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
        err_list = []
        if not self.title:
            err_list.append("Title is required.")
        if not is_valid_date(self.due_date):
            err_list.append("Due date is required.")
        if self.due_time != "" and not is_valid_time(self.due_time):
            err_list.append("Invalid due time.")
        if self.priority not in Priority.ALL:
            err_list.append("Invalid priority.")
        return err_list

    def is_past_due(self, now):
        if self.has_due_time():
            deadline_text = f"{self.due_date} {self.due_time}:00"
        else:
            deadline_text = f"{self.due_date} 23:59:59"
        return now > datetime.strptime(deadline_text, TIME_FORMAT)

    def change_status(self, new_status, now):
        if new_status not in TaskStatus.USER_CAN_CHOOSE:
            return False
        if self.__status == TaskStatus.OVERDUE and new_status != TaskStatus.COMPLETED:
            if self.is_past_due(now):
                return False
        self.__status = new_status
        return True

    def mark_overdue_if_past(self, now):
        if self.__status in [TaskStatus.TO_DO, TaskStatus.IN_PROGRESS]:
            if self.is_past_due(now):
                self.__status = TaskStatus.OVERDUE

    def describe(self):
        if self.due_time:
            return f"Task '{self.title}' due {self.due_date} {self.due_time}"
        return f"Task '{self.title}' due {self.due_date}"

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
    def from_dict(row):
        return Task(
            row["item_id"],
            row["user_id"],
            row["title"],
            row["due_date"],
            row["due_time"],
            row["priority"],
            row["description"],
            row["status"],
        )

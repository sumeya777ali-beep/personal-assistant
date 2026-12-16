from abc import ABC, abstractmethod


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

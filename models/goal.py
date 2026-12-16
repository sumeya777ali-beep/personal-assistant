from models.planner_base import GoalStatus, PlannerItem
from models.user import is_valid_date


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
        issues = []
        if self.title == "":
            issues.append("Title is required.")
        if self.target_date != "" and not is_valid_date(self.target_date):
            issues.append("Invalid target date.")
        return issues

    def update_progress(self, value):
        raw = str(value).strip()
        if not raw.isdigit():
            return False
        pct = int(raw)
        if pct > 100:
            return False
        self.__progress = pct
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
    def from_dict(info):
        return Goal(
            info["item_id"],
            info["user_id"],
            info["title"],
            info["description"],
            info["target_date"],
            info["progress"],
        )

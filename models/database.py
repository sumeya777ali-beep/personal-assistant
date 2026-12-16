import json
import os
from abc import ABC, abstractmethod

from models.finance import DEFAULT_CATEGORIES, Budget, Category, Expense
from models.notification import notification_from_dict
from models.planner import Appointment, Event, Goal, Task
from models.user import Session, User


class StorageInterface(ABC):
    @abstractmethod
    def load(self):
        pass

    @abstractmethod
    def save(self):
        pass


class Database(StorageInterface):
    def __init__(self, file_path):
        self.file_path = file_path
        self.last_id = 0
        self.users = []
        self.sessions = []
        self.appointments = []
        self.tasks = []
        self.goals = []
        self.events = []
        self.categories = []
        self.budgets = []
        self.expenses = []
        self.notifications = []
        self.load()
        if len(self.categories) == 0:
            for name in DEFAULT_CATEGORIES:
                self.categories.append(Category(self.next_id(), None, name, True))
            self.save()

    def next_id(self):
        self.last_id = self.last_id + 1
        return self.last_id

    def load(self):
        if not os.path.exists(self.file_path):
            return
        with open(self.file_path, "r", encoding="utf-8") as file:
            data = json.load(file)

        self.last_id = data["last_id"]
        self.users = []
        for row in data["users"]:
            self.users.append(User.from_dict(row))

        self.sessions = []
        for row in data["sessions"]:
            self.sessions.append(Session.from_dict(row))

        self.appointments = []
        for row in data["appointments"]:
            self.appointments.append(Appointment.from_dict(row))

        self.tasks = []
        for row in data["tasks"]:
            self.tasks.append(Task.from_dict(row))

        self.goals = []
        for row in data["goals"]:
            self.goals.append(Goal.from_dict(row))

        self.events = []
        for row in data["events"]:
            self.events.append(Event.from_dict(row))

        self.categories = []
        for row in data["categories"]:
            self.categories.append(Category.from_dict(row))

        self.budgets = []
        for row in data["budgets"]:
            self.budgets.append(Budget.from_dict(row))

        self.expenses = []
        for row in data["expenses"]:
            self.expenses.append(Expense.from_dict(row))

        self.notifications = []
        for row in data["notifications"]:
            self.notifications.append(notification_from_dict(row))

    def save(self):
        folder = os.path.dirname(self.file_path)
        if folder != "":
            os.makedirs(folder, exist_ok=True)

        user_list = []
        for item in self.users:
            user_list.append(item.to_dict())

        session_list = []
        for item in self.sessions:
            session_list.append(item.to_dict())

        appt_list = []
        for item in self.appointments:
            appt_list.append(item.to_dict())

        task_list = []
        for item in self.tasks:
            task_list.append(item.to_dict())

        goal_list = []
        for item in self.goals:
            goal_list.append(item.to_dict())

        event_list = []
        for item in self.events:
            event_list.append(item.to_dict())

        category_list = []
        for item in self.categories:
            category_list.append(item.to_dict())

        budget_list = []
        for item in self.budgets:
            budget_list.append(item.to_dict())

        expense_list = []
        for item in self.expenses:
            expense_list.append(item.to_dict())

        note_list = []
        for item in self.notifications:
            note_list.append(item.to_dict())

        data = {
            "last_id": self.last_id,
            "users": user_list,
            "sessions": session_list,
            "appointments": appt_list,
            "tasks": task_list,
            "goals": goal_list,
            "events": event_list,
            "categories": category_list,
            "budgets": budget_list,
            "expenses": expense_list,
            "notifications": note_list,
        }
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)

    def find_user_by_email(self, email):
        clean_email = email.strip().lower()
        for user in self.users:
            if user.email == clean_email:
                return user
        return None

    def find_user_by_id(self, user_id):
        for user in self.users:
            if user.user_id == user_id:
                return user
        return None

    def find_session(self, session_id):
        for sess in self.sessions:
            if sess.session_id == session_id and sess.active:
                return sess
        return None

    def end_all_user_sessions(self, user_id):
        for sess in self.sessions:
            if sess.user_id == user_id:
                sess.end()

    def user_items(self, collection, user_id):
        result = []
        for item in collection:
            if item.user_id == user_id:
                result.append(item)
        return result

    def find_owned(self, collection, id_attr, item_id, user_id):
        for item in collection:
            if item.user_id != user_id:
                continue
            if id_attr == "item_id" and item.item_id == item_id:
                return item
            if id_attr == "budget_id" and item.budget_id == item_id:
                return item
            if id_attr == "expense_id" and item.expense_id == item_id:
                return item
            if id_attr == "notification_id" and item.notification_id == item_id:
                return item
        return None

    def user_categories(self, user_id):
        result = []
        for cat in self.categories:
            if cat.user_id is None or cat.user_id == user_id:
                result.append(cat)
        return result

    def find_category(self, category_id, user_id):
        for cat in self.user_categories(user_id):
            if cat.category_id == category_id:
                return cat
        return None

    def category_name(self, category_id):
        if category_id is None:
            return "All categories"
        for cat in self.categories:
            if cat.category_id == category_id:
                return cat.name
        return "-"

    def undismissed_notifications(self, user_id):
        result = []
        for note in self.notifications:
            if note.user_id == user_id and not note.dismissed:
                result.append(note)
        return result

# StorageInterface (DIP abstraction from Ch7) and JSON Database implementation.

import json
import os
from abc import ABC, abstractmethod

from models.finance import DEFAULT_CATEGORIES, Budget, Category, Expense
from models.notification import notification_from_dict
from models.planner import Appointment, Event, Goal, Task
from models.user import Session, User


class StorageInterface(ABC):
    """High-level controllers depend on this abstraction (SOLID — DIP)."""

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
        self.users, self.sessions = [], []
        self.appointments, self.tasks, self.goals, self.events = [], [], [], []
        self.categories, self.budgets, self.expenses, self.notifications = [], [], [], []
        self.load()
        if not self.categories:
            for name in DEFAULT_CATEGORIES:
                self.categories.append(Category(self.next_id(), None, name, True))
            self.save()

    def next_id(self):
        self.last_id += 1
        return self.last_id

    def load(self):
        if not os.path.exists(self.file_path):
            return
        with open(self.file_path, "r", encoding="utf-8") as f:
            d = json.load(f)
        self.last_id = d["last_id"]
        self.users = [User.from_dict(x) for x in d["users"]]
        self.sessions = [Session.from_dict(x) for x in d["sessions"]]
        self.appointments = [Appointment.from_dict(x) for x in d["appointments"]]
        self.tasks = [Task.from_dict(x) for x in d["tasks"]]
        self.goals = [Goal.from_dict(x) for x in d["goals"]]
        self.events = [Event.from_dict(x) for x in d["events"]]
        self.categories = [Category.from_dict(x) for x in d["categories"]]
        self.budgets = [Budget.from_dict(x) for x in d["budgets"]]
        self.expenses = [Expense.from_dict(x) for x in d["expenses"]]
        self.notifications = [notification_from_dict(x) for x in d["notifications"]]

    def save(self):
        folder = os.path.dirname(self.file_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        data = {
            "last_id": self.last_id,
            "users": [x.to_dict() for x in self.users],
            "sessions": [x.to_dict() for x in self.sessions],
            "appointments": [x.to_dict() for x in self.appointments],
            "tasks": [x.to_dict() for x in self.tasks],
            "goals": [x.to_dict() for x in self.goals],
            "events": [x.to_dict() for x in self.events],
            "categories": [x.to_dict() for x in self.categories],
            "budgets": [x.to_dict() for x in self.budgets],
            "expenses": [x.to_dict() for x in self.expenses],
            "notifications": [x.to_dict() for x in self.notifications],
        }
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    # ---- Lookup methods with strict per-user isolation (FR1.9) ----
    def find_user_by_email(self, email):
        e = email.strip().lower()
        return next((u for u in self.users if u.email == e), None)

    def find_user_by_id(self, uid):
        return next((u for u in self.users if u.user_id == uid), None)

    def find_session(self, sid):
        return next((s for s in self.sessions if s.session_id == sid and s.active), None)

    def end_all_user_sessions(self, uid):
        for s in self.sessions:
            if s.user_id == uid:
                s.end()

    def user_items(self, collection, uid):
        return [x for x in collection if x.user_id == uid]

    def find_owned(self, collection, id_attr, item_id, uid):
        return next((x for x in collection if getattr(x, id_attr) == item_id and x.user_id == uid), None)

    def user_categories(self, uid):
        return [c for c in self.categories if c.user_id is None or c.user_id == uid]

    def find_category(self, cid, uid):
        return next((c for c in self.user_categories(uid) if c.category_id == cid), None)

    def category_name(self, cid):
        if cid is None:
            return "All categories"
        c = next((x for x in self.categories if x.category_id == cid), None)
        return c.name if c else "-"

    def undismissed_notifications(self, uid):
        return [n for n in self.notifications if n.user_id == uid and not n.dismissed]

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal

from app import create_app
from models.database import Database, StorageInterface
from models.finance import Budget, BudgetCalculator, BudgetStatus, PeriodType, parse_amount, parse_threshold
from models.notification import BudgetExceededAlert, EventReminderNotification, Notification, ThresholdAlert
from models.planner import GoalStatus, PlannerItem, Priority, TaskStatus


class AcceptanceTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_file = os.path.join(self.temp_dir.name, "test_data.json")
        self.app = create_app(Database(self.db_file))
        self.app.config["TESTING"] = True
        self.start_time = datetime(2026, 12, 10, 10, 0, 0)
        self.app.config["TEST_NOW"] = self.start_time
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def register_user(self, client, full_name, email, password):
        return client.post("/register", data={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirmation": password,
        }, follow_redirects=True)

    def login_user(self, client, email, password):
        return client.post("/login", data={
            "email": email,
            "password": password,
        }, follow_redirects=True)

    def test_register_and_login_lockout(self):
        res = self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.assertIn(b"Account created successfully", res.data)

        dup = self.register_user(self.client, "Sara Two", "SARA@example.com", "Passw0rdA")
        self.assertIn(b"already registered", dup.data)

        with open(self.db_file, "r", encoding="utf-8") as file:
            saved_text = file.read()
        self.assertNotIn("Passw0rdA", saved_text)

        for i in range(5):
            res = self.login_user(self.client, "sara@example.com", "Wrong123")
        self.assertIn(b"15 minute(s)", res.data)

        locked_res = self.login_user(self.client, "sara@example.com", "Passw0rdA")
        self.assertIn(b"Account locked", locked_res.data)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        ok_res = self.login_user(self.client, "sara@example.com", "Passw0rdA")
        self.assertIn(b"Welcome, Sara Ali", ok_res.data)

    def test_session_timeout_and_privacy(self):
        self.register_user(self.client, "User A", "a@example.com", "Passw0rdA")
        self.login_user(self.client, "a@example.com", "Passw0rdA")
        self.client.post("/goals/save", data={"item_id": "0", "title": "Private Goal"})
        goal_id = self.app.config["DATABASE"].goals[0].item_id

        client_b = self.app.test_client()
        self.register_user(client_b, "User B", "b@example.com", "Passw0rdB")
        self.login_user(client_b, "b@example.com", "Passw0rdB")
        self.assertEqual(client_b.get("/goals?edit=" + str(goal_id)).status_code, 403)
        self.assertEqual(client_b.post("/goals/" + str(goal_id) + "/delete").status_code, 403)

        self.client.post("/change-password", data={
            "current_password": "Passw0rdA",
            "new_password": "NewPassw0rd1",
            "confirmation": "NewPassw0rd1",
        })
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        self.login_user(self.client, "a@example.com", "NewPassw0rd1")
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=30)
        timeout_res = self.client.get("/dashboard", follow_redirects=True)
        self.assertIn(b"30 minutes", timeout_res.data)

    def test_appointment_conflict_and_save_anyway(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]

        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Lab", "date": "2026-12-12", "start_time": "10:00", "end_time": "11:00"
        })
        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Office Hours", "date": "2026-12-12", "start_time": "11:00", "end_time": "12:00"
        })
        self.assertEqual(len(db.appointments), 2)

        conflict_res = self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Meeting", "date": "2026-12-12", "start_time": "10:30", "end_time": "11:30"
        })
        self.assertIn(b"Scheduling Conflict Alert", conflict_res.data)
        self.assertEqual(len(db.appointments), 2)

        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Meeting", "date": "2026-12-12",
            "start_time": "10:30", "end_time": "11:30", "save_anyway": "yes"
        })
        self.assertEqual(len(db.appointments), 3)

    def test_task_status_and_overdue(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]

        self.client.post("/tasks/save", data={
            "item_id": "0", "title": "Report", "due_date": "2026-12-10", "due_time": "10:10", "priority": Priority.HIGH
        })
        task = db.tasks[0]
        self.assertEqual(task.get_status(), TaskStatus.TO_DO)

        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.COMPLETED})
        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.IN_PROGRESS})
        self.assertEqual(task.get_status(), TaskStatus.IN_PROGRESS)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        self.client.get("/tasks")
        self.assertEqual(task.get_status(), TaskStatus.OVERDUE)

    def test_budget_alerts_and_delete_expense(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        food_id = str(db.categories[0].category_id)

        self.client.post("/budgets/save", data={
            "budget_id": "0", "name": "Food", "amount": "1000.00",
            "period_type": PeriodType.MONTHLY, "start_date": "2026-12-01",
            "category": food_id, "threshold": "80"
        })
        budget = db.budgets[0]

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "795.00", "date": "2026-12-10", "category": food_id
        })
        self.assertEqual(BudgetCalculator().percent_used(budget, db.expenses), 80)
        self.assertEqual(len(db.notifications), 0)

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "5.00", "date": "2026-12-10", "category": food_id
        })
        self.assertEqual(len(db.notifications), 1)
        self.assertIsInstance(db.notifications[0], ThresholdAlert)

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "200.01", "date": "2026-12-10", "category": food_id
        })
        self.assertEqual(len(db.notifications), 2)
        self.assertIsInstance(db.notifications[1], BudgetExceededAlert)
        self.assertEqual(budget.status, BudgetStatus.OVERSPENT)

        first_id = db.expenses[0].expense_id
        self.client.post("/expenses/" + str(first_id) + "/delete")
        self.assertEqual(budget.status, BudgetStatus.NORMAL)
        self.assertEqual(len(db.notifications), 0)

    def test_goals_reminders_and_oop(self):
        db = self.app.config["DATABASE"]
        self.assertIsInstance(db, StorageInterface)
        with self.assertRaises(TypeError):
            PlannerItem(1, 1, "Abstract")
        with self.assertRaises(TypeError):
            Notification(1, 1, "2026-12-10 10:00:00")

        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")

        self.client.post("/goals/save", data={"item_id": "0", "title": "Learn Python"})
        goal = db.goals[0]
        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "100"})
        self.assertEqual(goal.get_status(), GoalStatus.COMPLETED)
        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "80"})
        self.assertEqual(goal.get_status(), GoalStatus.ACTIVE)

        self.client.post("/events/save", data={
            "item_id": "0", "title": "Quiz", "event_date": "2026-12-10", "event_time": "10:05",
            "event_type": "Personal", "reminders": ["1 day before", "At event time"]
        })
        self.assertEqual(len(db.events[0].reminders), 1)
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=5)
        self.client.get("/notifications")
        self.assertIsInstance(db.notifications[0], EventReminderNotification)

        pages = ["/dashboard", "/profile", "/appointments", "/tasks", "/goals",
                 "/events", "/budgets", "/expenses", "/summaries", "/notifications"]
        for url in pages:
            self.assertEqual(self.client.get(url).status_code, 200)
        reloaded = Database(self.db_file)
        self.assertEqual(len(reloaded.users), 1)

    def test_budget_amounts_and_dates(self):
        bad_amounts = ["0", "-1", "1e3", "10.000", "NaN", "Infinity", "²"]
        for value in bad_amounts:
            self.assertIsNone(parse_amount(value))
        self.assertEqual(parse_amount("10.25"), Decimal("10.25"))

        bad_thresholds = ["0", "101", "²", "80.5", "-1"]
        for value in bad_thresholds:
            self.assertIsNone(parse_threshold(value))
        self.assertEqual(parse_threshold(""), 80)
        self.assertEqual(parse_threshold("100"), 100)

        cases = [
            ("2026-01-31", PeriodType.MONTHLY, "2026-02-28"),
            ("2028-01-31", PeriodType.MONTHLY, "2028-02-29"),
            ("2026-02-15", PeriodType.MONTHLY, "2026-03-14"),
            ("2026-12-01", PeriodType.MONTHLY, "2026-12-31"),
            ("2026-12-29", PeriodType.WEEKLY, "2027-01-04"),
        ]
        for row in cases:
            budget = Budget(1, 1, "Test", Decimal("100"), row[1], row[0])
            self.assertEqual(budget.end_date, row[2])
            self.assertFalse(budget.validate())

        self.assertTrue(Budget(1, 1, "Test", Decimal("-1"), PeriodType.WEEKLY, "2026-12-01").validate())
        self.assertTrue(Budget(1, 1, "Test", Decimal("1"), PeriodType.WEEKLY, "9999-12-31").validate())
        self.assertTrue(Budget(1, 1, "Test", Decimal("1"), PeriodType.CUSTOM, "2026-12-10", "2026-12-01").validate())

    def test_budget_edit_overlap_and_close(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        cat_id = str(db.categories[0].category_id)

        form = {
            "budget_id": "0", "name": "Food", "amount": "1000", "period_type": "Custom",
            "start_date": "2026-12-01", "end_date": "2026-12-10", "category": cat_id, "threshold": "80"
        }
        self.assertEqual(self.client.post("/budgets/save", data=form).status_code, 302)
        budget_id = db.budgets[0].budget_id

        overlap_form = form.copy()
        overlap_form["name"] = "Overlap"
        res = self.client.post("/budgets/save", data=overlap_form)
        self.assertIn(b"Overlaps with budget", res.data)
        self.assertEqual(len(db.budgets), 1)

        bad_form = form.copy()
        bad_form["threshold"] = "²"
        res = self.client.post("/budgets/save", data=bad_form)
        self.assertIn(b"Threshold must be between", res.data)

        edit_form = form.copy()
        edit_form["budget_id"] = str(budget_id)
        edit_form["name"] = "Edited"
        self.assertEqual(self.client.post("/budgets/save", data=edit_form).status_code, 302)
        self.assertEqual(db.budgets[0].name, "Edited")

        self.client.post("/expenses/save", data={"amount": "100", "date": "2026-12-10", "category": cat_id})
        self.app.config["TEST_NOW"] = self.start_time + timedelta(days=1)
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        self.client.get("/budgets")
        self.assertEqual(db.budgets[0].status, BudgetStatus.CLOSED)

        reopen_form = form.copy()
        reopen_form["budget_id"] = str(budget_id)
        reopen_form["name"] = "Reopened"
        self.client.post("/budgets/save", data=reopen_form)
        self.assertEqual(db.budgets[0].name, "Edited")

        self.client.post("/budgets/" + str(budget_id) + "/delete")
        self.assertEqual(len(db.budgets), 0)
        self.assertEqual(len(db.expenses), 1)

    def test_categories_and_user_privacy(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        self.assertEqual(len(db.categories), 8)

        self.client.post("/categories/add", data={"name": "Pets"})
        cat = db.categories[-1]
        self.client.post("/categories/add", data={"name": " pets "})
        self.assertEqual(len(db.categories), 9)

        self.client.post("/categories/" + str(cat.category_id) + "/rename", data={"name": "Animals"})
        self.assertEqual(cat.name, "Animals")
        first_default = str(db.categories[0].category_id)
        self.assertEqual(self.client.post("/categories/" + first_default + "/delete").status_code, 403)
        self.assertEqual(self.client.post("/categories/" + first_default + "/rename", data={"name": "New"}).status_code, 403)

        self.client.post("/budgets/save", data={
            "name": "Pets budget", "amount": "100", "period_type": "Weekly",
            "start_date": "2026-12-10", "category": str(cat.category_id)
        })
        self.client.post("/categories/" + str(cat.category_id) + "/delete")
        self.assertIn(cat, db.categories)

        client_b = self.app.test_client()
        self.register_user(client_b, "User B", "b@example.com", "Passw0rdB")
        self.login_user(client_b, "b@example.com", "Passw0rdB")
        self.assertNotIn(b"Animals", client_b.get("/budgets").data)
        self.assertEqual(client_b.post("/categories/" + str(cat.category_id) + "/delete").status_code, 403)
        self.assertEqual(client_b.get("/budgets?edit=" + str(db.budgets[0].budget_id)).status_code, 403)

        self.client.post("/budgets/" + str(db.budgets[0].budget_id) + "/delete")
        self.client.post("/categories/" + str(cat.category_id) + "/delete")
        self.assertNotIn(cat, db.categories)

    def test_budget_edit_updates_alerts(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        cat_id = str(db.categories[0].category_id)

        form = {
            "name": "Food", "amount": "100", "period_type": "Monthly",
            "start_date": "2026-12-01", "category": cat_id, "threshold": "80"
        }
        self.client.post("/budgets/save", data=form)
        self.client.post("/expenses/save", data={"amount": "90", "date": "2026-12-10", "category": cat_id})
        note = db.notifications[0]
        self.client.post("/notifications/" + str(note.notification_id) + "/dismiss")

        edit_form = form.copy()
        edit_form["budget_id"] = str(db.budgets[0].budget_id)
        edit_form["name"] = "Renamed"
        edit_form["amount"] = "105"
        self.client.post("/budgets/save", data=edit_form)

        self.assertEqual(len(db.notifications), 1)
        self.assertEqual(note.budget_name, "Renamed")
        self.assertEqual(note.amount_remaining, Decimal("15"))
        self.assertTrue(note.dismissed)

    def test_dashboard_and_summaries(self):
        self.register_user(self.client, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.client, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        cat_id = str(db.categories[0].category_id)

        self.assertIn(b"Nothing to show.", self.client.get("/dashboard").data)
        for day in range(11, 17):
            self.client.post("/appointments/save", data={
                "title": "Appointment " + str(day), "date": "2026-12-" + str(day),
                "start_time": "10:00", "end_time": "11:00"
            })
            self.client.post("/events/save", data={
                "title": "Event " + str(day), "event_date": "2026-12-" + str(day),
                "event_time": "10:00", "event_type": "Personal"
            })

        self.client.post("/tasks/save", data={"title": "Pending task", "due_date": "2026-12-18", "priority": Priority.MEDIUM})
        self.client.post("/tasks/save", data={"title": "Finished task", "due_date": "2026-12-18", "priority": Priority.LOW})
        self.client.post("/tasks/" + str(db.tasks[-1].item_id) + "/status", data={"status": TaskStatus.COMPLETED})
        self.client.post("/goals/save", data={"title": "Active goal"})
        self.client.post("/goals/save", data={"title": "Completed goal"})
        self.client.post("/goals/" + str(db.goals[-1].item_id) + "/progress", data={"progress": "100"})
        self.client.post("/budgets/save", data={"name": "Future budget", "amount": "100", "period_type": "Weekly", "start_date": "2026-12-20"})

        page = self.client.get("/dashboard").data
        expected_shown = [b"Appointment 11", b"Appointment 15", b"Event 11", b"Event 15", b"Active goal", b"Pending task"]
        for text in expected_shown:
            self.assertIn(text, page)
        expected_hidden = [b"Appointment 16", b"Event 16", b"Completed goal", b"Finished task", b"Future budget", b'http-equiv="refresh"']
        for text in expected_hidden:
            self.assertNotIn(text, page)

        self.client.post("/expenses/save", data={"amount": "20", "date": "2026-12-10", "category": cat_id})
        self.client.post("/expenses/save", data={"amount": "30", "date": "2026-12-01", "category": cat_id})
        self.assertIn(b"20.00", self.client.get("/summaries?period=week").data)
        self.assertIn(b"50.00", self.client.get("/summaries").data)
        self.assertIn(b"20.00", self.client.get("/summaries?period=custom&start_date=2026-12-10&end_date=2026-12-10&category=" + cat_id).data)

        bad_queries = [
            ("period=custom&start_date=2026-12-10&end_date=2026-12-01", b"End date cannot be before start date"),
            ("period=invalid", b"Choose a valid period"),
            ("category=invalid", b"Please choose a valid category"),
        ]
        for pair in bad_queries:
            page = self.client.get("/summaries?" + pair[0]).data
            self.assertIn(pair[1], page)
            self.assertNotIn(b"Total Expenses:", page)


if __name__ == "__main__":
    unittest.main()

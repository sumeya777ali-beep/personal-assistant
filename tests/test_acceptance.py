# Automated Acceptance Tests (Bonus +10 pts — Section 10 of our SRS).
# Each test is named after the Acceptance Test IDs (AT-xxx) from Section 10.
#
# Run all tests with:
#     python -m unittest discover -s tests -v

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
        # Create a temporary JSON file so tests never touch real user data.
        self.temp_folder = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_folder.name, "test_data.json")
        self.app = create_app(Database(self.database_path))
        self.app.config["TESTING"] = True

        # Fixed test clock (Section 10.1) so we can advance time in tests.
        self.start_time = datetime(2026, 12, 10, 10, 0, 0)
        self.app.config["TEST_NOW"] = self.start_time
        self.browser = self.app.test_client()

    def tearDown(self):
        self.temp_folder.cleanup()

    def register_user(self, browser, full_name, email, password):
        return browser.post("/register", data={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirmation": password,
        }, follow_redirects=True)

    def login_user(self, browser, email, password):
        return browser.post("/login", data={
            "email": email,
            "password": password,
        }, follow_redirects=True)

    # =========================================================================
    # AT-001, AT-002, AT-004, AT-006, AT-007: Register, Hash & 15-Min Lockout
    # =========================================================================
    def test_AT001_AT002_AT004_AT006_AT007_register_and_login_lockout(self):
        # AT-001: Register a valid account
        response = self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.assertIn(b"Account created successfully", response.data)

        # AT-002: Reject the same email with different letter case
        duplicate = self.register_user(self.browser, "Sara Two", "SARA@example.com", "Passw0rdA")
        self.assertIn(b"already registered", duplicate.data)

        # AT-004: Password is NEVER saved as plain text in JSON
        with open(self.database_path, "r", encoding="utf-8") as file:
            saved_text = file.read()
        self.assertNotIn("Passw0rdA", saved_text)

        # AT-006: 5 wrong passwords lock the account for 15 minutes
        for _ in range(5):
            response = self.login_user(self.browser, "sara@example.com", "Wrong123")
        self.assertIn(b"15 minute(s)", response.data)

        # Even the correct password is refused while locked
        locked_response = self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        self.assertIn(b"Account locked", locked_response.data)

        # AT-007: Advance clock by 15 minutes -> account unlocks and logs in
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        success_response = self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        self.assertIn(b"Welcome, Sara Ali", success_response.data)

    # =========================================================================
    # AT-009, AT-010, AT-015: Session Timeout, Password Change & User Privacy
    # =========================================================================
    def test_AT009_AT010_AT015_session_timeout_and_privacy(self):
        # User A registers, logs in, and creates a private goal
        self.register_user(self.browser, "User A", "a@example.com", "Passw0rdA")
        self.login_user(self.browser, "a@example.com", "Passw0rdA")
        self.browser.post("/goals/save", data={"item_id": "0", "title": "Private Goal"})
        goal_a_id = self.app.config["DATABASE"].goals[0].item_id

        # AT-010: User B tries to edit or delete User A's goal -> Denied (403)
        browser_b = self.app.test_client()
        self.register_user(browser_b, "User B", "b@example.com", "Passw0rdB")
        self.login_user(browser_b, "b@example.com", "Passw0rdB")
        self.assertEqual(browser_b.get(f"/goals?edit={goal_a_id}").status_code, 403)
        self.assertEqual(browser_b.post(f"/goals/{goal_a_id}/delete").status_code, 403)

        # AT-015: Changing password ends the active session and requires re-login
        self.browser.post("/change-password", data={
            "current_password": "Passw0rdA",
            "new_password": "NewPassw0rd1",
            "confirmation": "NewPassw0rd1",
        })
        self.assertEqual(self.browser.get("/dashboard").status_code, 302)

        # AT-009: Staying idle for 30 minutes expires the session
        self.login_user(self.browser, "a@example.com", "NewPassw0rd1")
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=30)
        timeout_response = self.browser.get("/dashboard", follow_redirects=True)
        self.assertIn(b"30 minutes", timeout_response.data)

    # =========================================================================
    # AT-023 (BR-A1, BR-A2): Appointment Overlap Conflict Alert & Save Anyway
    # =========================================================================
    def test_AT023_appointment_conflict_alert_and_save_anyway(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        database = self.app.config["DATABASE"]

        # Add appointment 10:00 - 11:00
        self.browser.post("/appointments/save", data={
            "item_id": "0", "title": "Lab", "date": "2026-12-12", "start_time": "10:00", "end_time": "11:00"
        })

        # Back-to-back appointment 11:00 - 12:00 is NOT a conflict (BR-A1)
        self.browser.post("/appointments/save", data={
            "item_id": "0", "title": "Office Hours", "date": "2026-12-12", "start_time": "11:00", "end_time": "12:00"
        })
        self.assertEqual(len(database.appointments), 2)

        # Overlapping appointment 10:30 - 11:30 shows a Conflict Alert and waits
        conflict_response = self.browser.post("/appointments/save", data={
            "item_id": "0", "title": "Meeting", "date": "2026-12-12", "start_time": "10:30", "end_time": "11:30"
        })
        self.assertIn(b"Scheduling Conflict Alert", conflict_response.data)
        self.assertEqual(len(database.appointments), 2)

        # Clicking "Save Anyway" saves the overlapping appointment (BR-A2)
        self.browser.post("/appointments/save", data={
            "item_id": "0", "title": "Meeting", "date": "2026-12-12",
            "start_time": "10:30", "end_time": "11:30", "save_anyway": "yes"
        })
        self.assertEqual(len(database.appointments), 3)

    # =========================================================================
    # AT-027, AT-028: Task Status Changes, Reopening & Automatic Overdue
    # =========================================================================
    def test_AT027_AT028_task_status_reopen_and_overdue(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        database = self.app.config["DATABASE"]

        # New task starts with status "To Do"
        self.browser.post("/tasks/save", data={
            "item_id": "0", "title": "Report", "due_date": "2026-12-10", "due_time": "10:10", "priority": Priority.HIGH
        })
        task = database.tasks[0]
        self.assertEqual(task.get_status(), TaskStatus.TO_DO)

        # AT-027: Mark Completed, then reopen back to In Progress (BR-T1)
        self.browser.post(f"/tasks/{task.item_id}/status", data={"status": TaskStatus.COMPLETED})
        self.browser.post(f"/tasks/{task.item_id}/status", data={"status": TaskStatus.IN_PROGRESS})
        self.assertEqual(task.get_status(), TaskStatus.IN_PROGRESS)

        # AT-028: Advance clock past 10:10 -> System Clock marks task Overdue
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        self.browser.get("/tasks")
        self.assertEqual(task.get_status(), TaskStatus.OVERDUE)

    # =========================================================================
    # AT-048, AT-049, AT-052: Exact 79.5% vs 80% Threshold & Budget Exceeded
    # =========================================================================
    def test_AT048_AT049_AT052_budget_threshold_and_exceeded_alerts(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        database = self.app.config["DATABASE"]
        food_category_id = database.categories[0].category_id

        # Create a Monthly Food budget of 1000.00 with 80% threshold
        self.browser.post("/budgets/save", data={
            "budget_id": "0", "name": "Food", "amount": "1000.00",
            "period_type": PeriodType.MONTHLY, "start_date": "2026-12-01",
            "category": str(food_category_id), "threshold": "80"
        })
        budget = database.budgets[0]

        # AT-048: 795.00 = 79.5% exact (display rounds to 80%, but NO ThresholdAlert!)
        self.browser.post("/expenses/save", data={
            "expense_id": "0", "amount": "795.00", "date": "2026-12-10", "category": str(food_category_id)
        })
        self.assertEqual(BudgetCalculator().percent_used(budget, database.expenses), 80)
        self.assertEqual(len(database.notifications), 0)

        # +5.00 = 800.00 (exact 80.0%) -> ThresholdAlert is created!
        self.browser.post("/expenses/save", data={
            "expense_id": "0", "amount": "5.00", "date": "2026-12-10", "category": str(food_category_id)
        })
        self.assertEqual(len(database.notifications), 1)
        self.assertIsInstance(database.notifications[0], ThresholdAlert)

        # AT-049: +200.01 = 1000.01 -> BudgetExceededAlert is created!
        self.browser.post("/expenses/save", data={
            "expense_id": "0", "amount": "200.01", "date": "2026-12-10", "category": str(food_category_id)
        })
        self.assertEqual(len(database.notifications), 2)
        self.assertIsInstance(database.notifications[1], BudgetExceededAlert)
        self.assertEqual(budget.status, BudgetStatus.OVERSPENT)

        # AT-052: Delete the 795.00 expense -> alerts are cleared automatically
        first_expense_id = database.expenses[0].expense_id
        self.browser.post(f"/expenses/{first_expense_id}/delete")
        self.assertEqual(budget.status, BudgetStatus.NORMAL)
        self.assertEqual(len(database.notifications), 0)

    # =========================================================================
    # AT-060, AT-065, AT-069: Goals, Event Reminders & OOP Architecture Check
    # =========================================================================
    def test_AT060_AT065_AT069_goals_reminders_and_oop_principles(self):
        database = self.app.config["DATABASE"]

        # Verify OOP Abstraction & Dependency Inversion (StorageInterface)
        self.assertIsInstance(database, StorageInterface)
        with self.assertRaises(TypeError):
            PlannerItem(1, 1, "Cannot Instantiate Abstract Class")
        with self.assertRaises(TypeError):
            Notification(1, 1, "2026-12-10 10:00:00")

        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")

        # AT-060: Goal at 100% -> Completed, lowered to 80% -> Active again
        self.browser.post("/goals/save", data={"item_id": "0", "title": "Learn Python"})
        goal = database.goals[0]
        self.browser.post(f"/goals/{goal.item_id}/progress", data={"progress": "100"})
        self.assertEqual(goal.get_status(), GoalStatus.COMPLETED)
        self.browser.post(f"/goals/{goal.item_id}/progress", data={"progress": "80"})
        self.assertEqual(goal.get_status(), GoalStatus.ACTIVE)

        # AT-065 & AT-069: Event in 5 mins skips past reminder, delivers due reminder
        self.browser.post("/events/save", data={
            "item_id": "0", "title": "Quiz", "event_date": "2026-12-10", "event_time": "10:05",
            "event_type": "Personal", "reminders": ["1 day before", "At event time"]
        })
        self.assertEqual(len(database.events[0].reminders), 1)
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=5)
        self.browser.get("/notifications")
        self.assertIsInstance(database.notifications[0], EventReminderNotification)

        # Every page loads cleanly (HTTP 200) and JSON reloads from disk
        for page_url in ["/dashboard", "/profile", "/appointments", "/tasks", "/goals",
                         "/events", "/budgets", "/expenses", "/summaries", "/notifications"]:
            self.assertEqual(self.browser.get(page_url).status_code, 200)
        reloaded_database = Database(self.database_path)
        self.assertEqual(len(reloaded_database.users), 1)


    # =========================================================================
    # Additional Phase 3 regression tests: budgets, categories, dashboard, summaries
    # =========================================================================
    def test_budget_validation_and_period_dates(self):
        for amount in ("0", "-1", "1e3", "10.000", "NaN", "Infinity", "²"):
            with self.subTest(amount=amount):
                self.assertIsNone(parse_amount(amount))
        self.assertEqual(parse_amount("10.25"), Decimal("10.25"))
        for threshold in ("0", "101", "²", "80.5", "-1"):
            with self.subTest(threshold=threshold):
                self.assertIsNone(parse_threshold(threshold))
        self.assertEqual(parse_threshold(""), 80)
        self.assertEqual(parse_threshold("100"), 100)
        for start, period, expected in (
            ("2026-01-31", PeriodType.MONTHLY, "2026-02-28"),
            ("2028-01-31", PeriodType.MONTHLY, "2028-02-29"),
            ("2026-02-15", PeriodType.MONTHLY, "2026-03-14"),
            ("2026-12-01", PeriodType.MONTHLY, "2026-12-31"),
            ("2026-12-29", PeriodType.WEEKLY, "2027-01-04"),
        ):
            with self.subTest(start=start, period=period):
                budget = Budget(1, 1, "Test", Decimal("100"), period, start)
                self.assertEqual(budget.end_date, expected)
                self.assertFalse(budget.validate())
        self.assertTrue(Budget(1, 1, "Test", Decimal("-1"), PeriodType.WEEKLY, "2026-12-01").validate())
        self.assertTrue(Budget(1, 1, "Test", Decimal("1"), PeriodType.WEEKLY, "9999-12-31").validate())
        self.assertTrue(Budget(1, 1, "Test", Decimal("1"), PeriodType.CUSTOM, "2026-12-10", "2026-12-01").validate())

    def test_budget_create_edit_overlap_close_and_delete(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        category = str(db.categories[0].category_id)
        data = {"budget_id": "0", "name": "Food", "amount": "1000", "period_type": "Custom",
                "start_date": "2026-12-01", "end_date": "2026-12-10", "category": category, "threshold": "80"}
        self.assertEqual(self.browser.post("/budgets/save", data=data).status_code, 302)
        budget_id = db.budgets[0].budget_id
        response = self.browser.post("/budgets/save", data=dict(data, name="Overlap"))
        self.assertIn(b"Overlaps with budget", response.data)
        self.assertEqual(len(db.budgets), 1)
        response = self.browser.post("/budgets/save", data=dict(data, threshold="²"))
        self.assertIn(b"Threshold must be between", response.data)
        self.assertEqual(self.browser.post("/budgets/save", data=dict(data, budget_id=str(budget_id), name="Edited")).status_code, 302)
        self.assertEqual(db.budgets[0].name, "Edited")
        self.browser.post("/expenses/save", data={"amount": "100", "date": "2026-12-10", "category": category})
        self.app.config["TEST_NOW"] = self.start_time + timedelta(days=1)
        # Re-login after the elapsed session timeout.
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        self.browser.get("/budgets")
        self.assertEqual(db.budgets[0].status, BudgetStatus.CLOSED)
        self.browser.post("/budgets/save", data=dict(data, budget_id=str(budget_id), name="Reopened"))
        self.assertEqual(db.budgets[0].name, "Edited")
        self.browser.post(f"/budgets/{budget_id}/delete")
        self.assertFalse(db.budgets)
        self.assertEqual(len(db.expenses), 1)

    def test_categories_management_and_isolation(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        self.assertEqual(len(db.categories), 8)
        self.browser.post("/categories/add", data={"name": "Pets"})
        cat = db.categories[-1]
        self.browser.post("/categories/add", data={"name": " pets "})
        self.assertEqual(len(db.categories), 9)
        self.browser.post(f"/categories/{cat.category_id}/rename", data={"name": "Animals"})
        self.assertEqual(cat.name, "Animals")
        self.assertEqual(self.browser.post(f"/categories/{db.categories[0].category_id}/delete").status_code, 403)
        self.assertEqual(self.browser.post(f"/categories/{db.categories[0].category_id}/rename", data={"name": "New"}).status_code, 403)
        self.browser.post("/budgets/save", data={"name": "Pets budget", "amount": "100", "period_type": "Weekly",
                          "start_date": "2026-12-10", "category": str(cat.category_id)})
        self.browser.post(f"/categories/{cat.category_id}/delete")
        self.assertIn(cat, db.categories)
        second = self.app.test_client()
        self.register_user(second, "User B", "b@example.com", "Passw0rdB")
        self.login_user(second, "b@example.com", "Passw0rdB")
        self.assertNotIn(b"Animals", second.get("/budgets").data)
        self.assertEqual(second.post(f"/categories/{cat.category_id}/delete").status_code, 403)
        self.assertEqual(second.get(f"/budgets?edit={db.budgets[0].budget_id}").status_code, 403)
        self.browser.post(f"/budgets/{db.budgets[0].budget_id}/delete")
        self.browser.post(f"/categories/{cat.category_id}/delete")
        self.assertNotIn(cat, db.categories)

    def test_budget_edit_updates_alert_details(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        category = str(db.categories[0].category_id)
        data = {"name": "Food", "amount": "100", "period_type": "Monthly",
                "start_date": "2026-12-01", "category": category, "threshold": "80"}
        self.browser.post("/budgets/save", data=data)
        self.browser.post("/expenses/save", data={"amount": "90", "date": "2026-12-10", "category": category})
        note = db.notifications[0]
        self.browser.post(f"/notifications/{note.notification_id}/dismiss")
        self.browser.post("/budgets/save", data=dict(data, budget_id=str(db.budgets[0].budget_id), name="Renamed", amount="105"))
        self.assertEqual(len(db.notifications), 1)
        self.assertEqual(note.budget_name, "Renamed")
        self.assertEqual(note.amount_remaining, Decimal("15"))
        self.assertTrue(note.dismissed)

    def test_dashboard_and_summary_filters(self):
        self.register_user(self.browser, "Sara Ali", "sara@example.com", "Passw0rdA")
        self.login_user(self.browser, "sara@example.com", "Passw0rdA")
        db = self.app.config["DATABASE"]
        category = str(db.categories[0].category_id)
        self.assertIn(b"Nothing to show.", self.browser.get("/dashboard").data)
        for day in range(11, 17):
            self.browser.post("/appointments/save", data={"title": f"Appointment {day}", "date": f"2026-12-{day}",
                              "start_time": "10:00", "end_time": "11:00"})
            self.browser.post("/events/save", data={"title": f"Event {day}", "event_date": f"2026-12-{day}",
                              "event_time": "10:00", "event_type": "Personal"})
        self.browser.post("/tasks/save", data={"title": "Pending task", "due_date": "2026-12-18", "priority": Priority.MEDIUM})
        self.browser.post("/tasks/save", data={"title": "Finished task", "due_date": "2026-12-18", "priority": Priority.LOW})
        self.browser.post(f"/tasks/{db.tasks[-1].item_id}/status", data={"status": TaskStatus.COMPLETED})
        self.browser.post("/goals/save", data={"title": "Active goal"})
        self.browser.post("/goals/save", data={"title": "Completed goal"})
        self.browser.post(f"/goals/{db.goals[-1].item_id}/progress", data={"progress": "100"})
        self.browser.post("/budgets/save", data={"name": "Future budget", "amount": "100", "period_type": "Weekly", "start_date": "2026-12-20"})
        page = self.browser.get("/dashboard").data
        for text in (b"Appointment 11", b"Appointment 15", b"Event 11", b"Event 15", b"Active goal", b"Pending task"):
            self.assertIn(text, page)
        for text in (b"Appointment 16", b"Event 16", b"Completed goal", b"Finished task", b"Future budget", b'http-equiv="refresh"'):
            self.assertNotIn(text, page)
        self.browser.post("/expenses/save", data={"amount": "20", "date": "2026-12-10", "category": category})
        self.browser.post("/expenses/save", data={"amount": "30", "date": "2026-12-01", "category": category})
        self.assertIn(b"20.00", self.browser.get("/summaries?period=week").data)
        self.assertIn(b"50.00", self.browser.get("/summaries").data)
        self.assertIn(b"20.00", self.browser.get(f"/summaries?period=custom&start_date=2026-12-10&end_date=2026-12-10&category={category}").data)
        for query, error in (("period=custom&start_date=2026-12-10&end_date=2026-12-01", b"End date cannot be before start date"),
                             ("period=invalid", b"Choose a valid period"), ("category=invalid", b"Please choose a valid category")):
            with self.subTest(query=query):
                page = self.browser.get("/summaries?" + query).data
                self.assertIn(error, page)
                self.assertNotIn(b"Total Expenses:", page)


if __name__ == "__main__":
    unittest.main()

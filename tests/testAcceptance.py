import os
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal

from app import create_app
from models.budget import Budget, BudgetCalculator, BudgetStatus, PeriodType, parse_amount, parse_threshold
from models.database import Database, MemoryDatabase, StorageInterface
from models.notification import BudgetExceededAlert, EventReminderNotification, Notification, ThresholdAlert
from models.planner_base import GoalStatus, PlannerItem, Priority, TaskStatus


class AcceptanceTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_file = os.path.join(self.temp_dir.name, "student_data.json")
        self.app = create_app(Database(self.db_file))
        self.app.config["TESTING"] = True
        self.start_time = datetime(2026, 12, 10, 10, 0, 0)
        self.app.config["TEST_NOW"] = self.start_time
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def registerAccount(self, client, full_name, email, password):
        return client.post("/register", data={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirmation": password,
        }, follow_redirects=True)

    def signInAccount(self, client, email, password):
        return client.post("/login", data={
            "email": email,
            "password": password,
        }, follow_redirects=True)

    def testRegistrationAndPasswordRules(self):
        weak = self.registerAccount(self.client, "Nour Hassan", "nour.hassan@cu.edu.eg", "abc123")
        self.assertIn(b"at least 8 characters", weak.data)

        ok = self.registerAccount(self.client, "Nour Hassan", "nour.hassan@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Account created successfully", ok.data)

        dup = self.registerAccount(self.client, "Nour H", "NOUR.HASSAN@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"already registered", dup.data)

        with open(self.db_file, "r", encoding="utf-8") as file:
            saved_text = file.read()
        self.assertNotIn("Nour2026Pass", saved_text)

        self.registerAccount(self.client, "Salma Adel", "salma.adel@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        self.assertNotEqual(db.users[0].get_password_hash(), db.users[1].get_password_hash())

    def testLoginFailureAndAccountLockout(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")

        wrong_email = self.signInAccount(self.client, "unknown@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Invalid email or password", wrong_email.data)

        for step in range(5):
            res = self.signInAccount(self.client, "nour@cu.edu.eg", "BadPass99")
        self.assertIn(b"15 minute(s)", res.data)

        locked_res = self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Account locked", locked_res.data)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        ok_res = self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Welcome, Nour Hassan", ok_res.data)

    def testSessionExpiryAndPasswordLogout(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")

        self.client.post("/change-password", data={
            "current_password": "Nour2026Pass",
            "new_password": "UpdatedNour99",
            "confirmation": "UpdatedNour99",
        })
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        self.signInAccount(self.client, "nour@cu.edu.eg", "UpdatedNour99")
        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=30)
        timeout_res = self.client.get("/dashboard", follow_redirects=True)
        self.assertIn(b"30 minutes", timeout_res.data)

    def testProfileUpdateAndReadOnlyFields(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        user = self.app.config["DATABASE"].users[0]

        bad = self.client.post("/profile", data={
            "full_name": "N",
            "email": "hacked@cu.edu.eg",
            "phone": "01012345678",
            "date_of_birth": "2004-05-10",
            "currency": "USD",
        })
        self.assertIn(b"Full name must be 2 to 50 characters.", bad.data)
        self.assertEqual(user.full_name, "Nour Hassan")
        self.assertEqual(user.email, "nour@cu.edu.eg")

        self.client.post("/profile", data={
            "full_name": "Nour Mohamed Hassan",
            "email": "hacked@cu.edu.eg",
            "phone": "01012345678",
            "date_of_birth": "2004-05-10",
            "currency": "USD",
        })
        self.assertEqual(user.full_name, "Nour Mohamed Hassan")
        self.assertEqual(user.currency, "USD")
        self.assertEqual(user.email, "nour@cu.edu.eg")

    def testUserDataIsolationAndForbiddenAccess(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        self.client.post("/goals/save", data={"item_id": "0", "title": "Finish Graduation Project"})
        self.client.post("/categories/add", data={"name": "Printing"})
        custom_cat_id = str(db.categories[-1].category_id)
        self.client.post("/budgets/save", data={
            "budget_id": "0", "name": "Campus Books", "amount": "300",
            "period_type": PeriodType.MONTHLY, "start_date": "2026-12-01",
            "category": custom_cat_id
        })
        goal_id = str(db.goals[0].item_id)
        budget_id = str(db.budgets[0].budget_id)

        omar = self.app.test_client()
        self.registerAccount(omar, "Omar Tarek", "omar@cu.edu.eg", "Omar2026Pass")
        self.signInAccount(omar, "omar@cu.edu.eg", "Omar2026Pass")

        self.assertEqual(omar.get("/goals?edit=" + goal_id).status_code, 403)
        self.assertEqual(omar.post("/goals/" + goal_id + "/delete").status_code, 403)
        self.assertEqual(omar.get("/budgets?edit=" + budget_id).status_code, 403)
        self.assertEqual(omar.post("/categories/" + custom_cat_id + "/delete").status_code, 403)
        self.assertNotIn(b"Printing", omar.get("/budgets").data)

    def testAppointmentViewsAndTimeOverlap(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        bad = self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Wrong Slot", "date": "2026-12-12",
            "start_time": "14:00", "end_time": "13:00"
        })
        self.assertIn(b"End time must be after start time.", bad.data)

        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Networks Section", "date": "2026-12-12",
            "start_time": "10:00", "end_time": "11:00"
        })
        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "SWE TA Discussion", "date": "2026-12-12",
            "start_time": "11:00", "end_time": "12:00"
        })
        self.assertEqual(len(db.appointments), 2)

        conflict = self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Team Sync", "date": "2026-12-12",
            "start_time": "10:30", "end_time": "11:30"
        })
        self.assertIn(b"Scheduling Conflict Alert", conflict.data)
        self.assertEqual(len(db.appointments), 2)

        self.client.post("/appointments/save", data={
            "item_id": "0", "title": "Team Sync", "date": "2026-12-12",
            "start_time": "10:30", "end_time": "11:30", "save_anyway": "yes"
        })
        self.assertEqual(len(db.appointments), 3)
        self.assertIn(b"Networks Section", self.client.get("/appointments?view=day&date=2026-12-12").data)
        self.assertIn(b"SWE TA Discussion", self.client.get("/appointments?view=week&date=2026-12-12").data)

    def testTaskPriorityConflictAndOverdue(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        self.client.post("/tasks/save", data={
            "item_id": "0", "title": "Submit Phase 3 Code", "due_date": "2026-12-10",
            "due_time": "10:10", "priority": Priority.HIGH
        })
        task = db.tasks[0]
        self.assertEqual(task.get_status(), TaskStatus.TO_DO)

        high_conflict = self.client.post("/tasks/save", data={
            "item_id": "0", "title": "Submit UML File", "due_date": "2026-12-10",
            "due_time": "10:10", "priority": Priority.HIGH
        })
        self.assertIn(b"Scheduling Conflict Alert", high_conflict.data)

        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.COMPLETED})
        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.IN_PROGRESS})
        self.assertEqual(task.get_status(), TaskStatus.IN_PROGRESS)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        self.client.get("/tasks")
        self.assertEqual(task.get_status(), TaskStatus.OVERDUE)

        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.TO_DO})
        self.assertEqual(task.get_status(), TaskStatus.OVERDUE)

        self.client.post("/tasks/save", data={
            "item_id": str(task.item_id), "title": "Submit Phase 3 Code",
            "due_date": "2026-12-15", "due_time": "12:00", "priority": Priority.HIGH
        })
        task = db.tasks[0]
        self.client.post("/tasks/" + str(task.item_id) + "/status", data={"status": TaskStatus.TO_DO})
        self.assertEqual(task.get_status(), TaskStatus.TO_DO)

    def testCategoryGuardsAndCustomManagement(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        self.assertEqual(len(db.categories), 8)

        first_default = str(db.categories[0].category_id)
        self.assertEqual(self.client.post("/categories/" + first_default + "/delete").status_code, 403)
        self.assertEqual(self.client.post("/categories/" + first_default + "/rename", data={"name": "Meals"}).status_code, 403)

        self.client.post("/categories/add", data={"name": "Lab Supplies"})
        cat = db.categories[-1]
        self.client.post("/categories/add", data={"name": " lab supplies "})
        self.assertEqual(len(db.categories), 9)

        self.client.post("/categories/" + str(cat.category_id) + "/rename", data={"name": "Hardware Lab"})
        self.assertEqual(cat.name, "Hardware Lab")

        self.client.post("/expenses/save", data={"amount": "45", "date": "2026-12-10", "category": str(cat.category_id)})
        self.client.post("/categories/" + str(cat.category_id) + "/delete")
        self.assertIn(cat, db.categories)

        self.client.post("/expenses/" + str(db.expenses[0].expense_id) + "/delete")
        self.client.post("/categories/" + str(cat.category_id) + "/delete")
        self.assertNotIn(cat, db.categories)

    def testExpenseValidationAndFiltering(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        food_id = str(db.categories[0].category_id)
        transport_id = str(db.categories[1].category_id)

        future = self.client.post("/expenses/save", data={
            "amount": "50", "date": "2026-12-20", "category": food_id, "description": "Future snack"
        })
        self.assertIn(b"cannot be in the future", future.data)
        self.assertEqual(len(db.expenses), 0)

        zero_amt = self.client.post("/expenses/save", data={
            "amount": "0", "date": "2026-12-10", "category": food_id
        })
        self.assertIn(b"Amount", zero_amt.data)

        self.client.post("/expenses/save", data={
            "amount": "35.50", "date": "2026-12-10", "category": food_id, "description": "Campus Lunch"
        })
        self.client.post("/expenses/save", data={
            "amount": "15.00", "date": "2026-12-09", "category": transport_id, "description": "Metro Ticket"
        })
        filtered = self.client.get("/expenses?category=" + transport_id).data
        self.assertIn(b"Metro Ticket", filtered)
        self.assertNotIn(b"Campus Lunch", filtered)

    def testBudgetDatesAndThresholdRules(self):
        bad_amounts = ["0", "-1", "1e3", "10.000", "NaN", "Infinity"]
        for value in bad_amounts:
            self.assertIsNone(parse_amount(value))
        self.assertEqual(parse_amount("10.25"), Decimal("10.25"))

        bad_thresholds = ["0", "101", "80.5", "-1"]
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
            budget = Budget(1, 1, "Metro Budget", Decimal("100"), row[1], row[0])
            self.assertEqual(budget.end_date, row[2])
            self.assertFalse(budget.validate())

        self.assertTrue(Budget(1, 1, "Metro", Decimal("-1"), PeriodType.WEEKLY, "2026-12-01").validate())
        self.assertTrue(Budget(1, 1, "Metro", Decimal("1"), PeriodType.CUSTOM, "2026-12-10", "2026-12-01").validate())

    def testBudgetAlertsAndExpenseRemoval(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        food_id = str(db.categories[0].category_id)

        self.client.post("/budgets/save", data={
            "budget_id": "0", "name": "Campus Meals", "amount": "1000.00",
            "period_type": PeriodType.MONTHLY, "start_date": "2026-12-01",
            "category": food_id, "threshold": "80"
        })
        budget = db.budgets[0]

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "795.00", "date": "2026-12-10",
            "category": food_id, "description": "Month groceries"
        })
        self.assertEqual(BudgetCalculator().percent_used(budget, db.expenses), 80)
        self.assertEqual(len(db.notifications), 0)

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "5.00", "date": "2026-12-10",
            "category": food_id, "description": "Tea"
        })
        self.assertEqual(len(db.notifications), 1)
        self.assertIsInstance(db.notifications[0], ThresholdAlert)

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "200.01", "date": "2026-12-10",
            "category": food_id, "description": "Dinner with friends"
        })
        self.assertEqual(len(db.notifications), 2)
        self.assertIsInstance(db.notifications[1], BudgetExceededAlert)
        self.assertEqual(budget.status, BudgetStatus.OVERSPENT)

        first_id = db.expenses[0].expense_id
        self.client.post("/expenses/" + str(first_id) + "/delete")
        self.assertEqual(budget.status, BudgetStatus.NORMAL)
        self.assertEqual(len(db.notifications), 0)

    def testBudgetOverlapEditAndAutoClose(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        cat_id = str(db.categories[1].category_id)

        form = {
            "budget_id": "0", "name": "Metro & Bus", "amount": "100", "period_type": "Custom",
            "start_date": "2026-12-01", "end_date": "2026-12-10", "category": cat_id, "threshold": "80"
        }
        self.assertEqual(self.client.post("/budgets/save", data=form).status_code, 302)
        budget_id = db.budgets[0].budget_id

        overlap_form = form.copy()
        overlap_form["name"] = "Extra Transport"
        overlap_res = self.client.post("/budgets/save", data=overlap_form)
        self.assertIn(b"Overlaps with budget", overlap_res.data)
        self.assertEqual(len(db.budgets), 1)

        self.client.post("/expenses/save", data={"amount": "90", "date": "2026-12-10", "category": cat_id})
        note = db.notifications[0]
        self.client.post("/notifications/" + str(note.notification_id) + "/dismiss")

        edit_form = form.copy()
        edit_form["budget_id"] = str(budget_id)
        edit_form["name"] = "December Transport"
        edit_form["amount"] = "105"
        self.client.post("/budgets/save", data=edit_form)
        self.assertEqual(note.budget_name, "December Transport")
        self.assertEqual(note.amount_remaining, Decimal("15"))
        self.assertTrue(note.dismissed)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(days=1)
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        self.client.get("/budgets")
        self.assertEqual(db.budgets[0].status, BudgetStatus.CLOSED)

        reopen_form = edit_form.copy()
        reopen_form["name"] = "Try Edit Closed"
        self.client.post("/budgets/save", data=reopen_form)
        self.assertEqual(db.budgets[0].name, "December Transport")

        self.client.post("/budgets/" + str(budget_id) + "/delete")
        self.assertEqual(len(db.budgets), 0)

    def testGoalProgressAndCompletionToggle(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        self.client.post("/goals/save", data={"item_id": "0", "title": "Save for New Laptop"})
        goal = db.goals[0]

        bad = self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "105"}, follow_redirects=True)
        self.assertIn(b"whole number from 0 to 100", bad.data)
        self.assertEqual(goal.get_progress(), 0)

        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "100"})
        self.assertEqual(goal.get_status(), GoalStatus.COMPLETED)

        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "80"})
        self.assertEqual(goal.get_status(), GoalStatus.ACTIVE)

    def testEventRemindersAndDismissal(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        past = self.client.post("/events/save", data={
            "item_id": "0", "title": "Old Seminar", "event_date": "2026-12-01",
            "event_time": "09:00", "event_type": "Personal"
        })
        self.assertIn(b"cannot be in the past", past.data)

        res = self.client.post("/events/save", data={
            "item_id": "0", "title": "OS Lab Exam", "event_date": "2026-12-10", "event_time": "10:05",
            "event_type": "Personal", "reminders": ["1 day before", "At event time"]
        }, follow_redirects=True)
        self.assertIn(b"already passed", res.data)
        self.assertEqual(len(db.events[0].reminders), 1)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=5)
        self.client.get("/notifications")
        self.assertIsInstance(db.notifications[0], EventReminderNotification)

        note_id = str(db.notifications[0].notification_id)
        self.client.post("/notifications/" + note_id + "/dismiss")
        self.assertTrue(db.notifications[0].dismissed)

    def testDashboardWindowAndSummaryFilters(self):
        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        cat_id = str(db.categories[0].category_id)

        self.assertIn(b"Nothing to show.", self.client.get("/dashboard").data)
        for day in range(11, 17):
            self.client.post("/appointments/save", data={
                "title": "Lecture " + str(day), "date": "2026-12-" + str(day),
                "start_time": "10:00", "end_time": "11:00"
            })
            self.client.post("/events/save", data={
                "title": "Study Group " + str(day), "event_date": "2026-12-" + str(day),
                "event_time": "10:00", "event_type": "Personal"
            })

        self.client.post("/tasks/save", data={"title": "Solve Sheet 4", "due_date": "2026-12-18", "priority": Priority.MEDIUM})
        self.client.post("/tasks/save", data={"title": "Solve Sheet 1", "due_date": "2026-12-18", "priority": Priority.LOW})
        self.client.post("/tasks/" + str(db.tasks[-1].item_id) + "/status", data={"status": TaskStatus.COMPLETED})
        self.client.post("/goals/save", data={"title": "Finish Course Slides"})
        self.client.post("/goals/save", data={"title": "Install Flask"})
        self.client.post("/goals/" + str(db.goals[-1].item_id) + "/progress", data={"progress": "100"})
        self.client.post("/budgets/save", data={"name": "Next Week Allowance", "amount": "250", "period_type": "Weekly", "start_date": "2026-12-20"})

        page = self.client.get("/dashboard").data
        expected_shown = [b"Lecture 11", b"Lecture 15", b"Study Group 11", b"Study Group 15", b"Finish Course Slides", b"Solve Sheet 4"]
        for text in expected_shown:
            self.assertIn(text, page)
        expected_hidden = [b"Lecture 16", b"Study Group 16", b"Install Flask", b"Solve Sheet 1", b"Next Week Allowance", b'http-equiv="refresh"']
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
            summary_page = self.client.get("/summaries?" + pair[0]).data
            self.assertIn(pair[1], summary_page)
            self.assertNotIn(b"Total Expenses:", summary_page)

    def testPolymorphismAbstractionsAndPersistence(self):
        db = self.app.config["DATABASE"]
        self.assertIsInstance(db, StorageInterface)
        with self.assertRaises(TypeError):
            StorageInterface()
        with self.assertRaises(TypeError):
            PlannerItem(1, 1, "Base")
        with self.assertRaises(TypeError):
            Notification(1, 1, "2026-12-10 10:00:00")

        mem_store = MemoryDatabase()
        self.assertIsInstance(mem_store, StorageInterface)
        mem_app = create_app(mem_store)
        mem_app.config["TESTING"] = True
        mem_app.config["TEST_NOW"] = self.start_time
        mem_client = mem_app.test_client()
        self.registerAccount(mem_client, "Mariam Adel", "mariam@cu.edu.eg", "Mariam2026A")
        self.signInAccount(mem_client, "mariam@cu.edu.eg", "Mariam2026A")
        mem_client.post("/goals/save", data={"item_id": "0", "title": "Revise Ch7 SOLID"})
        self.assertEqual(len(mem_store.goals), 1)

        self.registerAccount(self.client, "Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount(self.client, "nour@cu.edu.eg", "Nour2026Pass")
        pages = ["/dashboard", "/profile", "/appointments", "/tasks", "/goals",
                 "/events", "/budgets", "/expenses", "/summaries", "/notifications"]
        for url in pages:
            self.assertEqual(self.client.get(url).status_code, 200)

        reloaded = Database(self.db_file)
        self.assertEqual(len(reloaded.users), 1)


if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest
from datetime import datetime, timedelta

from app import create_app
from models.budget import BudgetStatus, PeriodType
from models.database import Database
from models.notification import ThresholdAlert
from models.planner_base import GoalStatus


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

    def registerAccount(self, full_name, email, password):
        return self.client.post("/register", data={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirmation": password,
        }, follow_redirects=True)

    def signInAccount(self, email, password):
        return self.client.post("/login", data={
            "email": email,
            "password": password,
        }, follow_redirects=True)

    def testLoginAndAccountLockout(self):
        res = self.registerAccount("Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Account created successfully", res.data)

        for step in range(5):
            locked_msg = self.signInAccount("nour@cu.edu.eg", "BadPass99")
        self.assertIn(b"15 minute(s)", locked_msg.data)

        self.app.config["TEST_NOW"] = self.start_time + timedelta(minutes=15)
        ok_res = self.signInAccount("nour@cu.edu.eg", "Nour2026Pass")
        self.assertIn(b"Welcome, Nour Hassan", ok_res.data)

    def testAppointmentOverlapAlert(self):
        self.registerAccount("Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount("nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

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

    def testBudgetThresholdAlert(self):
        self.registerAccount("Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount("nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]
        food_id = str(db.categories[0].category_id)

        self.client.post("/budgets/save", data={
            "budget_id": "0", "name": "Campus Meals", "amount": "1000.00",
            "period_type": PeriodType.MONTHLY, "start_date": "2026-12-01",
            "category": food_id, "threshold": "80"
        })
        budget = db.budgets[0]

        self.client.post("/expenses/save", data={
            "expense_id": "0", "amount": "800.00", "date": "2026-12-10",
            "category": food_id, "description": "Groceries"
        })
        self.assertEqual(len(db.notifications), 1)
        self.assertIsInstance(db.notifications[0], ThresholdAlert)
        self.assertEqual(budget.status, BudgetStatus.THRESHOLD_REACHED)

        expense_id = db.expenses[0].expense_id
        self.client.post("/expenses/" + str(expense_id) + "/delete")
        self.assertEqual(budget.status, BudgetStatus.NORMAL)
        self.assertEqual(len(db.notifications), 0)

    def testGoalProgressAndCompletion(self):
        self.registerAccount("Nour Hassan", "nour@cu.edu.eg", "Nour2026Pass")
        self.signInAccount("nour@cu.edu.eg", "Nour2026Pass")
        db = self.app.config["DATABASE"]

        self.client.post("/goals/save", data={"item_id": "0", "title": "Save for New Laptop"})
        goal = db.goals[0]
        self.assertEqual(goal.get_progress(), 0)
        self.assertEqual(goal.get_status(), GoalStatus.ACTIVE)

        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "100"})
        self.assertEqual(goal.get_status(), GoalStatus.COMPLETED)

        self.client.post("/goals/" + str(goal.item_id) + "/progress", data={"progress": "80"})
        self.assertEqual(goal.get_status(), GoalStatus.ACTIVE)


if __name__ == "__main__":
    unittest.main()

# Personal Assistant Application (Phase 3 Prototype)

A clean, compact, beginner-friendly **Python + Flask** web application implementing our Phase 1 & Phase 2 SRS and all **12 Phase 2 UML Diagrams** (`all_12_diagrams.puml`), refined with **Chapter 6 (MVC Architecture)** and **Chapter 7 (Subsystem Cohesion & SOLID Principles)**.

---

## 1. Quick Start

```bash
pip install -r requirements.txt
python app.py
```
Open in your browser: **http://127.0.0.1:5000**

## 2. Run Automated Acceptance Tests (Bonus +10 pts)

```bash
python -m unittest discover -s tests -v
```

---

## 3. Compact MVC Folder Structure

```text
personal_assistant/
├── app.py                         # Flask entry point, DIP injection, System Clock & session check
├── models/                        # M — MODEL (5 cohesive modules implementing all 18 classes + 7 enums)
│   ├── user.py                    # User (salted PBKDF2 hash, 15m lockout) & Session (30m timeout)
│   ├── planner.py                 # PlannerItem(ABC), Appointment, Task, Goal, Event, Reminder,
│   │                              # ConflictChecker, ReminderScheduler + Enums
│   ├── finance.py                 # Category, Budget, Expense, BudgetCalculator (Decimal C4) + Enums
│   ├── notification.py            # Notification(ABC) + 3 alert/reminder subclasses (Polymorphism)
│   └── database.py                # StorageInterface(ABC) [DIP] & Database (JSON + user isolation)
├── controllers/                   # C — CONTROLLER (4 cohesive Flask Blueprints)
│   ├── auth_controller.py         # Register, Log In, Log Out, Profile, Change Password (FR1, FR2)
│   ├── planner_controller.py      # Appointments, Tasks, Goals, Events (FR3, FR4, FR7, FR8)
│   ├── finance_controller.py      # Budgets, Categories, Expenses (FR5, FR6)
│   └── dashboard_controller.py    # Dashboard, Filtered Summaries, Notifications (FR9, FR10)
├── templates/                     # V — VIEW (13 simple HTML pages)
├── static/style.css               # Soft light pastel CSS (light blue, green, purple, pink)
├── tests/test_acceptance.py       # 6 automated acceptance test suites (Section 10)
└── docs/                          # Refined Phase 3 UML, HTML Presentation & Arabic TA Guide
```

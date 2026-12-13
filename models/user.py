# User and Session classes (FR1, FR2 — Sequence Diagram 1 & Activity Diagram 1).

import hashlib
import math
import os
import re
import uuid
from datetime import datetime, timedelta

DT_FMT = "%Y-%m-%d %H:%M:%S"
CURRENCIES = ["EGP", "USD", "EUR", "SAR", "AED", "GBP"]


def is_valid_date(text):
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def is_valid_time(text):
    try:
        datetime.strptime(text, "%H:%M")
        return True
    except ValueError:
        return False


def check_password_rules(password):
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if not any(c.isupper() for c in password):
        problems.append("at least one uppercase letter")
    if not any(c.islower() for c in password):
        problems.append("at least one lowercase letter")
    if not any(c.isdigit() for c in password):
        problems.append("at least one digit")
    return problems


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000).hex()


class User:
    def __init__(self, user_id, full_name, email, password_hash="", salt="",
                 phone="", date_of_birth="", currency="EGP",
                 failed_attempts=0, locked_until=""):
        self.user_id = user_id
        self.full_name = full_name.strip()
        self.email = email.strip().lower()
        self.phone = phone.strip()
        self.date_of_birth = date_of_birth.strip()
        self.currency = currency
        # Private fields (Encapsulation)
        self.__password_hash = password_hash
        self.__salt = salt
        self.__failed_attempts = failed_attempts
        self.__locked_until = locked_until

    def register(self, full_name, email, password, confirmation):
        errors = []
        if full_name.strip() == "":
            errors.append("Full name is required.")
        if email.strip() == "":
            errors.append("Email address is required.")
        if password == "":
            errors.append("Password is required.")
        if confirmation == "":
            errors.append("Password confirmation is required.")
        if errors:
            return errors
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()):
            errors.append("Invalid email format.")
        problems = check_password_rules(password)
        if problems:
            errors.append("Password needs: " + ", ".join(problems) + ".")
        if password != confirmation:
            errors.append("Password confirmation does not match.")
        if not errors:
            self.full_name = full_name.strip()
            self.email = email.strip().lower()
            self.__salt = os.urandom(16).hex()
            self.__password_hash = hash_password(password, self.__salt)
        return errors

    def verify_password(self, password):
        return hash_password(password, self.__salt) == self.__password_hash

    def get_password_hash(self):
        return self.__password_hash

    def get_failed_attempts(self):
        return self.__failed_attempts

    def is_locked(self, now):
        if self.__locked_until == "":
            return False
        return now < datetime.strptime(self.__locked_until, DT_FMT)

    def remaining_lock_minutes(self, now):
        if not self.is_locked(now):
            return 0
        secs = (datetime.strptime(self.__locked_until, DT_FMT) - now).total_seconds()
        return math.ceil(secs / 60)

    def record_failed_attempt(self):
        self.__failed_attempts += 1

    def lock(self, now):
        self.__locked_until = (now + timedelta(minutes=15)).strftime(DT_FMT)
        self.__failed_attempts = 0

    def reset_failed_attempts(self):
        self.__failed_attempts = 0

    def update_profile(self, name, phone, dob, currency, today):
        errors = []
        name, phone, dob = name.strip(), phone.strip(), dob.strip()
        if len(name) < 2 or len(name) > 50:
            errors.append("Full name must be 2 to 50 characters.")
        if phone != "" and (not phone.isdigit() or len(phone) < 7 or len(phone) > 15):
            errors.append("Phone must be 7 to 15 digits.")
        if dob != "" and (not is_valid_date(dob) or dob >= today):
            errors.append("Date of birth must be in the past.")
        if currency not in CURRENCIES:
            errors.append("Invalid currency.")
        if not errors:
            self.full_name, self.phone, self.date_of_birth, self.currency = name, phone, dob, currency
        return errors

    def change_password(self, current, new_password, confirmation):
        if not self.verify_password(current):
            return ["Current password is wrong."]
        errors = []
        problems = check_password_rules(new_password)
        if problems:
            errors.append("New password needs: " + ", ".join(problems) + ".")
        if new_password == current:
            errors.append("New password must differ from current password.")
        if new_password != confirmation:
            errors.append("Password confirmation does not match.")
        if not errors:
            self.__salt = os.urandom(16).hex()
            self.__password_hash = hash_password(new_password, self.__salt)
        return errors

    def to_dict(self):
        return {
            "user_id": self.user_id, "full_name": self.full_name, "email": self.email,
            "password_hash": self.__password_hash, "salt": self.__salt,
            "phone": self.phone, "date_of_birth": self.date_of_birth, "currency": self.currency,
            "failed_attempts": self.__failed_attempts, "locked_until": self.__locked_until,
        }

    @staticmethod
    def from_dict(d):
        return User(d["user_id"], d["full_name"], d["email"], d["password_hash"], d["salt"],
                    d["phone"], d["date_of_birth"], d["currency"], d["failed_attempts"], d["locked_until"])


class Session:
    def __init__(self, session_id, user_id, started_at, last_activity_at, active=True):
        self.session_id = session_id
        self.user_id = user_id
        self.started_at = started_at
        self.last_activity_at = last_activity_at
        self.active = active

    @staticmethod
    def start(user, now):
        t = now.strftime(DT_FMT)
        return Session(uuid.uuid4().hex, user.user_id, t, t, True)

    def touch(self, now):
        self.last_activity_at = now.strftime(DT_FMT)

    def is_expired(self, now):
        if not self.active:
            return True
        last = datetime.strptime(self.last_activity_at, DT_FMT)
        return (now - last) >= timedelta(minutes=30)

    def end(self):
        self.active = False

    def to_dict(self):
        return {"session_id": self.session_id, "user_id": self.user_id,
                "started_at": self.started_at, "last_activity_at": self.last_activity_at,
                "active": self.active}

    @staticmethod
    def from_dict(d):
        return Session(d["session_id"], d["user_id"], d["started_at"],
                       d["last_activity_at"], d.get("active", True))

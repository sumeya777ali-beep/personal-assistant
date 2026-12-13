import hashlib
import uuid
from datetime import datetime, timedelta

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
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


def is_valid_email(text):
    if " " in text or "@" not in text:
        return False
    parts = text.split("@")
    if len(parts) != 2:
        return False
    left = parts[0]
    right = parts[1]
    if left == "" or "." not in right:
        return False
    domain_parts = right.split(".")
    for part in domain_parts:
        if part == "":
            return False
    return True


def check_password_rules(password):
    problems = []
    has_upper = False
    has_lower = False
    has_digit = False

    for ch in password:
        if ch.isupper():
            has_upper = True
        if ch.islower():
            has_lower = True
        if ch.isdigit():
            has_digit = True

    if len(password) < 8:
        problems.append("at least 8 characters")
    if not has_upper:
        problems.append("at least one uppercase letter")
    if not has_lower:
        problems.append("at least one lowercase letter")
    if not has_digit:
        problems.append("at least one digit")
    return problems


def hash_password(password, salt):
    combined = salt + password
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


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

        if email.strip() != "" and not is_valid_email(email.strip()):
            errors.append("Invalid email format.")
        if password != "":
            problems = check_password_rules(password)
            if len(problems) > 0:
                errors.append("Password needs: " + ", ".join(problems) + ".")
        if password != "" and confirmation != "" and password != confirmation:
            errors.append("Password confirmation does not match.")

        if len(errors) == 0:
            self.full_name = full_name.strip()
            self.email = email.strip().lower()
            self.__salt = uuid.uuid4().hex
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
        end_time = datetime.strptime(self.__locked_until, TIME_FORMAT)
        return now < end_time

    def remaining_lock_minutes(self, now):
        if not self.is_locked(now):
            return 0
        end_time = datetime.strptime(self.__locked_until, TIME_FORMAT)
        seconds = (end_time - now).total_seconds()
        minutes = int(seconds // 60)
        if seconds > minutes * 60:
            minutes = minutes + 1
        return minutes

    def record_failed_attempt(self):
        self.__failed_attempts = self.__failed_attempts + 1

    def lock(self, now):
        unlock_time = now + timedelta(minutes=15)
        self.__locked_until = unlock_time.strftime(TIME_FORMAT)
        self.__failed_attempts = 0

    def reset_failed_attempts(self):
        self.__failed_attempts = 0

    def update_profile(self, name, phone, dob, currency, today):
        errors = []
        name = name.strip()
        phone = phone.strip()
        dob = dob.strip()

        if len(name) < 2 or len(name) > 50:
            errors.append("Full name must be 2 to 50 characters.")
        if phone != "":
            if not phone.isdigit() or len(phone) < 7 or len(phone) > 15:
                errors.append("Phone must be 7 to 15 digits.")
        if dob != "":
            if not is_valid_date(dob) or dob >= today:
                errors.append("Date of birth must be in the past.")
        if currency not in CURRENCIES:
            errors.append("Invalid currency.")

        if len(errors) == 0:
            self.full_name = name
            self.phone = phone
            self.date_of_birth = dob
            self.currency = currency
        return errors

    def change_password(self, current, new_password, confirmation):
        if not self.verify_password(current):
            return ["Current password is wrong."]

        errors = []
        problems = check_password_rules(new_password)
        if len(problems) > 0:
            errors.append("New password needs: " + ", ".join(problems) + ".")
        if new_password == current:
            errors.append("New password must differ from current password.")
        if new_password != confirmation:
            errors.append("Password confirmation does not match.")

        if len(errors) == 0:
            self.__salt = uuid.uuid4().hex
            self.__password_hash = hash_password(new_password, self.__salt)
        return errors

    def to_dict(self):
        return {
            "user_id": self.user_id,
            "full_name": self.full_name,
            "email": self.email,
            "password_hash": self.__password_hash,
            "salt": self.__salt,
            "phone": self.phone,
            "date_of_birth": self.date_of_birth,
            "currency": self.currency,
            "failed_attempts": self.__failed_attempts,
            "locked_until": self.__locked_until,
        }

    @staticmethod
    def from_dict(data):
        return User(
            data["user_id"],
            data["full_name"],
            data["email"],
            data["password_hash"],
            data["salt"],
            data["phone"],
            data["date_of_birth"],
            data["currency"],
            data["failed_attempts"],
            data["locked_until"],
        )


class Session:
    def __init__(self, session_id, user_id, started_at, last_activity_at, active=True):
        self.session_id = session_id
        self.user_id = user_id
        self.started_at = started_at
        self.last_activity_at = last_activity_at
        self.active = active

    @staticmethod
    def start(user, now):
        time_text = now.strftime(TIME_FORMAT)
        new_id = uuid.uuid4().hex
        return Session(new_id, user.user_id, time_text, time_text, True)

    def touch(self, now):
        self.last_activity_at = now.strftime(TIME_FORMAT)

    def is_expired(self, now):
        if not self.active:
            return True
        last_time = datetime.strptime(self.last_activity_at, TIME_FORMAT)
        return (now - last_time) >= timedelta(minutes=30)

    def end(self):
        self.active = False

    def to_dict(self):
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "started_at": self.started_at,
            "last_activity_at": self.last_activity_at,
            "active": self.active,
        }

    @staticmethod
    def from_dict(data):
        active_val = True
        if "active" in data:
            active_val = data["active"]
        return Session(
            data["session_id"],
            data["user_id"],
            data["started_at"],
            data["last_activity_at"],
            active_val,
        )

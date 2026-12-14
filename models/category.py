DEFAULT_CATEGORIES = [
    "Food and Groceries",
    "Transport",
    "Rent and Utilities",
    "Education",
    "Entertainment",
    "Health",
    "Shopping",
    "Other",
]


class Category:
    def __init__(self, category_id, user_id, name, is_default=False):
        self.category_id = category_id
        self.user_id = user_id
        self.name = name.strip()
        self.is_default = is_default

    def rename(self, new_name):
        cleaned = new_name.strip()
        if self.is_default or cleaned == "":
            return False
        self.name = cleaned
        return True

    def has_expenses(self, expenses):
        for item in expenses:
            if item.category_id == self.category_id:
                return True
        return False

    def to_dict(self):
        return {
            "category_id": self.category_id,
            "user_id": self.user_id,
            "name": self.name,
            "is_default": self.is_default,
        }

    @staticmethod
    def from_dict(record):
        return Category(record["category_id"], record["user_id"], record["name"], record["is_default"])

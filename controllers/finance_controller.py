# FinanceController: Budgets, Categories & Expenses (FR5, FR6 — Sequence 3, Activity 3, State 2).

from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import (budget_info, current_user, get_db, get_now, period_dates,
                         refresh_budgets, remove_budget_alerts, to_int, today_str)
from models.finance import (Budget, BudgetCalculator, BudgetStatus, Category,
                            Expense, PeriodType, parse_amount, parse_threshold)
from models.notification import BudgetExceededAlert, ThresholdAlert, format_money

finance_bp = Blueprint("finance", __name__)


# ==================== Budgets & Categories (FR5.1–FR5.3, FR5.11, FR6) ====================

def render_budgets_page(form_budget=None, errors=None, amount_text=None, threshold_text=None):
    user, db = current_user(), get_db()
    expenses = db.user_items(db.expenses, user.user_id)
    infos = [budget_info(db, b, expenses) for b in db.user_items(db.budgets, user.user_id)]
    if form_budget is None:
        form_budget = Budget(0, user.user_id, "", None, PeriodType.MONTHLY, today_str())
    if amount_text is None:
        amount_text = "" if form_budget.amount is None else str(form_budget.amount)
    if threshold_text is None:
        threshold_text = "" if form_budget.threshold_percent is None else str(form_budget.threshold_percent)
    return render_template("budgets.html", budget_infos=infos, budget=form_budget,
                           amount_text=amount_text, threshold_text=threshold_text,
                           period_types=PeriodType.ALL, categories=db.user_categories(user.user_id),
                           today=today_str(), errors=errors or [])


@finance_bp.route("/budgets")
def list_budgets():
    user, db = current_user(), get_db()
    edit_text = request.args.get("edit", "")
    edit_id = next((b.budget_id for b in db.budgets if str(b.budget_id) == edit_text), None)
    if edit_text and edit_id is None:
        abort(403)
    target = None
    if edit_id:
        target = db.find_owned(db.budgets, "budget_id", edit_id, user.user_id)
        if target is None:
            abort(403)
        if not target.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
    return render_budgets_page(target)


@finance_bp.route("/budgets/save", methods=["POST"])
def save_budget():
    user, db = current_user(), get_db()
    bid_text = request.form.get("budget_id", "0")
    bid = 0 if bid_text == "0" else next((b.budget_id for b in db.budgets
                                          if str(b.budget_id) == bid_text), None)
    if bid is None:
        abort(403)
    old, status = None, BudgetStatus.NORMAL
    if bid > 0:
        old = db.find_owned(db.budgets, "budget_id", bid, user.user_id)
        if old is None:
            abort(403)
        if not old.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
        status = old.status

    cat_val = request.form.get("category", "all")
    cid = next((c.category_id for c in db.user_categories(user.user_id)
                if str(c.category_id) == cat_val), None)
    b = Budget(bid, user.user_id, request.form.get("name", ""),
               parse_amount(request.form.get("amount", "")),
               request.form.get("period_type", ""), request.form.get("start_date", ""),
               request.form.get("end_date", ""), cid,
               parse_threshold(request.form.get("threshold", "")), status)
    errors = b.validate()
    if cat_val != "all" and db.find_category(cid, user.user_id) is None:
        errors.append("Please choose a valid category.")
    if not errors:
        for other in db.user_items(db.budgets, user.user_id):
            if b.overlaps(other):
                errors.append(f"Overlaps with budget '{other.name}' ({other.start_date} to {other.end_date}).")

    if errors:
        return render_budgets_page(b, errors, request.form.get("amount", ""), request.form.get("threshold", ""))

    b.close_if_ended(today_str())
    if old is None:
        b.budget_id = db.next_id()
        db.budgets.append(b)
    else:
        db.budgets[db.budgets.index(old)] = b

    alerts = refresh_budgets(db, user.user_id, get_now())
    # Refresh existing alert details after budget edits without resetting dismissal.
    if old is not None and b.is_open():
        spent = BudgetCalculator().total_expenses(b, db.user_items(db.expenses, user.user_id))
        for note in db.notifications:
            if not isinstance(note, (ThresholdAlert, BudgetExceededAlert)) or note.budget_id != b.budget_id:
                continue
            note.budget_name = b.name
            if isinstance(note, ThresholdAlert):
                note.amount_spent = spent
                note.amount_remaining = b.amount - spent
                note.threshold_percent = b.threshold_percent
            else:
                note.amount_exceeded = spent - b.amount
        db.save()
    flash("Budget saved.", "success")
    for a in alerts:
        flash(a.build_message(), "notification")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/budgets/<int:budget_id>/delete", methods=["POST"])
def delete_budget(budget_id):
    user, db = current_user(), get_db()
    b = db.find_owned(db.budgets, "budget_id", budget_id, user.user_id)
    if b is None:
        abort(403)
    remove_budget_alerts(db, budget_id, ThresholdAlert)
    remove_budget_alerts(db, budget_id, BudgetExceededAlert)
    db.budgets.remove(b)
    db.save()
    flash("Budget deleted (expenses kept).", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/add", methods=["POST"])
def add_category():
    user, db = current_user(), get_db()
    name = request.form.get("name", "").strip()
    if name == "":
        flash("Category name is required.", "error")
    elif any(c.name.casefold() == name.casefold() for c in db.user_categories(user.user_id)):
        flash("Category already exists.", "error")
    else:
        db.categories.append(Category(db.next_id(), user.user_id, name, False))
        db.save()
        flash("Category added.", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/rename", methods=["POST"])
def rename_category(category_id):
    user, db = current_user(), get_db()
    cat = db.find_category(category_id, user.user_id)
    if cat is None or cat.is_default:
        abort(403)
    new_name = request.form.get("name", "").strip()
    if any(c.category_id != category_id and c.name.casefold() == new_name.casefold()
           for c in db.user_categories(user.user_id)):
        flash("Category name already exists.", "error")
    elif cat.rename(new_name):
        db.save()
        flash("Category renamed.", "success")
    else:
        flash("Enter a valid name.", "error")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/delete", methods=["POST"])
def delete_category(category_id):
    user, db = current_user(), get_db()
    cat = db.find_category(category_id, user.user_id)
    if cat is None or cat.is_default:
        abort(403)
    if cat.has_expenses(db.user_items(db.expenses, user.user_id)):
        flash("Reassign expenses in this category before deleting it.", "error")
    elif any(b.category_id == category_id for b in db.user_items(db.budgets, user.user_id)):
        flash("This category is used by a budget. Edit or delete that budget first.", "error")
    else:
        db.categories.remove(cat)
        db.save()
        flash("Category deleted.", "success")
    return redirect(url_for("finance.list_budgets"))


# ==================== Expenses (FR5.4–FR5.10, FR6) ====================

def render_expenses_page(form_exp=None, errors=None, amount_text=None):
    user, db = current_user(), get_db()
    period = request.args.get("period", "all")
    cat_filter = request.args.get("category", "all")
    st, et = request.args.get("start_date", ""), request.args.get("end_date", "")
    sd, ed, f_err = period_dates(period, st, et, get_now().date())
    cid = None if cat_filter == "all" else to_int(cat_filter)

    exps = sorted(db.user_items(db.expenses, user.user_id), key=lambda e: (e.date, e.expense_id), reverse=True)
    rows, total = [], Decimal("0.00")
    for e in exps:
        if not f_err and sd and ed and not (sd <= e.date <= ed):
            continue
        if cid is not None and e.category_id != cid:
            continue
        rows.append({"expense": e, "category_name": db.category_name(e.category_id)})
        total += e.amount

    if form_exp is None:
        form_exp = Expense(0, user.user_id, None, today_str(), None, "")
    if amount_text is None:
        amount_text = "" if form_exp.amount is None else str(form_exp.amount)
    return render_template("expenses.html", rows=rows, total=total, expense=form_exp,
                           amount_text=amount_text, categories=db.user_categories(user.user_id),
                           period=period, category_filter=cat_filter, start_date=st, end_date=et,
                           filter_error=f_err, errors=errors or [])


@finance_bp.route("/expenses")
def list_expenses():
    user, db = current_user(), get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id:
        target = db.find_owned(db.expenses, "expense_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_expenses_page(target)


@finance_bp.route("/expenses/save", methods=["POST"])
def save_expense():
    user, db = current_user(), get_db()
    eid = to_int(request.form.get("expense_id", "0")) or 0
    old = None
    if eid > 0:
        old = db.find_owned(db.expenses, "expense_id", eid, user.user_id)
        if old is None:
            abort(403)

    exp = Expense(eid, user.user_id, parse_amount(request.form.get("amount", "")),
                  request.form.get("date", ""), to_int(request.form.get("category", "")),
                  request.form.get("description", ""))
    errors = exp.validate(today_str())
    if exp.category_id is not None and db.find_category(exp.category_id, user.user_id) is None:
        errors.append("Category: please choose a valid category.")
    if errors:
        return render_expenses_page(exp, errors, request.form.get("amount", ""))

    if old is None:
        exp.expense_id = db.next_id()
        db.expenses.append(exp)
    else:
        db.expenses[db.expenses.index(old)] = exp

    alerts = refresh_budgets(db, user.user_id, get_now())
    flash("Expense saved.", "success")
    flash_budget_summaries(db, user, exp)
    for a in alerts:
        flash(a.build_message(), "notification")
    return redirect(url_for("finance.list_expenses"))


def flash_budget_summaries(db, user, expense):
    """Show 'remaining' and '% used' for every budget that this expense belongs to."""
    calc = BudgetCalculator()
    user_expenses = db.user_items(db.expenses, user.user_id)
    for b in db.user_items(db.budgets, user.user_id):
        if b.matches(expense):
            remaining = format_money(calc.remaining(b, user_expenses))
            used = calc.percent_used(b, user_expenses)
            flash(f"Budget '{b.name}': remaining {remaining} {user.currency} ({used}% used).", "info")


@finance_bp.route("/expenses/<int:expense_id>/delete", methods=["POST"])
def delete_expense(expense_id):
    user, db = current_user(), get_db()
    exp = db.find_owned(db.expenses, "expense_id", expense_id, user.user_id)
    if exp is None:
        abort(403)
    db.expenses.remove(exp)
    refresh_budgets(db, user.user_id, get_now())
    flash("Expense deleted.", "success")
    return redirect(url_for("finance.list_expenses"))

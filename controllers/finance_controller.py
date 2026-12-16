from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import (budget_info, current_user, get_db, get_now, period_dates,
                         refresh_budgets, remove_budget_alerts, to_int, today_str)
from models.finance import (Budget, BudgetCalculator, BudgetStatus, Category,
                            Expense, PeriodType, parse_amount, parse_threshold)
from models.notification import BudgetExceededAlert, ThresholdAlert, format_money

finance_bp = Blueprint("finance", __name__)


def expense_sort_key(exp):
    return (exp.date, exp.expense_id)


def show_budgets_page(form_budget=None, errors=None, amount_text=None, threshold_text=None):
    user = current_user()
    db = get_db()
    expenses = db.user_items(db.expenses, user.user_id)
    infos = []
    for item in db.user_items(db.budgets, user.user_id):
        infos.append(budget_info(db, item, expenses))

    if form_budget is None:
        form_budget = Budget(0, user.user_id, "", None, PeriodType.MONTHLY, today_str())
    if amount_text is None:
        if form_budget.amount is None:
            amount_text = ""
        else:
            amount_text = str(form_budget.amount)
    if threshold_text is None:
        if form_budget.threshold_percent is None:
            threshold_text = ""
        else:
            threshold_text = str(form_budget.threshold_percent)
    if errors is None:
        errors = []

    return render_template(
        "budgets.html",
        budget_infos=infos,
        budget=form_budget,
        amount_text=amount_text,
        threshold_text=threshold_text,
        period_types=PeriodType.ALL,
        categories=db.user_categories(user.user_id),
        today=today_str(),
        errors=errors,
    )


@finance_bp.route("/budgets")
def list_budgets():
    user = current_user()
    db = get_db()
    edit_text = request.args.get("edit", "")
    edit_id = None
    for item in db.budgets:
        if str(item.budget_id) == edit_text:
            edit_id = item.budget_id
            break

    if edit_text != "" and edit_id is None:
        abort(403)

    target = None
    if edit_id is not None:
        target = db.find_owned(db.budgets, "budget_id", edit_id, user.user_id)
        if target is None:
            abort(403)
        if not target.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
    return show_budgets_page(target)


@finance_bp.route("/budgets/save", methods=["POST"])
def save_budget():
    user = current_user()
    db = get_db()
    id_text = request.form.get("budget_id", "0")
    budget_id = None
    if id_text == "0" or id_text == "":
        budget_id = 0
    else:
        for item in db.budgets:
            if str(item.budget_id) == id_text:
                budget_id = item.budget_id
                break

    if budget_id is None:
        abort(403)

    old_budget = None
    status = BudgetStatus.NORMAL
    if budget_id > 0:
        old_budget = db.find_owned(db.budgets, "budget_id", budget_id, user.user_id)
        if old_budget is None:
            abort(403)
        if not old_budget.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
        status = old_budget.status

    cat_text = request.form.get("category", "all")
    cat_id = None
    for cat in db.user_categories(user.user_id):
        if str(cat.category_id) == cat_text:
            cat_id = cat.category_id
            break

    budget = Budget(
        budget_id,
        user.user_id,
        request.form.get("name", ""),
        parse_amount(request.form.get("amount", "")),
        request.form.get("period_type", ""),
        request.form.get("start_date", ""),
        request.form.get("end_date", ""),
        cat_id,
        parse_threshold(request.form.get("threshold", "")),
        status,
    )
    errors = budget.validate()
    if cat_text != "all" and db.find_category(cat_id, user.user_id) is None:
        errors.append("Please choose a valid category.")
    if len(errors) == 0:
        for other in db.user_items(db.budgets, user.user_id):
            if budget.overlaps(other):
                errors.append(
                    "Overlaps with budget '" + other.name + "' (" + other.start_date + " to " + other.end_date + ")."
                )

    if len(errors) > 0:
        return show_budgets_page(
            budget,
            errors,
            request.form.get("amount", ""),
            request.form.get("threshold", ""),
        )

    budget.close_if_ended(today_str())
    if old_budget is None:
        budget.budget_id = db.next_id()
        db.budgets.append(budget)
    else:
        pos = db.budgets.index(old_budget)
        db.budgets[pos] = budget

    alerts = refresh_budgets(db, user.user_id, get_now())
    if old_budget is not None and budget.is_open():
        calc = BudgetCalculator()
        spent = calc.total_expenses(budget, db.user_items(db.expenses, user.user_id))
        for note in db.notifications:
            is_budget_alert = isinstance(note, ThresholdAlert) or isinstance(note, BudgetExceededAlert)
            if not is_budget_alert or note.budget_id != budget.budget_id:
                continue
            note.budget_name = budget.name
            if isinstance(note, ThresholdAlert):
                note.amount_spent = spent
                note.amount_remaining = budget.amount - spent
                note.threshold_percent = budget.threshold_percent
            else:
                note.amount_exceeded = spent - budget.amount
        db.save()

    flash("Budget saved.", "success")
    for alert in alerts:
        flash(alert.build_message(), "notification")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/budgets/<int:budget_id>/delete", methods=["POST"])
def delete_budget(budget_id):
    user = current_user()
    db = get_db()
    budget = db.find_owned(db.budgets, "budget_id", budget_id, user.user_id)
    if budget is None:
        abort(403)
    remove_budget_alerts(db, budget_id, ThresholdAlert)
    remove_budget_alerts(db, budget_id, BudgetExceededAlert)
    db.budgets.remove(budget)
    db.save()
    flash("Budget deleted (expenses kept).", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/add", methods=["POST"])
def add_category():
    user = current_user()
    db = get_db()
    name = request.form.get("name", "").strip()
    if name == "":
        flash("Category name is required.", "error")
        return redirect(url_for("finance.list_budgets"))

    for cat in db.user_categories(user.user_id):
        if cat.name.lower() == name.lower():
            flash("Category already exists.", "error")
            return redirect(url_for("finance.list_budgets"))

    db.categories.append(Category(db.next_id(), user.user_id, name, False))
    db.save()
    flash("Category added.", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/rename", methods=["POST"])
def rename_category(category_id):
    user = current_user()
    db = get_db()
    cat = db.find_category(category_id, user.user_id)
    if cat is None or cat.is_default:
        abort(403)
    new_name = request.form.get("name", "").strip()
    for other in db.user_categories(user.user_id):
        if other.category_id != category_id and other.name.lower() == new_name.lower():
            flash("Category name already exists.", "error")
            return redirect(url_for("finance.list_budgets"))

    if cat.rename(new_name):
        db.save()
        flash("Category renamed.", "success")
    else:
        flash("Enter a valid name.", "error")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/delete", methods=["POST"])
def delete_category(category_id):
    user = current_user()
    db = get_db()
    cat = db.find_category(category_id, user.user_id)
    if cat is None or cat.is_default:
        abort(403)
    if cat.has_expenses(db.user_items(db.expenses, user.user_id)):
        flash("Reassign expenses in this category before deleting it.", "error")
        return redirect(url_for("finance.list_budgets"))

    for budget in db.user_items(db.budgets, user.user_id):
        if budget.category_id == category_id:
            flash("This category is used by a budget. Edit or delete that budget first.", "error")
            return redirect(url_for("finance.list_budgets"))

    db.categories.remove(cat)
    db.save()
    flash("Category deleted.", "success")
    return redirect(url_for("finance.list_budgets"))


def show_expenses_page(form_exp=None, errors=None, amount_text=None):
    user = current_user()
    db = get_db()
    period = request.args.get("period", "all")
    cat_filter = request.args.get("category", "all")
    start_text = request.args.get("start_date", "")
    end_text = request.args.get("end_date", "")
    start_date, end_date, filter_error = period_dates(period, start_text, end_text, get_now().date())

    cat_id = None
    if cat_filter != "all":
        cat_id = to_int(cat_filter)

    user_expenses = db.user_items(db.expenses, user.user_id)
    user_expenses.sort(key=expense_sort_key, reverse=True)

    rows = []
    total = Decimal("0.00")
    for exp in user_expenses:
        if filter_error == "" and start_date != "" and end_date != "":
            if exp.date < start_date or exp.date > end_date:
                continue
        if cat_id is not None and exp.category_id != cat_id:
            continue
        rows.append({"expense": exp, "category_name": db.category_name(exp.category_id)})
        total = total + exp.amount

    if form_exp is None:
        form_exp = Expense(0, user.user_id, None, today_str(), None, "")
    if amount_text is None:
        if form_exp.amount is None:
            amount_text = ""
        else:
            amount_text = str(form_exp.amount)
    if errors is None:
        errors = []

    return render_template(
        "expenses.html",
        rows=rows,
        total=total,
        expense=form_exp,
        amount_text=amount_text,
        categories=db.user_categories(user.user_id),
        period=period,
        category_filter=cat_filter,
        start_date=start_text,
        end_date=end_text,
        filter_error=filter_error,
        errors=errors,
    )


@finance_bp.route("/expenses")
def list_expenses():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id is not None and edit_id > 0:
        target = db.find_owned(db.expenses, "expense_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return show_expenses_page(target)


@finance_bp.route("/expenses/save", methods=["POST"])
def save_expense():
    user = current_user()
    db = get_db()
    exp_id = to_int(request.form.get("expense_id", "0"))
    if exp_id is None:
        exp_id = 0
    old_exp = None
    if exp_id > 0:
        old_exp = db.find_owned(db.expenses, "expense_id", exp_id, user.user_id)
        if old_exp is None:
            abort(403)

    exp = Expense(
        exp_id,
        user.user_id,
        parse_amount(request.form.get("amount", "")),
        request.form.get("date", ""),
        to_int(request.form.get("category", "")),
        request.form.get("description", ""),
    )
    errors = exp.validate(today_str())
    if exp.category_id is not None and db.find_category(exp.category_id, user.user_id) is None:
        errors.append("Category: please choose a valid category.")
    if len(errors) > 0:
        return show_expenses_page(exp, errors, request.form.get("amount", ""))

    if old_exp is None:
        exp.expense_id = db.next_id()
        db.expenses.append(exp)
    else:
        pos = db.expenses.index(old_exp)
        db.expenses[pos] = exp

    alerts = refresh_budgets(db, user.user_id, get_now())
    flash("Expense saved.", "success")
    show_budget_info(db, user, exp)
    for alert in alerts:
        flash(alert.build_message(), "notification")
    return redirect(url_for("finance.list_expenses"))


def show_budget_info(db, user, expense):
    calc = BudgetCalculator()
    user_expenses = db.user_items(db.expenses, user.user_id)
    for budget in db.user_items(db.budgets, user.user_id):
        if budget.matches(expense):
            left = format_money(calc.remaining(budget, user_expenses))
            used = calc.percent_used(budget, user_expenses)
            flash(
                "Budget '" + budget.name + "': remaining " + left + " " + user.currency + " (" + str(used) + "% used).",
                "info",
            )


@finance_bp.route("/expenses/<int:expense_id>/delete", methods=["POST"])
def delete_expense(expense_id):
    user = current_user()
    db = get_db()
    exp = db.find_owned(db.expenses, "expense_id", expense_id, user.user_id)
    if exp is None:
        abort(403)
    db.expenses.remove(exp)
    refresh_budgets(db, user.user_id, get_now())
    flash("Expense deleted.", "success")
    return redirect(url_for("finance.list_expenses"))

from flask import abort, flash, redirect, render_template, request, url_for

from controllers import (budget_info, current_user, get_db, get_now,
                         refresh_budgets, remove_budget_alerts, today_str)
from controllers.finance_controller import finance_bp
from models.budget import Budget, BudgetCalculator, BudgetStatus, PeriodType, parse_amount, parse_threshold
from models.category import Category
from models.notification import BudgetExceededAlert, ThresholdAlert


def render_budgets_view(form_obj=None, msgs=None, raw_amount=None, raw_threshold=None):
    user = current_user()
    db = get_db()
    my_expenses = db.user_items(db.expenses, user.user_id)
    summary_rows = []
    for item in db.user_items(db.budgets, user.user_id):
        summary_rows.append(budget_info(db, item, my_expenses))

    if form_obj is None:
        form_obj = Budget(0, user.user_id, "", None, PeriodType.MONTHLY, today_str())
    if raw_amount is None:
        if form_obj.amount is None:
            raw_amount = ""
        else:
            raw_amount = str(form_obj.amount)
    if raw_threshold is None:
        if form_obj.threshold_percent is None:
            raw_threshold = ""
        else:
            raw_threshold = str(form_obj.threshold_percent)
    if msgs is None:
        msgs = []

    return render_template(
        "budgets.html",
        budget_infos=summary_rows,
        budget=form_obj,
        amount_text=raw_amount,
        threshold_text=raw_threshold,
        period_types=PeriodType.ALL,
        categories=db.user_categories(user.user_id),
        today=today_str(),
        errors=msgs,
    )


@finance_bp.route("/budgets")
def list_budgets():
    user = current_user()
    db = get_db()
    edit_param = request.args.get("edit", "")
    matched_id = None
    for item in db.budgets:
        if str(item.budget_id) == edit_param:
            matched_id = item.budget_id
            break

    if edit_param != "" and matched_id is None:
        abort(403)

    picked_budget = None
    if matched_id is not None:
        picked_budget = db.find_owned(db.budgets, "budget_id", matched_id, user.user_id)
        if picked_budget is None:
            abort(403)
        if not picked_budget.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
    return render_budgets_view(picked_budget)


@finance_bp.route("/budgets/save", methods=["POST"])
def save_budget():
    user = current_user()
    db = get_db()
    raw_id = request.form.get("budget_id", "0")
    bid = None
    if raw_id == "0" or raw_id == "":
        bid = 0
    else:
        for item in db.budgets:
            if str(item.budget_id) == raw_id:
                bid = item.budget_id
                break

    if bid is None:
        abort(403)

    previous_budget = None
    state_val = BudgetStatus.NORMAL
    if bid > 0:
        previous_budget = db.find_owned(db.budgets, "budget_id", bid, user.user_id)
        if previous_budget is None:
            abort(403)
        if not previous_budget.is_open():
            flash("Closed budgets cannot be edited.", "error")
            return redirect(url_for("finance.list_budgets"))
        state_val = previous_budget.status

    chosen_cat = request.form.get("category", "all")
    chosen_cat_id = None
    for cat in db.user_categories(user.user_id):
        if str(cat.category_id) == chosen_cat:
            chosen_cat_id = cat.category_id
            break

    new_budget = Budget(
        bid,
        user.user_id,
        request.form.get("name", ""),
        parse_amount(request.form.get("amount", "")),
        request.form.get("period_type", ""),
        request.form.get("start_date", ""),
        request.form.get("end_date", ""),
        chosen_cat_id,
        parse_threshold(request.form.get("threshold", "")),
        state_val,
    )
    msgs = new_budget.validate()
    if chosen_cat != "all" and db.find_category(chosen_cat_id, user.user_id) is None:
        msgs.append("Please choose a valid category.")
    if len(msgs) == 0:
        for other in db.user_items(db.budgets, user.user_id):
            if new_budget.overlaps(other):
                msgs.append("Overlaps with budget '{}' ({} to {}).".format(other.name, other.start_date, other.end_date))

    if len(msgs) > 0:
        return render_budgets_view(
            new_budget,
            msgs,
            request.form.get("amount", ""),
            request.form.get("threshold", ""),
        )

    new_budget.close_if_ended(today_str())
    if previous_budget is None:
        new_budget.budget_id = db.next_id()
        db.budgets.append(new_budget)
    else:
        pos = db.budgets.index(previous_budget)
        db.budgets[pos] = new_budget

    triggered = refresh_budgets(db, user.user_id, get_now())
    if previous_budget is not None and new_budget.is_open():
        calc = BudgetCalculator()
        current_spent = calc.total_expenses(new_budget, db.user_items(db.expenses, user.user_id))
        for note in db.notifications:
            budget_note = isinstance(note, ThresholdAlert) or isinstance(note, BudgetExceededAlert)
            if not budget_note or note.budget_id != new_budget.budget_id:
                continue
            note.budget_name = new_budget.name
            if isinstance(note, ThresholdAlert):
                note.amount_spent = current_spent
                note.amount_remaining = new_budget.amount - current_spent
                note.threshold_percent = new_budget.threshold_percent
            else:
                note.amount_exceeded = current_spent - new_budget.amount
            note.build_message()
        db.save()

    flash("Budget saved.", "success")
    for alert in triggered:
        flash(alert.build_message(), "notification")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/budgets/<int:budget_id>/delete", methods=["POST"])
def delete_budget(budget_id):
    user = current_user()
    db = get_db()
    target = db.find_owned(db.budgets, "budget_id", budget_id, user.user_id)
    if target is None:
        abort(403)
    remove_budget_alerts(db, budget_id, ThresholdAlert)
    remove_budget_alerts(db, budget_id, BudgetExceededAlert)
    db.budgets.remove(target)
    db.save()
    flash("Budget deleted (expenses kept).", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/add", methods=["POST"])
def add_category():
    user = current_user()
    db = get_db()
    cat_title = request.form.get("name", "").strip()
    if cat_title == "":
        flash("Category name is required.", "error")
        return redirect(url_for("finance.list_budgets"))

    for item in db.user_categories(user.user_id):
        if item.name.lower() == cat_title.lower():
            flash("Category already exists.", "error")
            return redirect(url_for("finance.list_budgets"))

    db.categories.append(Category(db.next_id(), user.user_id, cat_title, False))
    db.save()
    flash("Category added.", "success")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/rename", methods=["POST"])
def rename_category(category_id):
    user = current_user()
    db = get_db()
    cat_obj = db.find_category(category_id, user.user_id)
    if cat_obj is None or cat_obj.is_default:
        abort(403)
    updated_title = request.form.get("name", "").strip()
    for other in db.user_categories(user.user_id):
        if other.category_id != category_id and other.name.lower() == updated_title.lower():
            flash("Category name already exists.", "error")
            return redirect(url_for("finance.list_budgets"))

    if cat_obj.rename(updated_title):
        db.save()
        flash("Category renamed.", "success")
    else:
        flash("Enter a valid name.", "error")
    return redirect(url_for("finance.list_budgets"))


@finance_bp.route("/categories/<int:category_id>/delete", methods=["POST"])
def delete_category(category_id):
    user = current_user()
    db = get_db()
    cat_obj = db.find_category(category_id, user.user_id)
    if cat_obj is None or cat_obj.is_default:
        abort(403)
    if cat_obj.has_expenses(db.user_items(db.expenses, user.user_id)):
        flash("Reassign expenses in this category before deleting it.", "error")
        return redirect(url_for("finance.list_budgets"))

    for item in db.user_items(db.budgets, user.user_id):
        if item.category_id == category_id:
            flash("This category is used by a budget. Edit or delete that budget first.", "error")
            return redirect(url_for("finance.list_budgets"))

    db.categories.remove(cat_obj)
    db.save()
    flash("Category deleted.", "success")
    return redirect(url_for("finance.list_budgets"))

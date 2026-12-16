from decimal import Decimal

from flask import abort, flash, redirect, render_template, request, url_for

from controllers import (current_user, get_db, get_now, period_dates,
                         refresh_budgets, to_int, today_str)
from controllers.finance_controller import finance_bp
from models.budget import BudgetCalculator, parse_amount
from models.expense import Expense
from models.notification import format_money


def sort_newest_expense(record):
    return (record.date, record.expense_id)


def render_expenses_view(form_obj=None, msgs=None, raw_amount=None):
    user = current_user()
    db = get_db()
    chosen_period = request.args.get("period", "all")
    chosen_cat = request.args.get("category", "all")
    from_text = request.args.get("start_date", "")
    to_text = request.args.get("end_date", "")
    start_bound, end_bound, range_err = period_dates(chosen_period, from_text, to_text, get_now().date())

    filter_cat_id = None
    if chosen_cat != "all":
        filter_cat_id = to_int(chosen_cat)

    my_expenses = db.user_items(db.expenses, user.user_id)
    my_expenses.sort(key=sort_newest_expense, reverse=True)

    table_rows = []
    sum_spent = Decimal("0.00")
    for item in my_expenses:
        if range_err == "" and start_bound != "" and end_bound != "":
            if item.date < start_bound or item.date > end_bound:
                continue
        if filter_cat_id is not None and item.category_id != filter_cat_id:
            continue
        table_rows.append({"expense": item, "category_name": db.category_name(item.category_id)})
        sum_spent += item.amount

    if form_obj is None:
        form_obj = Expense(0, user.user_id, None, today_str(), None, "")
    if raw_amount is None:
        if form_obj.amount is None:
            raw_amount = ""
        else:
            raw_amount = str(form_obj.amount)
    if msgs is None:
        msgs = []

    return render_template(
        "expenses.html",
        rows=table_rows,
        total=sum_spent,
        expense=form_obj,
        amount_text=raw_amount,
        categories=db.user_categories(user.user_id),
        period=chosen_period,
        category_filter=chosen_cat,
        start_date=from_text,
        end_date=to_text,
        filter_error=range_err,
        errors=msgs,
    )


@finance_bp.route("/expenses")
def list_expenses():
    user = current_user()
    db = get_db()
    edit_num = to_int(request.args.get("edit", ""))
    picked_exp = None
    if edit_num is not None and edit_num > 0:
        picked_exp = db.find_owned(db.expenses, "expense_id", edit_num, user.user_id)
        if picked_exp is None:
            abort(403)
    return render_expenses_view(picked_exp)


@finance_bp.route("/expenses/save", methods=["POST"])
def save_expense():
    user = current_user()
    db = get_db()
    eid = to_int(request.form.get("expense_id", "0"))
    if eid is None:
        eid = 0

    previous_exp = None
    if eid > 0:
        previous_exp = db.find_owned(db.expenses, "expense_id", eid, user.user_id)
        if previous_exp is None:
            abort(403)

    new_exp = Expense(
        eid,
        user.user_id,
        parse_amount(request.form.get("amount", "")),
        request.form.get("date", ""),
        to_int(request.form.get("category", "")),
        request.form.get("description", ""),
    )
    msgs = new_exp.validate(today_str())
    if new_exp.category_id is not None and db.find_category(new_exp.category_id, user.user_id) is None:
        msgs.append("Category: please choose a valid category.")
    if len(msgs) > 0:
        return render_expenses_view(new_exp, msgs, request.form.get("amount", ""))

    if previous_exp is None:
        new_exp.expense_id = db.next_id()
        db.expenses.append(new_exp)
    else:
        pos = db.expenses.index(previous_exp)
        db.expenses[pos] = new_exp

    triggered = refresh_budgets(db, user.user_id, get_now())
    flash("Expense saved.", "success")
    flash_matching_budgets(db, user, new_exp)
    for alert in triggered:
        flash(alert.build_message(), "notification")
    return redirect(url_for("finance.list_expenses"))


def flash_matching_budgets(db, user, expense):
    calc = BudgetCalculator()
    my_expenses = db.user_items(db.expenses, user.user_id)
    for item in db.user_items(db.budgets, user.user_id):
        if item.matches(expense):
            left_text = format_money(calc.remaining(item, my_expenses))
            pct_val = calc.percent_used(item, my_expenses)
            msg = "Budget '{}': remaining {} {} ({}% used).".format(
                item.name, left_text, user.currency, pct_val
            )
            flash(msg, "info")


@finance_bp.route("/expenses/<int:expense_id>/delete", methods=["POST"])
def delete_expense(expense_id):
    user = current_user()
    db = get_db()
    target = db.find_owned(db.expenses, "expense_id", expense_id, user.user_id)
    if target is None:
        abort(403)
    db.expenses.remove(target)
    refresh_budgets(db, user.user_id, get_now())
    flash("Expense deleted.", "success")
    return redirect(url_for("finance.list_expenses"))

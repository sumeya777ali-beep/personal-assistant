from flask import abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int, today_str
from controllers.planner_controller import planner_bp
from models.appointment import ConflictChecker
from models.planner_base import Priority, TaskStatus
from models.task import Task


def task_order(item):
    return f"{item.due_date} {item.due_time}"


def render_tasks(form_task=None, err_list=None, found_conflicts=None):
    user = current_user()
    db = get_db()
    chosen_status = request.args.get("status", "")
    chosen_prio = request.args.get("priority", "")

    shown_tasks = []
    for item in db.user_items(db.tasks, user.user_id):
        if chosen_status and item.get_status() != chosen_status:
            continue
        if chosen_prio and item.priority != chosen_prio:
            continue
        shown_tasks.append(item)
    shown_tasks.sort(key=task_order)

    if form_task is None:
        form_task = Task(0, user.user_id, "", today_str())
    if err_list is None:
        err_list = []
    if found_conflicts is None:
        found_conflicts = []

    return render_template(
        "tasks.html",
        tasks=shown_tasks,
        task=form_task,
        statuses=TaskStatus.ALL,
        user_statuses=TaskStatus.USER_CAN_CHOOSE,
        priorities=Priority.ALL,
        status_filter=chosen_status,
        priority_filter=chosen_prio,
        errors=err_list,
        conflicts=found_conflicts,
    )


@planner_bp.route("/tasks")
def list_tasks():
    user = current_user()
    db = get_db()
    edit_num = to_int(request.args.get("edit", ""))
    selected_task = None
    if edit_num is not None and edit_num > 0:
        selected_task = db.find_owned(db.tasks, "item_id", edit_num, user.user_id)
        if selected_task is None:
            abort(403)
    return render_tasks(selected_task)


@planner_bp.route("/tasks/save", methods=["POST"])
def save_task():
    user = current_user()
    db = get_db()
    task_id = to_int(request.form.get("item_id", "0"))
    if task_id is None:
        task_id = 0

    existing_task = None
    current_state = TaskStatus.TO_DO
    if task_id > 0:
        existing_task = db.find_owned(db.tasks, "item_id", task_id, user.user_id)
        if existing_task is None:
            abort(403)
        current_state = existing_task.get_status()

    candidate = Task(
        task_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("due_date", ""),
        request.form.get("due_time", ""),
        request.form.get("priority", ""),
        request.form.get("description", ""),
        current_state,
    )
    err_list = candidate.validate(get_now())
    if err_list:
        return render_tasks(candidate, err_list, [])

    checker = ConflictChecker()
    found_conflicts = checker.find_task_conflicts(
        candidate,
        db.user_items(db.appointments, user.user_id),
        db.user_items(db.tasks, user.user_id),
    )
    if found_conflicts and request.form.get("save_anyway") != "yes":
        return render_tasks(candidate, [], found_conflicts)

    if existing_task is None:
        candidate.item_id = db.next_id()
        db.tasks.append(candidate)
    else:
        idx = db.tasks.index(existing_task)
        db.tasks[idx] = candidate
    db.save()
    flash("Task saved.", "success")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/tasks/<int:item_id>/status", methods=["POST"])
def change_task_status(item_id):
    user = current_user()
    db = get_db()
    target = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
    if target is None:
        abort(403)
    new_state = request.form.get("status", "")
    if target.change_status(new_state, get_now()):
        db.save()
        flash("Task status updated.", "success")
    else:
        flash("Overdue tasks need a future due date first before reopening.", "error")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/tasks/<int:item_id>/delete", methods=["POST"])
def delete_task(item_id):
    user = current_user()
    db = get_db()
    target = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
    if target is None:
        abort(403)
    db.tasks.remove(target)
    db.save()
    flash("Task deleted.", "success")
    return redirect(url_for("planner.list_tasks"))

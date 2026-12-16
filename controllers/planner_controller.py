from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int, today_str
from models.planner import (Appointment, ConflictChecker, Event, EventType, Goal,
                            Priority, ReminderOffset, Task, TaskStatus)
from models.user import is_valid_date

planner_bp = Blueprint("planner", __name__)


def appt_sort_key(appt):
    return appt.date + " " + appt.start_time


def task_sort_key(task):
    return task.due_date + " " + task.due_time


def event_sort_key(event):
    return event.event_date + " " + event.event_time


def show_appointments_page(form_item=None, errors=None, conflicts=None):
    user = current_user()
    db = get_db()
    view = request.args.get("view", "list")
    chosen = request.args.get("date", today_str())
    if not is_valid_date(chosen):
        chosen = today_str()

    all_items = db.user_items(db.appointments, user.user_id)
    all_items.sort(key=appt_sort_key)

    items = []
    if view == "day":
        for appt in all_items:
            if appt.date == chosen:
                items.append(appt)
    elif view == "week":
        day_val = datetime.strptime(chosen, "%Y-%m-%d").date()
        monday = (day_val - timedelta(days=day_val.weekday())).strftime("%Y-%m-%d")
        sunday = (day_val - timedelta(days=day_val.weekday()) + timedelta(days=6)).strftime("%Y-%m-%d")
        for appt in all_items:
            if monday <= appt.date <= sunday:
                items.append(appt)
    else:
        items = all_items

    if form_item is None:
        form_item = Appointment(0, user.user_id, "", today_str(), "", "")
    if errors is None:
        errors = []
    if conflicts is None:
        conflicts = []
    return render_template("appointments.html", appointments=items, appointment=form_item,
                           view=view, chosen_date=chosen, errors=errors, conflicts=conflicts)


@planner_bp.route("/appointments")
def list_appointments():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id is not None and edit_id > 0:
        target = db.find_owned(db.appointments, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return show_appointments_page(target)


@planner_bp.route("/appointments/save", methods=["POST"])
def save_appointment():
    user = current_user()
    db = get_db()
    item_id = to_int(request.form.get("item_id", "0"))
    if item_id is None:
        item_id = 0
    old_item = None
    if item_id > 0:
        old_item = db.find_owned(db.appointments, "item_id", item_id, user.user_id)
        if old_item is None:
            abort(403)

    appt = Appointment(
        item_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("date", ""),
        request.form.get("start_time", ""),
        request.form.get("end_time", ""),
        request.form.get("location", ""),
        request.form.get("notes", ""),
    )
    errors = appt.validate(get_now())
    if len(errors) > 0:
        return show_appointments_page(appt, errors, [])

    checker = ConflictChecker()
    my_appts = db.user_items(db.appointments, user.user_id)
    conflicts = checker.find_appointment_conflicts(appt, my_appts)
    if len(conflicts) > 0 and request.form.get("save_anyway") != "yes":
        return show_appointments_page(appt, [], conflicts)

    if old_item is None:
        appt.item_id = db.next_id()
        db.appointments.append(appt)
    else:
        pos = db.appointments.index(old_item)
        db.appointments[pos] = appt
    db.save()
    flash("Appointment saved.", "success")
    return redirect(url_for("planner.list_appointments"))


@planner_bp.route("/appointments/<int:item_id>/delete", methods=["POST"])
def delete_appointment(item_id):
    user = current_user()
    db = get_db()
    appt = db.find_owned(db.appointments, "item_id", item_id, user.user_id)
    if appt is None:
        abort(403)
    db.appointments.remove(appt)
    db.save()
    flash("Appointment deleted.", "success")
    return redirect(url_for("planner.list_appointments"))


def show_tasks_page(form_task=None, errors=None, conflicts=None):
    user = current_user()
    db = get_db()
    status_filter = request.args.get("status", "")
    priority_filter = request.args.get("priority", "")

    tasks = []
    for item in db.user_items(db.tasks, user.user_id):
        if status_filter != "" and item.get_status() != status_filter:
            continue
        if priority_filter != "" and item.priority != priority_filter:
            continue
        tasks.append(item)
    tasks.sort(key=task_sort_key)

    if form_task is None:
        form_task = Task(0, user.user_id, "", today_str())
    if errors is None:
        errors = []
    if conflicts is None:
        conflicts = []
    return render_template("tasks.html", tasks=tasks, task=form_task,
                           statuses=TaskStatus.ALL, user_statuses=TaskStatus.USER_CAN_CHOOSE,
                           priorities=Priority.ALL, status_filter=status_filter,
                           priority_filter=priority_filter, errors=errors, conflicts=conflicts)


@planner_bp.route("/tasks")
def list_tasks():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id is not None and edit_id > 0:
        target = db.find_owned(db.tasks, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return show_tasks_page(target)


@planner_bp.route("/tasks/save", methods=["POST"])
def save_task():
    user = current_user()
    db = get_db()
    item_id = to_int(request.form.get("item_id", "0"))
    if item_id is None:
        item_id = 0
    old_task = None
    status = TaskStatus.TO_DO
    if item_id > 0:
        old_task = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
        if old_task is None:
            abort(403)
        status = old_task.get_status()

    task = Task(
        item_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("due_date", ""),
        request.form.get("due_time", ""),
        request.form.get("priority", ""),
        request.form.get("description", ""),
        status,
    )
    errors = task.validate(get_now())
    if len(errors) > 0:
        return show_tasks_page(task, errors, [])

    checker = ConflictChecker()
    conflicts = checker.find_task_conflicts(
        task,
        db.user_items(db.appointments, user.user_id),
        db.user_items(db.tasks, user.user_id),
    )
    if len(conflicts) > 0 and request.form.get("save_anyway") != "yes":
        return show_tasks_page(task, [], conflicts)

    if old_task is None:
        task.item_id = db.next_id()
        db.tasks.append(task)
    else:
        pos = db.tasks.index(old_task)
        db.tasks[pos] = task
    db.save()
    flash("Task saved.", "success")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/tasks/<int:item_id>/status", methods=["POST"])
def change_task_status(item_id):
    user = current_user()
    db = get_db()
    task = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
    if task is None:
        abort(403)
    if task.change_status(request.form.get("status", ""), get_now()):
        db.save()
        flash("Task status updated.", "success")
    else:
        flash("Overdue tasks need a future due date first before reopening.", "error")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/tasks/<int:item_id>/delete", methods=["POST"])
def delete_task(item_id):
    user = current_user()
    db = get_db()
    task = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
    if task is None:
        abort(403)
    db.tasks.remove(task)
    db.save()
    flash("Task deleted.", "success")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/goals")
def list_goals():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = Goal(0, user.user_id, "")
    if edit_id is not None and edit_id > 0:
        target = db.find_owned(db.goals, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_template("goals.html", goals=db.user_items(db.goals, user.user_id),
                           goal=target, errors=[])


@planner_bp.route("/goals/save", methods=["POST"])
def save_goal():
    user = current_user()
    db = get_db()
    item_id = to_int(request.form.get("item_id", "0"))
    if item_id is None:
        item_id = 0
    old_goal = None
    progress = 0
    if item_id > 0:
        old_goal = db.find_owned(db.goals, "item_id", item_id, user.user_id)
        if old_goal is None:
            abort(403)
        progress = old_goal.get_progress()

    goal = Goal(
        item_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("description", ""),
        request.form.get("target_date", ""),
        progress,
    )
    errors = goal.validate(get_now())
    if len(errors) > 0:
        return render_template("goals.html", goals=db.user_items(db.goals, user.user_id),
                               goal=goal, errors=errors)
    if old_goal is None:
        goal.item_id = db.next_id()
        db.goals.append(goal)
    else:
        pos = db.goals.index(old_goal)
        db.goals[pos] = goal
    db.save()
    flash("Goal saved.", "success")
    return redirect(url_for("planner.list_goals"))


@planner_bp.route("/goals/<int:item_id>/progress", methods=["POST"])
def update_goal_progress(item_id):
    user = current_user()
    db = get_db()
    goal = db.find_owned(db.goals, "item_id", item_id, user.user_id)
    if goal is None:
        abort(403)
    if goal.update_progress(request.form.get("progress", "")):
        db.save()
        flash("Progress updated.", "success")
    else:
        flash("Progress: enter a whole number from 0 to 100.", "error")
    return redirect(url_for("planner.list_goals"))


@planner_bp.route("/goals/<int:item_id>/delete", methods=["POST"])
def delete_goal(item_id):
    user = current_user()
    db = get_db()
    goal = db.find_owned(db.goals, "item_id", item_id, user.user_id)
    if goal is None:
        abort(403)
    db.goals.remove(goal)
    db.save()
    flash("Goal deleted.", "success")
    return redirect(url_for("planner.list_goals"))


def show_events_page(form_event=None, errors=None, selected=None):
    user = current_user()
    db = get_db()
    now = get_now()
    upcoming = []
    past = []
    for ev in db.user_items(db.events, user.user_id):
        if ev.is_past(now):
            past.append(ev)
        else:
            upcoming.append(ev)
    upcoming.sort(key=event_sort_key)
    past.sort(key=event_sort_key, reverse=True)

    if form_event is None:
        form_event = Event(0, user.user_id, "", today_str(), "")
    if selected is None:
        selected = []
        for rem in form_event.reminders:
            selected.append(rem.offset)
    if errors is None:
        errors = []
    return render_template("events.html", upcoming=upcoming, past=past, event=form_event,
                           event_types=EventType.ALL, offsets=ReminderOffset.ALL,
                           selected_reminders=selected, errors=errors)


@planner_bp.route("/events")
def list_events():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id is not None and edit_id > 0:
        target = db.find_owned(db.events, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return show_events_page(target)


@planner_bp.route("/events/save", methods=["POST"])
def save_event():
    user = current_user()
    db = get_db()
    now = get_now()
    item_id = to_int(request.form.get("item_id", "0"))
    if item_id is None:
        item_id = 0
    old_event = None
    if item_id > 0:
        old_event = db.find_owned(db.events, "item_id", item_id, user.user_id)
        if old_event is None:
            abort(403)

    event = Event(
        item_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("event_date", ""),
        request.form.get("event_time", ""),
        request.form.get("event_type", ""),
        request.form.get("description", ""),
    )
    selected = request.form.getlist("reminders")
    errors = event.validate(now)
    if len(errors) > 0:
        return show_events_page(event, errors, selected)

    skipped_list = event.recalculate_reminders(selected, now)
    for skipped in skipped_list:
        flash("Reminder '" + skipped + "' skipped because its time already passed.", "info")

    if old_event is None:
        event.item_id = db.next_id()
        db.events.append(event)
    else:
        pos = db.events.index(old_event)
        db.events[pos] = event
    db.save()
    flash("Event saved.", "success")
    return redirect(url_for("planner.list_events"))


@planner_bp.route("/events/<int:item_id>/delete", methods=["POST"])
def delete_event(item_id):
    user = current_user()
    db = get_db()
    event = db.find_owned(db.events, "item_id", item_id, user.user_id)
    if event is None:
        abort(403)
    db.events.remove(event)
    db.save()
    flash("Event deleted.", "success")
    return redirect(url_for("planner.list_events"))

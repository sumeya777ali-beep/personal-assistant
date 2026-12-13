# PlannerController: Appointments, Tasks, Goals and Events (FR3, FR4, FR7, FR8).

from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int, today_str
from models.planner import (Appointment, ConflictChecker, Event, EventType, Goal,
                            Priority, ReminderOffset, Task, TaskStatus)
from models.user import is_valid_date

planner_bp = Blueprint("planner", __name__)


# ==================== Appointments (FR3 — Sequence 2 & Activity 2) ====================

def render_appointments_page(form_item=None, errors=None, conflicts=None):
    user, db = current_user(), get_db()
    view = request.args.get("view", "list")
    chosen = request.args.get("date", today_str())
    if not is_valid_date(chosen):
        chosen = today_str()

    items = sorted(db.user_items(db.appointments, user.user_id), key=lambda a: f"{a.date} {a.start_time}")
    if view == "day":
        items = [a for a in items if a.date == chosen]
    elif view == "week":
        d = datetime.strptime(chosen, "%Y-%m-%d").date()
        mon = (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")
        sun = (d - timedelta(days=d.weekday()) + timedelta(days=6)).strftime("%Y-%m-%d")
        items = [a for a in items if mon <= a.date <= sun]

    if form_item is None:
        form_item = Appointment(0, user.user_id, "", today_str(), "", "")
    return render_template("appointments.html", appointments=items, appointment=form_item,
                           view=view, chosen_date=chosen, errors=errors or [], conflicts=conflicts or [])


@planner_bp.route("/appointments")
def list_appointments():
    user, db = current_user(), get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id:
        target = db.find_owned(db.appointments, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_appointments_page(target)


@planner_bp.route("/appointments/save", methods=["POST"])
def save_appointment():
    user, db = current_user(), get_db()
    item_id = to_int(request.form.get("item_id", "0")) or 0
    old = None
    if item_id > 0:
        old = db.find_owned(db.appointments, "item_id", item_id, user.user_id)
        if old is None:
            abort(403)

    appt = Appointment(item_id, user.user_id, request.form.get("title", ""),
                       request.form.get("date", ""), request.form.get("start_time", ""),
                       request.form.get("end_time", ""), request.form.get("location", ""),
                       request.form.get("notes", ""))
    errors = appt.validate(get_now())
    if errors:
        return render_appointments_page(appt, errors, [])

    conflicts = ConflictChecker().find_appointment_conflicts(appt, db.user_items(db.appointments, user.user_id))
    if conflicts and request.form.get("save_anyway") != "yes":
        return render_appointments_page(appt, [], conflicts)

    if old is None:
        appt.item_id = db.next_id()
        db.appointments.append(appt)
    else:
        db.appointments[db.appointments.index(old)] = appt
    db.save()
    flash("Appointment saved.", "success")
    return redirect(url_for("planner.list_appointments"))


@planner_bp.route("/appointments/<int:item_id>/delete", methods=["POST"])
def delete_appointment(item_id):
    user, db = current_user(), get_db()
    appt = db.find_owned(db.appointments, "item_id", item_id, user.user_id)
    if appt is None:
        abort(403)
    db.appointments.remove(appt)
    db.save()
    flash("Appointment deleted.", "success")
    return redirect(url_for("planner.list_appointments"))


# ==================== Tasks (FR4 — State Diagram 1) ====================

def render_tasks_page(form_task=None, errors=None, conflicts=None):
    user, db = current_user(), get_db()
    sf = request.args.get("status", "")
    pf = request.args.get("priority", "")
    tasks = [t for t in db.user_items(db.tasks, user.user_id)
             if (not sf or t.get_status() == sf) and (not pf or t.priority == pf)]
    tasks.sort(key=lambda t: f"{t.due_date} {t.due_time}")
    if form_task is None:
        form_task = Task(0, user.user_id, "", today_str())
    return render_template("tasks.html", tasks=tasks, task=form_task,
                           statuses=TaskStatus.ALL, user_statuses=TaskStatus.USER_CAN_CHOOSE,
                           priorities=Priority.ALL, status_filter=sf, priority_filter=pf,
                           errors=errors or [], conflicts=conflicts or [])


@planner_bp.route("/tasks")
def list_tasks():
    user, db = current_user(), get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id:
        target = db.find_owned(db.tasks, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_tasks_page(target)


@planner_bp.route("/tasks/save", methods=["POST"])
def save_task():
    user, db = current_user(), get_db()
    item_id = to_int(request.form.get("item_id", "0")) or 0
    old = None
    status = TaskStatus.TO_DO
    if item_id > 0:
        old = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
        if old is None:
            abort(403)
        status = old.get_status()

    task = Task(item_id, user.user_id, request.form.get("title", ""),
                request.form.get("due_date", ""), request.form.get("due_time", ""),
                request.form.get("priority", ""), request.form.get("description", ""), status)
    errors = task.validate(get_now())
    if errors:
        return render_tasks_page(task, errors, [])

    conflicts = ConflictChecker().find_task_conflicts(
        task, db.user_items(db.appointments, user.user_id), db.user_items(db.tasks, user.user_id))
    if conflicts and request.form.get("save_anyway") != "yes":
        return render_tasks_page(task, [], conflicts)

    if old is None:
        task.item_id = db.next_id()
        db.tasks.append(task)
    else:
        db.tasks[db.tasks.index(old)] = task
    db.save()
    flash("Task saved.", "success")
    return redirect(url_for("planner.list_tasks"))


@planner_bp.route("/tasks/<int:item_id>/status", methods=["POST"])
def change_task_status(item_id):
    user, db = current_user(), get_db()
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
    user, db = current_user(), get_db()
    task = db.find_owned(db.tasks, "item_id", item_id, user.user_id)
    if task is None:
        abort(403)
    db.tasks.remove(task)
    db.save()
    flash("Task deleted.", "success")
    return redirect(url_for("planner.list_tasks"))


# ==================== Goals (FR7) ====================

@planner_bp.route("/goals")
def list_goals():
    user, db = current_user(), get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = Goal(0, user.user_id, "")
    if edit_id:
        target = db.find_owned(db.goals, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_template("goals.html", goals=db.user_items(db.goals, user.user_id),
                           goal=target, errors=[])


@planner_bp.route("/goals/save", methods=["POST"])
def save_goal():
    user, db = current_user(), get_db()
    item_id = to_int(request.form.get("item_id", "0")) or 0
    old, prog = None, 0
    if item_id > 0:
        old = db.find_owned(db.goals, "item_id", item_id, user.user_id)
        if old is None:
            abort(403)
        prog = old.get_progress()

    goal = Goal(item_id, user.user_id, request.form.get("title", ""),
                request.form.get("description", ""), request.form.get("target_date", ""), prog)
    errors = goal.validate(get_now())
    if errors:
        return render_template("goals.html", goals=db.user_items(db.goals, user.user_id),
                               goal=goal, errors=errors)
    if old is None:
        goal.item_id = db.next_id()
        db.goals.append(goal)
    else:
        db.goals[db.goals.index(old)] = goal
    db.save()
    flash("Goal saved.", "success")
    return redirect(url_for("planner.list_goals"))


@planner_bp.route("/goals/<int:item_id>/progress", methods=["POST"])
def update_goal_progress(item_id):
    user, db = current_user(), get_db()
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
    user, db = current_user(), get_db()
    goal = db.find_owned(db.goals, "item_id", item_id, user.user_id)
    if goal is None:
        abort(403)
    db.goals.remove(goal)
    db.save()
    flash("Goal deleted.", "success")
    return redirect(url_for("planner.list_goals"))


# ==================== Events (FR8 — Activity 4 & Sequence 4) ====================

def render_events_page(form_event=None, errors=None, selected=None):
    user, db, now = current_user(), get_db(), get_now()
    all_ev = db.user_items(db.events, user.user_id)
    upcoming = sorted([e for e in all_ev if not e.is_past(now)], key=lambda e: f"{e.event_date} {e.event_time}")
    past = sorted([e for e in all_ev if e.is_past(now)], key=lambda e: f"{e.event_date} {e.event_time}", reverse=True)
    if form_event is None:
        form_event = Event(0, user.user_id, "", today_str(), "")
    if selected is None:
        selected = [r.offset for r in form_event.reminders]
    return render_template("events.html", upcoming=upcoming, past=past, event=form_event,
                           event_types=EventType.ALL, offsets=ReminderOffset.ALL,
                           selected_reminders=selected, errors=errors or [])


@planner_bp.route("/events")
def list_events():
    user, db = current_user(), get_db()
    edit_id = to_int(request.args.get("edit", ""))
    target = None
    if edit_id:
        target = db.find_owned(db.events, "item_id", edit_id, user.user_id)
        if target is None:
            abort(403)
    return render_events_page(target)


@planner_bp.route("/events/save", methods=["POST"])
def save_event():
    user, db, now = current_user(), get_db(), get_now()
    item_id = to_int(request.form.get("item_id", "0")) or 0
    old = None
    if item_id > 0:
        old = db.find_owned(db.events, "item_id", item_id, user.user_id)
        if old is None:
            abort(403)

    ev = Event(item_id, user.user_id, request.form.get("title", ""),
               request.form.get("event_date", ""), request.form.get("event_time", ""),
               request.form.get("event_type", ""), request.form.get("description", ""))
    selected = request.form.getlist("reminders")
    errors = ev.validate(now)
    if errors:
        return render_events_page(ev, errors, selected)

    for skipped in ev.recalculate_reminders(selected, now):
        flash(f"Reminder '{skipped}' skipped because its time already passed.", "info")

    if old is None:
        ev.item_id = db.next_id()
        db.events.append(ev)
    else:
        db.events[db.events.index(old)] = ev
    db.save()
    flash("Event saved.", "success")
    return redirect(url_for("planner.list_events"))


@planner_bp.route("/events/<int:item_id>/delete", methods=["POST"])
def delete_event(item_id):
    user, db = current_user(), get_db()
    ev = db.find_owned(db.events, "item_id", item_id, user.user_id)
    if ev is None:
        abort(403)
    db.events.remove(ev)
    db.save()
    flash("Event deleted.", "success")
    return redirect(url_for("planner.list_events"))

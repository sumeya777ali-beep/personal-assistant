from datetime import datetime, timedelta

from flask import abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int, today_str
from controllers.planner_controller import planner_bp
from models.appointment import Appointment, ConflictChecker
from models.user import is_valid_date


def appt_order(item):
    return f"{item.date} {item.start_time}"


def render_appointments(form_appt=None, err_list=None, found_conflicts=None):
    user = current_user()
    db = get_db()
    mode = request.args.get("view", "list")
    picked_date = request.args.get("date", today_str())
    if not is_valid_date(picked_date):
        picked_date = today_str()

    my_appts = db.user_items(db.appointments, user.user_id)
    my_appts.sort(key=appt_order)

    shown_appts = []
    if mode == "day":
        for item in my_appts:
            if item.date == picked_date:
                shown_appts.append(item)
    elif mode == "week":
        base_day = datetime.strptime(picked_date, "%Y-%m-%d").date()
        week_start = (base_day - timedelta(days=base_day.weekday())).strftime("%Y-%m-%d")
        week_end = (base_day - timedelta(days=base_day.weekday()) + timedelta(days=6)).strftime("%Y-%m-%d")
        for item in my_appts:
            if week_start <= item.date <= week_end:
                shown_appts.append(item)
    else:
        shown_appts = my_appts

    if form_appt is None:
        form_appt = Appointment(0, user.user_id, "", today_str(), "", "")
    if err_list is None:
        err_list = []
    if found_conflicts is None:
        found_conflicts = []

    return render_template(
        "appointments.html",
        appointments=shown_appts,
        appointment=form_appt,
        view=mode,
        chosen_date=picked_date,
        errors=err_list,
        conflicts=found_conflicts,
    )


@planner_bp.route("/appointments")
def list_appointments():
    user = current_user()
    db = get_db()
    edit_num = to_int(request.args.get("edit", ""))
    selected_appt = None
    if edit_num is not None and edit_num > 0:
        selected_appt = db.find_owned(db.appointments, "item_id", edit_num, user.user_id)
        if selected_appt is None:
            abort(403)
    return render_appointments(selected_appt)


@planner_bp.route("/appointments/save", methods=["POST"])
def save_appointment():
    user = current_user()
    db = get_db()
    appt_id = to_int(request.form.get("item_id", "0"))
    if appt_id is None:
        appt_id = 0

    existing_appt = None
    if appt_id > 0:
        existing_appt = db.find_owned(db.appointments, "item_id", appt_id, user.user_id)
        if existing_appt is None:
            abort(403)

    candidate = Appointment(
        appt_id,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("date", ""),
        request.form.get("start_time", ""),
        request.form.get("end_time", ""),
        request.form.get("location", ""),
        request.form.get("notes", ""),
    )
    err_list = candidate.validate(get_now())
    if err_list:
        return render_appointments(candidate, err_list, [])

    checker = ConflictChecker()
    same_day_appts = db.find_appointments(user.user_id, candidate.date)
    found_conflicts = checker.find_appointment_conflicts(candidate, same_day_appts)
    if found_conflicts and request.form.get("save_anyway") != "yes":
        return render_appointments(candidate, [], found_conflicts)

    if existing_appt is None:
        candidate.item_id = db.next_id()
        db.appointments.append(candidate)
    else:
        idx = db.appointments.index(existing_appt)
        db.appointments[idx] = candidate
    db.save()
    flash("Appointment saved.", "success")
    return redirect(url_for("planner.list_appointments"))


@planner_bp.route("/appointments/<int:item_id>/delete", methods=["POST"])
def delete_appointment(item_id):
    user = current_user()
    db = get_db()
    target = db.find_owned(db.appointments, "item_id", item_id, user.user_id)
    if target is None:
        abort(403)
    db.appointments.remove(target)
    db.save()
    flash("Appointment deleted.", "success")
    return redirect(url_for("planner.list_appointments"))

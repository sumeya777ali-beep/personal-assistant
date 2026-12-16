from flask import abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int, today_str
from controllers.planner_controller import planner_bp
from models.event import Event
from models.planner_base import EventType, ReminderOffset


def sort_by_event_time(ev):
    return ev.event_date + " " + ev.event_time


def show_events(form_ev=None, issues=None, picked_offsets=None):
    user = current_user()
    db = get_db()
    now = get_now()
    upcoming_list = []
    past_list = []

    for ev in db.user_items(db.events, user.user_id):
        if ev.is_past(now):
            past_list.append(ev)
        else:
            upcoming_list.append(ev)
    upcoming_list.sort(key=sort_by_event_time)
    past_list.sort(key=sort_by_event_time, reverse=True)

    if form_ev is None:
        form_ev = Event(0, user.user_id, "", today_str(), "")
    if picked_offsets is None:
        picked_offsets = []
        for rem in form_ev.reminders:
            picked_offsets.append(rem.offset)
    if issues is None:
        issues = []

    return render_template(
        "events.html",
        upcoming=upcoming_list,
        past=past_list,
        event=form_ev,
        event_types=EventType.ALL,
        offsets=ReminderOffset.ALL,
        selected_reminders=picked_offsets,
        errors=issues,
    )


@planner_bp.route("/events")
def list_events():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    chosen_ev = None
    if edit_id is not None and edit_id > 0:
        chosen_ev = db.find_owned(db.events, "item_id", edit_id, user.user_id)
        if chosen_ev is None:
            abort(403)
    return show_events(chosen_ev)


@planner_bp.route("/events/save", methods=["POST"])
def save_event():
    user = current_user()
    db = get_db()
    now = get_now()
    eid = to_int(request.form.get("item_id", "0"))
    if eid is None:
        eid = 0

    saved_ev = None
    if eid > 0:
        saved_ev = db.find_owned(db.events, "item_id", eid, user.user_id)
        if saved_ev is None:
            abort(403)

    ev_obj = Event(
        eid,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("event_date", ""),
        request.form.get("event_time", ""),
        request.form.get("event_type", ""),
        request.form.get("description", ""),
    )
    picked_offsets = request.form.getlist("reminders")
    issues = ev_obj.validate(now)
    if len(issues) > 0:
        return show_events(ev_obj, issues, picked_offsets)

    skipped = ev_obj.recalculate_reminders(picked_offsets, now)
    for off in skipped:
        flash("Reminder '" + off + "' skipped because its time already passed.", "info")

    if saved_ev is None:
        ev_obj.item_id = db.next_id()
        db.events.append(ev_obj)
    else:
        spot = db.events.index(saved_ev)
        db.events[spot] = ev_obj
    db.save()
    flash("Event saved.", "success")
    return redirect(url_for("planner.list_events"))


@planner_bp.route("/events/<int:item_id>/delete", methods=["POST"])
def delete_event(item_id):
    user = current_user()
    db = get_db()
    ev_obj = db.find_owned(db.events, "item_id", item_id, user.user_id)
    if ev_obj is None:
        abort(403)
    db.events.remove(ev_obj)
    db.save()
    flash("Event deleted.", "success")
    return redirect(url_for("planner.list_events"))

from flask import abort, flash, redirect, render_template, request, url_for

from controllers import current_user, get_db, get_now, to_int
from controllers.planner_controller import planner_bp
from models.goal import Goal


@planner_bp.route("/goals")
def list_goals():
    user = current_user()
    db = get_db()
    edit_id = to_int(request.args.get("edit", ""))
    current_goal = Goal(0, user.user_id, "")
    if edit_id is not None and edit_id > 0:
        current_goal = db.find_owned(db.goals, "item_id", edit_id, user.user_id)
        if current_goal is None:
            abort(403)
    my_goals = db.user_items(db.goals, user.user_id)
    return render_template("goals.html", goals=my_goals, goal=current_goal, errors=[])


@planner_bp.route("/goals/save", methods=["POST"])
def save_goal():
    user = current_user()
    db = get_db()
    gid = to_int(request.form.get("item_id", "0"))
    if gid is None:
        gid = 0

    saved_goal = None
    old_pct = 0
    if gid > 0:
        saved_goal = db.find_owned(db.goals, "item_id", gid, user.user_id)
        if saved_goal is None:
            abort(403)
        old_pct = saved_goal.get_progress()

    goal_obj = Goal(
        gid,
        user.user_id,
        request.form.get("title", ""),
        request.form.get("description", ""),
        request.form.get("target_date", ""),
        old_pct,
    )
    issues = goal_obj.validate(get_now())
    if len(issues) > 0:
        my_goals = db.user_items(db.goals, user.user_id)
        return render_template("goals.html", goals=my_goals, goal=goal_obj, errors=issues)

    if saved_goal is None:
        goal_obj.item_id = db.next_id()
        db.goals.append(goal_obj)
    else:
        spot = db.goals.index(saved_goal)
        db.goals[spot] = goal_obj
    db.save()
    flash("Goal saved.", "success")
    return redirect(url_for("planner.list_goals"))


@planner_bp.route("/goals/<int:item_id>/progress", methods=["POST"])
def update_goal_progress(item_id):
    user = current_user()
    db = get_db()
    goal_obj = db.find_owned(db.goals, "item_id", item_id, user.user_id)
    if goal_obj is None:
        abort(403)
    if goal_obj.update_progress(request.form.get("progress", "")):
        db.save()
        flash("Progress updated.", "success")
    else:
        flash("Progress: enter a whole number from 0 to 100.", "error")
    return redirect(url_for("planner.list_goals"))


@planner_bp.route("/goals/<int:item_id>/delete", methods=["POST"])
def delete_goal(item_id):
    user = current_user()
    db = get_db()
    goal_obj = db.find_owned(db.goals, "item_id", item_id, user.user_id)
    if goal_obj is None:
        abort(403)
    db.goals.remove(goal_obj)
    db.save()
    flash("Goal deleted.", "success")
    return redirect(url_for("planner.list_goals"))

from flask import Blueprint

planner_bp = Blueprint("planner", __name__)

from controllers import appointment_routes, event_routes, goal_routes, task_routes

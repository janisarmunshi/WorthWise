"""Registers every notification kind with the queue (imported by ``run_notifications``)."""

from app.services import todo_alerts
from app.services.notifications import Kind, register

register(Kind(todo_alerts.KIND, todo_alerts.produce, todo_alerts.prepare, rank=3))

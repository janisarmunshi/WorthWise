"""Registers every notification kind with the queue (imported by ``run_notifications``).

The rank decides who goes first when more is due than one round sends: money owed before to-dos."""

from app.services import lending_reminders, todo_alerts
from app.services.notifications import Kind, register

register(Kind(lending_reminders.KIND, lending_reminders.produce, lending_reminders.prepare, rank=1))
register(Kind(todo_alerts.KIND, todo_alerts.produce, todo_alerts.prepare, rank=3))

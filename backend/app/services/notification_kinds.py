"""Registers every notification kind with the queue (imported by ``run_notifications``).

The rank decides who goes first when more is due than one round sends: reminders to people who owe
you first, then subscriptions, then to-dos. The old money-lent kind (``lending_reminder``) is no
longer registered: its rows stay as history, and its old records are still purged here."""

from app.services import debt_reminders, lending_reminders, subscription_alerts, todo_alerts
from app.services.notifications import Kind, register

register(Kind(debt_reminders.KIND, debt_reminders.produce, debt_reminders.prepare, rank=1,
              purge=lending_reminders.purge_old_records))
register(Kind(subscription_alerts.KIND, subscription_alerts.produce, subscription_alerts.prepare, rank=2,
              render_inapp=subscription_alerts.render_inapp))
register(Kind(todo_alerts.KIND, todo_alerts.produce, todo_alerts.prepare, rank=3, render_inapp=todo_alerts.render_inapp))

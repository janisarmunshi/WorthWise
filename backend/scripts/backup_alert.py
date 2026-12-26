"""Email the owner when a server backup job fails: ``python -m scripts.backup_alert "<subject>" "<body>"``.

Run from the backend folder so the mail settings in .env are read. The address is in the file named by
``BACKUP_ALERT_TO_FILE`` (on the server, /home/worker/backups/alert-to), never in the code.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from app.core.config import settings
from app.services import mailer


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print('usage: python -m scripts.backup_alert "<subject>" "<body>"', file=sys.stderr)
        return 2
    path = Path(os.environ.get("BACKUP_ALERT_TO_FILE", "/home/worker/backups/alert-to"))
    try:
        to = path.read_text(encoding="utf-8").strip()
    except OSError:
        to = ""
    if not to:
        print(f"no alert address in {path}", file=sys.stderr)
        return 1
    if not settings.smtp_host:
        print("no mail server set up (WW_SMTP_HOST is empty); the alert was not sent", file=sys.stderr)
        return 1
    try:  # sent now and checked: a backup alert that silently fails is worse than none
        mailer._deliver(to, argv[0], argv[1])
    except Exception as exc:  # noqa: BLE001
        print(f"the alert could not be sent: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

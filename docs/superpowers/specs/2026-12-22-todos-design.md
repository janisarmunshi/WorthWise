# To-dos: folders, quick add from anywhere, morning reminders

Date: 2026-12-22. Status: draft for the owner's approval.

## Why

The family uses WorthWise to check it is on track. Two kinds of jobs sit next to the money and today live elsewhere:

- **Family money tasks**, shared with the people in a project: "Renew the SBI FD", "Pay the school fees", "Send the car insurance papers".
- **Personal tasks** that are nobody else's business: "Buy groceries from Carrefour, by 26 Dec", "Plan a visit to Sharmistha Masi before she leaves for Australia next month", "Take the car for its service, Feb 2027", "Sindhudurg next winter: parasailing, snorkelling, stay near Paloni, homestays with two-wheeler rental".

Success: jotting a task takes one line from any screen, it lands in the right place without choosing, and it comes back in the morning email when it is due.

## Goals

- Folders that each person creates, each with its own visibility.
- A default folder per person; quick add without a folder goes there.
- One-line quick add from every app screen, plus a To-dos page and a "Due soon" dashboard card.
- Due date that is a day, a month, or nothing.
- Optional notes for longer plans.
- Optional "for whom" on tasks in shared folders; reminders follow it.
- Reminders inside the existing morning email.

## Non-goals

- Sub-tasks, checklists inside a task, priorities, tags beyond folders, attachments, comments.
- Repeating to-dos (money that repeats is already in Recurring).
- Linking a to-do to an account, an entry or an amount.
- Push notifications or WhatsApp reminders.
- Calendar export.

## Anti-goals (a failure even if it works)

- **An "Only me" task seen by anyone else**: the owner, an admin, a nominee, a product admin acting as the family, an export or a backup.
- Quick add that needs a form, or makes you leave the page you are on.
- A shared task emailing the whole family when it was meant for one person.
- Undated tasks nagging every morning.
- Claims on the site that go beyond the code (the site's honesty rule): "Only me" means hidden from everyone in the app; it is not end-to-end encrypted, so we do not say "encrypted" or "even we can't read it".

## What the owner decided

- To-dos are both family money tasks shared within a project and personal tasks.
- **Folders.** Each person creates their own folders and picks each folder's visibility. Each person chooses a default folder; a quick add that does not name a folder goes to the default.
- **Assignment.** Tasks can optionally be assigned to one person ("for whom").
- **Where you add from.** A To-dos page, plus quick add from anywhere (a "+ To-do" button in the top bar on every app screen) and a "Due soon" card on the dashboard.

## The design

### Folders

- Fields: name, visibility, creator.
- **Visibility** is one of:
  - **Only me.** Shown only to its creator. The server never returns it to anyone else, whatever their role, owner included.
  - **Shared in a project.** Shown to everyone who can open that project (viewer and above).
- Each person gets a private "My to-dos" folder the first time they open to-dos, and it is their default until they choose another.
- The default is per person, per family (organization). It can be any folder that person can add to.
- Changing visibility from Only me to shared shows "Its N to-dos will become visible to everyone who can open Home." Changing it back hides them again.
- **Who may change a shared folder.** Renaming it, changing its visibility, or deleting it: the creator, or a manager of that project. Adding, editing, ticking and moving tasks: anyone with write access to the project (editor, manager, owner, admin). Viewers only see.
- **Deleting a folder** that still has tasks asks: move them to another folder, or delete them too. Someone's default folder cannot be deleted while it is the default; they pick another first.
- Folder names are unique per creator; two people can each have "Car".

### To-dos

- **Title:** one line, required, up to 200 characters.
- **Due:** a day, a month (stored as that month, shown as "Feb 2027"), or none.
- **Notes:** optional, plain text, up to 4,000 characters.
- **For whom:** optional, only in shared folders. It can be anyone who can open the folder's project. A task in an Only me folder is always for its creator.
- **Done:** ticking stores when, and by whom. Done tasks fold into a "Done" list under each folder and can be unticked.
- Moving a task to another folder gives it that folder's visibility. Moving out of a shared folder clears "for whom".
- Tasks are deleted outright (no bin). Ticking is the normal way to finish one.

### Quick add

- **"+ To-do" in the top bar of every app screen.** It opens a one-line box under the bar. Enter saves it and the box stays open for the next one; Escape or clicking away closes it. A small folder chooser beside the box shows the default folder and can be changed for this task.
- **The same one-line box** sits at the top of the To-dos page.
- **The date can be typed in the line.** A few plain forms are recognised at the end of the title: "by 26 Dec", "26/12", "Feb 2027", "next month", "tomorrow". Whatever is recognised shows as a chip before saving, and you can remove it. Nothing else is guessed. "Next winter" stays in the title with no date.
- Notes, for whom, and an exact date are added by opening the task afterwards. Quick add never shows a form.

### The To-dos page

- **Layout:**
  - On the left on a wide screen, or as a row of chips on a phone: the folders, each with a lock or a project name for its visibility, the count of open tasks, and a star on the default.
  - On the right: the chosen folder's tasks.
  - Each task shows its title, due date (red when past), "for whom" when set, and a tick box. Tapping a task opens it for editing.
- A "Due soon" view at the top of the folder list gathers what is overdue or due in the next 7 days across all folders the person can see.
- A shared folder shows its project name everywhere it appears, so it is clear who else sees it.

### Dashboard card

- "Due soon": up to 5 tasks, overdue first, then by date, with tick boxes. It links to the To-dos page.
- It is hidden when there is nothing due within 7 days.

### Reminders (existing morning email)

- A to-do is included in a person's digest when all of these hold:
  - it is not done, and has a due date;
  - its day is within that person's chosen look-ahead days, or is overdue. For a month-only task, "due" means the 1st of that month;
  - it is theirs to do: in an Only me folder it is the creator's; in a shared folder, it is for them, or for nobody and they can open the project.
- Overdue tasks appear in the email until they are ticked, at most on 7 mornings, so they do not nag forever.
- People who have the digest off get nothing, as today.
- The email shows the title and due date only, never the notes.
- A person with no name on their sign-in shows as "Member without a name" in "for whom" and on their tasks; only people who can manage members see their email there instead (decided 2026-12-22).

### Where to-dos never appear

- **Nominees** never see to-dos, shared or private. To-dos are for the living household, not part of what a nominee receives. *(My call.)*
- **Product admins** acting as a family see shared folders like an owner would, and never Only me folders.
- **Family backup and export** include shared folders and their tasks. They never include Only me folders, because the owner downloads the backup, so those are not restored either. The To-dos page says this in one line under the visibility choice. *(My call.)*
- **Reports** and search over entries do not include to-dos.

### When people leave

- If a member is removed, their Only me folders stay stored but are shown to no one. They come back if that person rejoins.
- Their shared folders and tasks stay with the project. Tasks assigned to them lose "for whom".

### Settled after the builder check *(my calls)*

- **Choosing the project.** A folder is made shared by picking one project the person can write to; it can later move to another such project (with the same "will become visible" warning naming the new project). Only people with write access to a project can make a folder shared in it. Quick add never creates folders.
- **Moves into Only me.** A task can be moved into an Only me folder only by the person who created it, and only if it is not for someone else; otherwise the move is refused with a plain message. This keeps family tasks from vanishing from the family.
- **Losing access while still a member.** If a person can no longer add to their default folder, their default falls back to "My to-dos". The quick-add chooser shows only folders they can add to. Tasks "for" someone who can no longer open the project show "(no longer has access)", and that person is not emailed about them.
- **Overdue reminders** run for 7 days counted from the due date, not by counting emails; no extra stored state. A month-only task is due all through its month: it is listed every morning of that month without "overdue", and is overdue (for the 7 days) only once the month has ended. (Changed 2026-12-22; it first counted from the 1st, which called it overdue on the 2nd.)
- **Time zone.** Email "today" and overdue use the person's time zone the digest already uses; the page and quick-add dates use the browser's local date, as the rest of the app does.
- **Nominees and acting product admins** are excluded by explicit checks in the to-do endpoints, not by project access alone; Only me checks compare the signed-in person's own user id, which an acting admin never shares with a member.
- **Restoring a backup** creates a new family (that is how restore works today). Shared folders come back attached to the restored projects, with the person restoring as their creator; "for whom" is cleared, since the old members are not in the new family. Only me folders are never in the backup file, and a test proves it.

## Constraints

- **Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres with household row-level security (`ww_app` role); React 19 + TypeScript + Tailwind, TanStack Query.
- **Tables:** two new tables, folders and to-dos, plus a per-person default folder. They need the household RLS policy (as in `0029_deposits`) and `ww_app` grants.
- **Privacy enforcement.** Only me is enforced in the server's queries by the creator id, for every role. Shared folders use the existing project access helpers (`accessible_project_ids`, `require_project_write`).
- **Tests.** Server tests must prove that an owner, an admin, another member, a nominee and an acting product admin each get 404 for another person's Only me folder and its tasks: list, read, update, delete, move into it, and the backup.
- **Release.** The migration is rehearsed on a copy of production before deploy, as usual.
- **Wording.** Matches the site's light passbook and violet dark styles and its plain wording. No "encrypted" claims (see anti-goals).

## Approaches considered

1. **A To-dos page only.** Smallest. Jotting a task means leaving the current page.
2. **A page plus quick add from anywhere and a dashboard card.** Chosen by the owner: quick add only feels quick when it is one tap away, and the dashboard is where the family checks it is on track.
3. **Put to-dos into the Recurring screen.** Dropped: that screen is for money schedules with amounts and accounts, and personal tasks do not fit there.

## Left to the builder

- Table and column names, API paths, and component structure, following the project's existing patterns.
- The exact date phrases recognised in quick add, within the list above. Keep it small and well tested.
- The keyboard shortcut for "+ To-do", if any. It must not clash with browser or existing app shortcuts.
- Icons and exact spacing, within the existing design.

## Settled after the final review (owner's decision, 2026-12-22)

- A shared folder can't be made Only me while it holds other people's to-dos, done ones included. They move them out or delete them first. Message: "other people's to-dos are in this folder; they move them out or delete them before it can be Only me".

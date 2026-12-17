# Close Two Hidden-Amount Leaks: Design

Date: 2026-12-17. Size: small change. Status: draft for approval.

## Why

Hidden (shadow) amounts are now encrypted at rest. Two paths in the app still let a restricted member learn a hidden amount, or learn that an entry exists in a project they can't access. The owner wants both closed.

## Goals

- **Posting a draft.** A member who can't see an entry's full amounts can't post it. They get the same 403 as for edit, void, correct and reverse: "this entry has amounts you can't see".
  - The "doesn't balance" error with totals then only reaches people who may see those totals.
- **Import duplicate check.** It compares only what the importer can see, by the same rules as their balances (`ctx.balance_view()`):
  - only entries in projects the importer can access;
  - full amounts in projects where they see full amounts, visible amounts elsewhere.
  - This covers both kinds of match, the bank reference match and the date, side and amount match.

## Non-goals

- Changing anything for owners and other full-view members. Their posting and duplicate flags stay exactly as today.
- Errors at create and correct. Those totals are the caller's own typed figures, so they reveal nothing.

## Anti-goal

- A restricted member's duplicate flags or error messages still depend on a hidden part, or on an entry in a project they can't access.

## Approaches (posting)

- **Block posting (chosen by the owner).** This matches the other actions. The person who made the split draft posts it.
- **Allow posting, and leave the figures out of the error for restricted members.** This was rejected because a restricted member would still finalise entries they can't check.

The import fix had one sensible way.

## Known cost

A restricted importer may get no warning about a duplicate that sits in an entry they can't fully see, or can't see at all.

## Testing

- **Posting:**
  - A restricted member posting a split draft gets 403 and the draft stays a draft. This covers both balanced and unbalanced drafts, and the 403 detail has no figures.
  - The owner can still post it.
  - A restricted member can still post a draft with no hidden part.
- **Import:**
  - A restricted importer gets no duplicate flag:
    - for a row whose amount equals a split entry's full amount;
    - for a row whose bank reference matches an entry in a project they can't access.
  - A row matching the visible amount is flagged.
  - The owner's flags are unchanged.

## Left to the builder

- Where `assert_can_touch_amounts` goes in `post_transaction`. It goes before the balance check, and after `require_entry_rights` so a member with no entry rights keeps getting today's error.
- How the duplicate query reuses `view_conditions(view)` and `full_lines(view)` from `app/services/balances.py` and `app/services/hidden_amounts.py`.

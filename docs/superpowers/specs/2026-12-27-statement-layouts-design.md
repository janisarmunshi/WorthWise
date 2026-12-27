# Statement layout library — design

Date: 2026-12-27. Status: draft for the owner's approval.

## Why

A PDF card statement is read line by line, and today only the dated transaction lines are kept. Nothing
checks that what was read adds up to what the bank says. Each bank prints its summary box ("Total Amount
Due", "Payments/Credits", "Purchases/Debits") in its own place and words, so one fixed rule cannot find it.

The owner wants a growing library of statement layouts kept in the database: a person teaches CountPanda
where the summary figures sit on their own statement, the layout stays with their organisation, and the
platform admin reviews offered layouts and shares good ones with everyone. Over time most banks are covered
and a new user just picks their bank's layout.

Success: after a PDF import preview, the person sees whether the transactions read match the statement's
own totals ("matches" or "differs by ₹X"), and next month it happens without any setup.

## Goals

- Teach a layout from the statement being imported, by clicking amounts in the lines CountPanda read
  (owner's choice, 2026-12-27).
- Use a layout to read the summary figures and check them against the rows read.
- A layout is private to the organisation that made it; its owner can offer it to everyone; only the
  platform admin can share it; shared layouts can be picked by every organisation.
- A card remembers its layout; a layout whose labels are all found in a statement is suggested.

## Non-goals

- Drawing boxes on a picture of the page; OCR; CSV or QIF statements.
- Learning layouts without the person choosing.
- Decoding fonts with lying text maps (waits for a real sample, owner's decision 2026-12-27).

## Anti-goals (a failure even if it works)

- A layout that holds any number, name, card number or other text from someone's statement beyond the
  label words they chose. Digits are stripped from labels before saving.
- A layout reaching other organisations without the admin's review.
- A mismatch that blocks an import. The check warns; the person decides.

## Approaches considered

1. **Pick from read lines (chosen).** Below the preview, list the statement's other lines that carry
   amounts; the person clicks an amount and says what it is. Works on the text already read, no new library.
2. Draw on the page: render the page with a PDF viewer and draw a box. Closest to what people see, but adds
   a viewer to the app, much more work, and boxes drift when a bank moves things.
3. Type the labels: simplest, but easy to mistype and gives no help finding the figure.

## The figures

| Figure | Needed |
|---|---|
| Total amount due | yes (a layout without it is not saved) |
| Previous balance | optional |
| Payments & credits | optional |
| Purchases & charges | optional |
| Minimum amount due | optional (shown only, not checked) |

Checks, each shown only when its figures are present, with a tolerance of 0.01. They use every row the
statement gave, as read (including rows marked as already in the books, and before anyone unticks or edits a
row), because the statement's totals count all of them:
- read charges (positive rows) = Purchases & charges
- read credits (negative rows, as a positive figure) = Payments & credits
- Previous balance − Payments & credits + Purchases & charges = Total amount due

Banks fold fees, interest or EMI amounts into different totals, so a difference is explained in plain
words ("differs by ₹120.00 — fees or interest may be counted differently by your bank") and never blocks.

## How a figure is found

The reader today joins each printed line's pieces into one string and drops their positions. It changes
to keep, for each line, its pieces left to right with their horizontal positions (through the isolated
worker as now); transaction parsing keeps working on the joined text. A tagged figure is stored as an
**anchor**:

- `label`: the words of the label piece (lower-cased, digits and currency signs removed, at most 60
  characters), e.g. "total amount due";
- `where`: `same_line` (the amount is on the label's line, after it) or `below` (the amount is on the next
  line, under the label — banks that print a row of headings over a row of values);
- for `same_line`, which amount after the label (1st, 2nd…); for `below`, the amount whose position is
  closest to the label's.

When tagging, the person clicks an amount; CountPanda proposes the anchor (the words before it on the same
line, or the heading above it) and shows the label words that will be saved; the person can trim them.

Reading with a layout: find the first line that is not a transaction line and contains the anchor's label
(whole words, case-insensitive), and take the amount as described. Amounts are parsed with the reader's
own amount rule (commas, lakh grouping, CR, minus, brackets). A figure not found is shown as "not found on
this statement". One statement is one card in one currency; statements covering several cards are out of
scope.

## Where the lines come from

The preview is stateless and keeps nothing. For a PDF it now also returns the statement's other lines that
carry an amount (not transaction lines), at most 200, each as its pieces with positions. They go only to
the browser of the person importing — the same person who already sees the rows — and are never stored.
Teaching works on that response; no second upload and no second password.

## Data

New table `statement_layout`:
- `id`, `name` (e.g. "ICICI Amazon Pay card", typed by the person), `bank` (free text),
- `anchors` JSONB: `{figure: {label, where, index}}`,
- `household_id` (the organisation; NULL for a shared layout),
- `status`: `private` | `offered` | `shared` | `declined` | `withdrawn`,
- `source_id` (a shared layout points to the offered one it came from), `created_by`, timestamps,
  `decided_at`, `admin_note` (why declined, shown to the owner).

Row-level security: an organisation reads its own rows and every `shared` row (NULL organisation); it
writes only its own. A product admin is a claim in the sign-in token, not a database role, so: the admin's
list of offered layouts is read through the existing read-only system session, and Share, Decline and
Withdraw go through that same system role, granted INSERT and UPDATE on this one table only (no DELETE),
and the API uses it only after checking the claim. There is never a general bypass.

States: `private` → `offered` (owner offers; owner can withdraw back to `private`) → admin Share (the
offered row becomes `private` again and a new `shared` copy is made, with `source_id` pointing to it) or
Decline (`declined`, with the note; the owner can edit and offer again). Editing an offered layout
withdraws the offer first. The shared copy is separate: later edits to the private one never change it,
and deleting the private one leaves it (its `source_id` is cleared). Only the admin edits or withdraws a
shared layout; an admin edit applies to every card that uses it (that is the point: a fix reaches
everyone). Withdrawing a shared layout marks it `withdrawn`: it leaves every list and suggestion, and a card that used it shows "This layout was withdrawn; choose another" with no checks (the admin path never writes into other organisations' cards).

Card details gain `statement_layout_id` (like the saved statement password). Deleting a layout clears it
from cards. A shared layout stays usable if the offering organisation deletes its own copy.

## Screens

- **Import preview (PDF only):** a "Statement totals" panel.
  - With a layout: the figures found and each check as "matches" / "differs by …"; "Change layout".
  - Without: suggested layouts (every label found; own layouts first, then the ones that find the most
    figures; at most 3), a picker of own and shared layouts, and "Teach this
    statement" which opens the tagging list. Saving asks for a name and bank and stores it on the card.
- **Card details:** the chosen layout's name, with Change and Remove.
- **Layouts list** (owners and admins of the organisation): own layouts with Edit, Delete and
  "Offer to everyone" (status `offered`; can be withdrawn while waiting); declined ones show the admin note.
- **Platform admin (product admin area, next to Sign-ups):** offered layouts showing name, bank and the
  label words only — no organisation details beyond its name — with Share and Decline (with a note).
  Shared layouts can be edited or withdrawn there.

## Permissions

- Teaching, editing and deleting layouts, and offering them: people who can manage accounts
  (`account.manage`). Picking a layout for an import: anyone who can import.
- Support (read-only access) cannot create, change or offer layouts.

## Privacy and honesty

- Nothing from the statement is stored except the label words the person saves; amounts are read again
  from each statement and never kept.
- Privacy notice, same release: when you offer a layout, the CountPanda administrator sees its name, bank
  and label words, and once shared every CountPanda user can pick it; it holds no amounts.
- Claims on the site (landing, help) mention the check only once it works.

## Calls made by Claude (2026-12-27), for the owner to check

- Lines for teaching come in the preview response (capped at 200, never stored), not a second upload.
- The reader is changed to keep piece positions; this is the largest part of the work.
- Checks count every row read, before unticking or editing.
- Sharing makes a separate copy; admin edits reach every card using it; withdrawing marks it withdrawn and cards ask for another.
- Suggestions: own layouts first, then most figures found, at most 3; summary labels are matched only on
  non-transaction lines.

## Left to the builder

- The exact admin write path for shared rows (constraint above).
- Wording of the panel, matching how other Import messages are written.
- Whether suggestions run on every preview or only when the card has no layout (performance: anchors are
  few, lines are hundreds — either is fine).

## Testing notes

- Fixture PDFs with a same-line summary and a headings-over-values summary (home-made, no real data).
- Tagging stores no digits; a layout with a name or number in a label is cleaned.
- RLS: another organisation cannot read a private or offered layout; everyone reads a shared one.
- The owner's real ICICI statement is checked locally by the owner (counts only), as with the PDF import.

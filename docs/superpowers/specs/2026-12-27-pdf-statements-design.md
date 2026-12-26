# Importing credit card statements as PDF (short design)

**Why.** Card issuers in India send monthly statements as PDF, often password-protected. Import today reads
only CSV, OFX/QFX and QIF; a PDF is treated as CSV and fails with "Could not read that file". The owner
wants to import the PDF the bank sends, without converting it first.

**Decided with the owner (2026-12-26).**
- Password: a statement password can be saved on the card account; if none is saved (or it is wrong), the
  import asks for it in a popup; an unlocked PDF imports with no password at all.
- The owner allowed reading their own ICICI Amazon Pay statement to learn the layout. Nothing from it goes
  into the code: tests use a made-up statement with the same layout and invented figures.

**Design.**
1. Import accepts `.pdf` for **card accounts only** (kind card); for other accounts it says PDFs are read only
   for credit card statements and which files to download instead. (A bank statement's running-balance column
   would be misread as the amount.)
2. Reading: text is taken from each page with pdfplumber (MIT, new dependency). A transaction line starts with
   a date (`dd/mm/yyyy`, `dd-mm-yyyy`, `dd/mm/yy`, `dd Mon yyyy`) and ends with an amount, optionally marked
   `CR` (payment or refund; anything else is a charge). A long number right after the date is kept as the
   reference; numbers between the description and the amount (reward points, international amount) are
   dropped. Rows then go through the existing preview: duplicates, rules, confirm.
3. Lines that start with a date but cannot be read are listed in the preview ("2 lines could not be read")
   with their text, so nothing is lost silently.
4. A PDF with no text (a scanned picture) is refused with a plain message. No OCR, no outside service.
5. Limits: 10 MB and 50 pages; reading runs in a worker thread with a time limit, so a hostile file cannot
   tie up the server.
6. Statement password on the card account: set and removed in the card's details by people who manage
   accounts; stored encrypted with the organisation's key (as vault values are); never sent back to the
   browser (the screen shows only "saved", with Replace and Remove); saving and removing are recorded in
   the log. Used by the server to open a locked PDF imported into that card.
7. When the file is locked and there is no saved password, or it is wrong, the server answers "password
   needed" and the screen asks in a popup. The typed password opens that one file and is not kept, unless
   the person ticks "Save on this card" (only offered to people who manage accounts).
8. The statement file itself is not stored (as today).
9. Privacy notice, same release: statement passwords are kept encrypted and never shown; the encrypted list
   grows to private amounts, vault values and statement passwords.

**Non-goals.** Bank-account PDFs, OCR, filling the card's statement and due days from the statement, other
banks' quirks beyond the line rule (fixed when someone reports one).

**Approaches considered (reading).** A line rule for all card statements (chosen: one rule covers most Indian
card layouts, unreadable lines are shown); a template per bank (accurate but needs a sample for each bank);
OCR or AI (rejected: the privacy notice promises no AI, and it would send statements elsewhere).

**Left to the builder.** Exact regexes, fixture generation, where the reader lives.

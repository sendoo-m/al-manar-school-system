---
name: school-flow-test
description: Run the end-to-end check of the school system — automated tests, the URL smoke crawl, and the main business flows (student → fees → payment → treasury → books). Use after any change to payments, treasury, students or inventory, or before a release.
disable-model-invocation: true
---

# School flow test

Verify that the internal apps are still wired together correctly.

## Steps

1. **Never test on the real database.** Work on a copy:
   ```bash
   cp db.sqlite3 /tmp/flow-test.sqlite3
   export SQLITE_PATH=/tmp/flow-test.sqlite3
   ```
2. Static checks:
   ```bash
   python manage.py check
   python manage.py makemigrations --check --dry-run
   ```
3. Automated tests (they create their own empty test DB):
   ```bash
   python manage.py test
   ```
4. Smoke crawl of every page as a superuser (reports any 500 / exception):
   ```bash
   python manage.py smoke_check
   ```
5. If the Playwright MCP server is available, run the server on the copy
   (`python manage.py runserver 8000`) and walk the main flow in the browser:
   - add a student (with an Egyptian national ID) → confirm birth date / gender were extracted
   - open the student's fees → record a payment → print the receipt
   - open the treasury → confirm the payment appears as an income transaction and the balance changed
   - distribute books to the student → confirm stock decreased
6. Report: each step ✅/❌, with the failing URL, traceback location (file:line) and a proposed fix.

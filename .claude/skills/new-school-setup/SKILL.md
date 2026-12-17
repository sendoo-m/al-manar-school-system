---
name: new-school-setup
description: Prepare a fresh, branded installation of the system for a new client school (sale/rental) — clean database, school name/logo, admin account, academic year, and production .env.
disable-model-invocation: true
argument-hint: "<school name in Arabic> [school name in English]"
---

# New school setup

Set up a new installation for: **$ARGUMENTS**

1. Create a new working folder (do not reuse another school's `db.sqlite3`).
2. Create `.env` from `.env.example`:
   - `DJANGO_DEBUG=False`
   - a fresh `DJANGO_SECRET_KEY`
     (`python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`)
   - `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` for the school's domain
   - `SQLITE_PATH` pointing at the new school's database (or PostgreSQL settings)
3. Build the empty database and the school identity:
   ```bash
   python manage.py migrate
   python manage.py setup_school --name "<Arabic name>" --name-en "<English name>"
   python manage.py createsuperuser
   python manage.py collectstatic --noinput
   ```
4. Ask the user for the logo, then upload it from «إعدادات النظام» (System settings).
   Name and logo then appear automatically across the whole system (sidebar, page titles, receipts).
5. Run the `school-flow-test` skill against the new database.
6. Hand over a short checklist: URL, admin username, where to change fees, how backups are taken.

Never copy students, payments or users from another school.

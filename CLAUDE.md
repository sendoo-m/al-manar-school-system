# School Management System — notes for Claude

Django 5.2 school-management system (Arabic, RTL, Bootstrap 5). Built for Al-Manar school,
now white-label: the school name/logo come from `school_settings.SystemSettings`.

## Apps
| App | Purpose |
|---|---|
| `students` | Students, classrooms, archive, Egyptian national-ID parsing, roles |
| `payments` | Tuition (`Tuition`), payment records (`PaymentRecord`), discounts, receipts |
| `treasury_management` | Treasuries, transactions, daily expenses, approvals, backups |
| `books_inventory` | Books, notebooks, supplies, suppliers, distribution to students |
| `school_settings` | `SystemSettings`, academic years, fees, discounts, roles |
| `report`, `home` | Unified reports and dashboards (read from all apps above) |
| `account` | Custom user model `account.User` |
| `core` | Branding cache, `smoke_check` and `setup_school` commands |

`home` and `report` read from every other app: renaming a field in one app breaks them,
so grep for cross-app imports before renaming anything.

## Commands
```bash
pip install -r requirements.txt
cp .env.example .env                       # settings come from env / .env
python manage.py migrate
python manage.py test                      # unit + cross-app flow tests
python manage.py smoke_check               # opens every page as superuser, reports 500s
python manage.py setup_school --name "..." # brand a new installation
```

## Rules
- Never run tests, `smoke_check` or experiments against the committed `db.sqlite3`
  (demo data). Copy it and set `SQLITE_PATH=/tmp/copy.sqlite3`.
- Money is `Decimal`, never float. Treasury balance changes go through the model/service
  methods inside `transaction.atomic()`.
- Never hardcode the school name in templates: use `{{ SCHOOL_NAME }}` / `{{ SCHOOL.logo_url }}`
  (from `LYS_schoolapp/context_processors.py`).
- Finance access: superusers are trusted unless `TRUSTED_ADMIN_USERNAMES` is set
  (`core/permissions.py`). Non-superusers need an active system role to log in.
- Static assets are vendored in `static/vendor/` (works offline); shared look is
  `static/css/theme.css` + `static/js/theme.js` — don't add CDN links.
- `/admin/` is English, the main site Arabic. Model labels keep the Arabic text as msgid
  (`gettext_lazy`) with English in `<app>/locale/en`. After adding labels run
  `python tools/i18n/wrap_strings.py <app>/models.py` then `python tools/i18n/build_po.py <app> --missing`
  and translate (`--apply file.json`). Admin-only strings in admin.py are written in English directly.
  Financial records are read-only in the admin once approved — use the Approve/Cancel actions.
- Use `logging.getLogger(__name__)`, not `print`, for errors.
- UI text is Arabic; keep templates RTL and extend the app's `base.html`.
- After touching payments/treasury/students/inventory, run the `school-flow-test` skill.

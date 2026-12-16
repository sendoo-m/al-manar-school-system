"""
فحص سريع لكل صفحات النظام: يفتح كل رابط كمدير نظام ويبلّغ عن أي خطأ 500.

الاستخدام:
    python manage.py smoke_check              # كل الروابط
    python manage.py smoke_check --prefix treasury/
كل الطلبات تُنفّذ داخل transaction يتم التراجع عنها، فلا تتغير البيانات.
"""
import re
import traceback

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client
from django.test.utils import override_settings
from django.urls import URLResolver, get_resolver

SKIP_WORDS = ('delete', 'logout', 'backup', 'restore', 'reset', 'clear', 'export', 'import', 'download')
PARAM_RE = re.compile(r'<(?:(\w+):)?(\w+)>')


def _walk(resolver, prefix='', namespace=None):
    for pattern in resolver.url_patterns:
        if isinstance(pattern, URLResolver):
            yield from _walk(pattern, prefix + str(pattern.pattern), pattern.namespace or namespace)
        else:
            name = f'{namespace}:{pattern.name}' if namespace and pattern.name else pattern.name
            yield prefix + str(pattern.pattern), name or ''


def _model_index():
    index = {}
    for model in apps.get_models():
        index.setdefault(model.__name__.lower(), model)
    return index


class Command(BaseCommand):
    help = 'يفتح كل صفحات النظام ويبلّغ عن الأخطاء (بدون تعديل البيانات)'

    def add_arguments(self, parser):
        parser.add_argument('--prefix', default='', help='فحص الروابط التي تبدأ بهذا المسار فقط')
        parser.add_argument('--include-unsafe', action='store_true',
                            help='فحص روابط الحذف/التصدير/النسخ الاحتياطي أيضاً')

    def _guess_pk(self, param, url_name, models):
        base = param.lower()
        for suffix in ('_id', '_pk', 'id', 'pk'):
            if base.endswith(suffix) and base != suffix:
                base = base[: -len(suffix)]
                break
        candidates = []
        if base not in ('id', 'pk'):
            candidates.append(base.replace('_', ''))
        # edit_supplier / supplier_detail / account_category_detail → supplier, accountcategory
        words = [w for w in url_name.split(':')[-1].split('_')
                 if w not in ('edit', 'detail', 'update', 'view', 'ajax', 'api', 'print', 'toggle', 'details')]
        for size in range(len(words), 0, -1):
            for start in range(0, len(words) - size + 1):
                candidates.append(''.join(words[start:start + size]))
        for cand in candidates:
            for key in (cand, cand.rstrip('s')):
                model = models.get(key)
                if model is not None:
                    obj = model._default_manager.order_by('pk').first()
                    if obj is not None:
                        return str(obj.pk)
        return '1'

    def handle(self, *args, **opts):
        user = get_user_model().objects.filter(is_superuser=True, is_active=True).first()
        if user is None:
            raise CommandError('لا يوجد مستخدم superuser نشط — أنشئ واحداً بـ createsuperuser')

        models = _model_index()
        client = Client(raise_request_exception=True)
        client.force_login(user)
        checked, errors = 0, []

        with override_settings(ALLOWED_HOSTS=['*'], DEBUG=False):
            for route, name in _walk(get_resolver()):
                if route.startswith('admin/') or '(?P' in route or not route.startswith(opts['prefix']):
                    continue
                if not opts['include_unsafe'] and any(w in route.lower() for w in SKIP_WORDS):
                    continue
                url = '/' + PARAM_RE.sub(
                    lambda m: (
                        '00000000-0000-0000-0000-000000000000' if m.group(1) == 'uuid'
                        else self._guess_pk(m.group(2), name, models)
                        if (m.group(1) == 'int' or 'id' in m.group(2) or 'pk' in m.group(2))
                        else 'x'
                    ),
                    route,
                )
                checked += 1
                try:
                    with transaction.atomic():
                        response = client.get(url)
                        transaction.set_rollback(True)
                    if response.status_code >= 500:
                        errors.append((url, name, f'HTTP {response.status_code}', ''))
                except Exception as exc:  # noqa: BLE001 — نريد كل الأخطاء
                    frames = [f for f in traceback.extract_tb(exc.__traceback__)
                              if str(settings.BASE_DIR) in f.filename and 'site-packages' not in f.filename
                              and 'core/management' not in f.filename]
                    where = f'{frames[-1].filename.replace(str(settings.BASE_DIR) + "/", "")}:{frames[-1].lineno}' if frames else ''
                    errors.append((url, name, f'{type(exc).__name__}: {str(exc)[:160]}', where))

        for url, name, err, where in errors:
            self.stdout.write(self.style.ERROR(f'✗ {url}  [{name}]  {err}  {where}'))
        summary = f'تم فحص {checked} رابط — أخطاء: {len(errors)}'
        if errors:
            raise CommandError(summary)
        self.stdout.write(self.style.SUCCESS(f'✓ {summary}'))

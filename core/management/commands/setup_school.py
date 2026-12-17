"""
تجهيز هوية مدرسة جديدة (White-label) بعد migrate.

    python manage.py setup_school --name "مدرسة النور" --name-en "Al-Noor School" \
        --phone 0123456789 --email info@alnoor.edu --address "القاهرة"
"""
from django.core.management.base import BaseCommand

from LYS_schoolapp.context_processors import clear_school_branding_cache


class Command(BaseCommand):
    help = 'ضبط اسم المدرسة وبيانات الاتصال والعملة لنسخة جديدة من النظام'

    def add_arguments(self, parser):
        parser.add_argument('--name', required=True, help='اسم المدرسة بالعربية')
        parser.add_argument('--name-en', default='', help='اسم المدرسة بالإنجليزية')
        parser.add_argument('--phone', default='')
        parser.add_argument('--email', default='')
        parser.add_argument('--address', default='')
        parser.add_argument('--currency-symbol', default='ج.م')
        parser.add_argument('--currency-name', default='جنيه مصري')

    def handle(self, *args, **opts):
        from school_settings.models import SystemSettings

        obj = SystemSettings.objects.first() or SystemSettings()
        obj.school_name = opts['name']
        obj.school_name_en = opts['name_en'] or opts['name']
        obj.school_phone = opts['phone']
        obj.school_email = opts['email']
        obj.school_address = opts['address']
        obj.currency_symbol = opts['currency_symbol']
        obj.currency_name = opts['currency_name']
        obj.save()

        try:
            from payments.models import PaymentSettings

            for ps in PaymentSettings.objects.all():
                ps.school_name_ar = obj.school_name
                ps.school_name_en = obj.school_name_en
                ps.save()
        except Exception:  # إعدادات المدفوعات اختيارية
            pass

        clear_school_branding_cache()
        self.stdout.write(self.style.SUCCESS(f'✓ تم ضبط هوية المدرسة: {obj.school_name}'))

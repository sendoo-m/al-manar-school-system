from django.core.management.base import BaseCommand

from payments.treasury_sync import post_payment_record, unsynced_records


class Command(BaseCommand):
    help = 'ترحيل سجلات الدفع التي لم تُسجَّل في الخزينة بعد (آمن للتشغيل أكثر من مرة).'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='عرض العدد فقط بدون ترحيل')

    def handle(self, *args, **options):
        records = list(unsynced_records())
        self.stdout.write(f'سجلات دفع غير مرحّلة: {len(records)}')
        if options['dry_run']:
            return
        done = sum(1 for record in records if post_payment_record(record))
        self.stdout.write(self.style.SUCCESS(f'تم ترحيل {done} من {len(records)} سجل.'))

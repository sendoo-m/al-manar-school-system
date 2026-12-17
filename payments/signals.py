"""إشارات تربط سجلات الدفع بالخزينة تلقائياً (انظر payments/treasury_sync.py)."""
from django.db import transaction as db_transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import PaymentRecord
from .treasury_sync import cancel_payment_record, post_payment_record, treasury_entries_kept


@receiver(post_save, sender=PaymentRecord, dispatch_uid='payments_record_to_treasury')
def payment_record_saved(sender, instance, raw=False, **kwargs):
    if raw:  # تحميل fixtures
        return
    post_payment_record(instance)


@receiver(post_delete, sender=PaymentRecord, dispatch_uid='payments_record_deleted_treasury')
def payment_record_deleted(sender, instance, **kwargs):
    if treasury_entries_kept():  # أرشفة طالب: المال المحصّل يبقى في الخزينة
        return
    record_id, user = instance.pk, instance.payment_user
    db_transaction.on_commit(lambda: cancel_payment_record(record_id, user))

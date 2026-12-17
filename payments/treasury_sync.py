"""
ربط مدفوعات الطلاب بالخزينة.

كل سجل دفع (PaymentRecord) يقابله عملية إيراد معتمدة واحدة في الخزينة
(treasury_management.Transaction) مربوطة عن طريق related_model/related_id.

- عند إنشاء سجل دفع  → تُنشأ عملية إيراد وتُحدّث أرصدة الخزنة والحساب.
- عند تعديل مبلغ/طريقة الدفع → تُلغى العملية القديمة (عكس الأرصدة) وتُنشأ عملية جديدة.
- عند حذف سجل الدفع (أو حذف القسط/الطالب) → تُلغى العملية مع ذكر السبب.

فشل الربط لا يوقف تسجيل الدفعة نفسها، لكنه يُسجَّل في اللوج حتى يمكن
إعادة المزامنة لاحقاً بالأمر: python manage.py sync_payments_to_treasury
"""
import logging
import threading
from contextlib import contextmanager
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction as db_transaction
from django.db.models import Q

logger = logging.getLogger(__name__)

RELATED_MODEL = 'PaymentRecord'

# نوع المصروف في المدفوعات → (مصدر العملية في الخزينة, أكواد حساب الإيراد بالترتيب)
FEE_TYPE_MAP = {
    'TUITION': ('STUDENT_FEES', ['REV-STUDENT-FEES', '4001']),
    'REGISTRATION': ('STUDENT_FEES', ['REV-STUDENT-FEES', '4001']),
    'BOOKS': ('BOOKS_SALES', ['REV-BOOKS']),
    'UNIFORMS': ('UNIFORM_SALES', ['REV-UNIFORM']),
    'TRANSPORT': ('BUS_FEES', ['REV-BUS', '4002']),
    'MEALS': ('OTHER_INCOME', ['4003']),
    'ACTIVITIES': ('ACTIVITY_FEES', ['REV-ACTIVITIES', 'REV-ACTIVITY', '4004']),
    'OTHER': ('OTHER_INCOME', ['REV-OTHER']),
}

PAYMENT_METHOD_MAP = {
    'cash': 'CASH',
    'transfer': 'BANK_TRANSFER',
    'card': 'CREDIT_CARD',
    'check': 'CHECK',
}


def _get_treasury():
    from treasury_management.models import Treasury

    code = getattr(settings, 'PAYMENTS_TREASURY_CODE', 'MAIN')
    qs = Treasury.objects.filter(is_active=True)
    return qs.filter(code=code).first() or qs.order_by('id').first()


def _get_revenue_account(fee_type):
    from treasury_management.models import Account

    source_type, codes = FEE_TYPE_MAP.get(fee_type or 'TUITION', FEE_TYPE_MAP['OTHER'])
    revenue = Account.objects.filter(is_active=True, category__category_type='REVENUE')
    for code in codes + ['REV-STUDENT-FEES', '4001', 'REV-OTHER']:
        account = revenue.filter(code=code).first()
        if account:
            return source_type, account
    return source_type, revenue.order_by('id').first()


def _resolve_user(payment_user):
    User = get_user_model()
    name = (payment_user or '').strip()
    user = None
    if name:
        user = User.objects.filter(username=name).first()
        if user is None:
            parts = name.split(' ', 1)
            if len(parts) == 2:
                user = User.objects.filter(first_name=parts[0], last_name=parts[1]).first()
    return user or User.objects.filter(is_superuser=True).order_by('id').first() or User.objects.order_by('id').first()


def get_active_transaction(record_id):
    from treasury_management.models import Transaction

    return Transaction.objects.filter(
        related_model=RELATED_MODEL, related_id=record_id, is_cancelled=False
    ).first()


def _cancel(trx, reason, user):
    try:
        trx.cancel(reason=reason, user=user)
    except Exception:  # noqa: BLE001
        logger.exception('تعذر إلغاء عملية الخزينة %s', trx.pk)


def post_payment_record(record):
    """إنشاء/تحديث عملية الإيراد المقابلة لسجل الدفع. ترجع العملية أو None."""
    from treasury_management.models import Transaction

    amount = Decimal(record.amount_paid or 0)
    tuition = record.tuition
    user = _resolve_user(record.payment_user)
    method = PAYMENT_METHOD_MAP.get(record.payment_method, 'OTHER')

    existing = get_active_transaction(record.pk)
    if existing and existing.amount == amount and existing.payment_method == method:
        return existing

    treasury = _get_treasury()
    source_type, account = _get_revenue_account(tuition.fee_type)
    if treasury is None or account is None or user is None:
        logger.warning(
            'لم يتم ترحيل الدفعة %s للخزينة: لا توجد خزنة نشطة أو حساب إيرادات أو مستخدم.', record.pk
        )
        return None

    try:
        with db_transaction.atomic():
            if existing:
                _cancel(existing, f'تعديل سجل الدفع رقم {record.pk}', user)
            if amount <= 0:
                return None
            student = tuition.student
            description = (
                f'دفعة {tuition.get_fee_type_display()} - قسط #{tuition.installment_number}'
                f' - الطالب: {getattr(student, "name", "")}'
            )
            trx = Transaction.objects.create(
                transaction_type='INCOME',
                source_type=source_type,
                # نمرر المعرّفات فقط حتى تُقرأ الأرصدة من قاعدة البيانات بعد أي إلغاء سابق
                treasury_id=treasury.pk,
                account_id=account.pk,
                amount=amount,
                description=description,
                payment_method=method,
                reference_number=(tuition.receipt_number or '')[:50],
                notes=record.notes or '',
                related_model=RELATED_MODEL,
                related_id=record.pk,
                academic_year=tuition.academic_year,
                created_by=user,
            )
            trx.approve(user)
            return trx
    except Exception:  # noqa: BLE001
        logger.exception('فشل ترحيل سجل الدفع %s إلى الخزينة', record.pk)
        return None


def cancel_payment_record(record_id, payment_user='', reason=None):
    trx = get_active_transaction(record_id)
    if trx:
        _cancel(trx, reason or f'حذف سجل الدفع رقم {record_id}', _resolve_user(payment_user))


def unsynced_records():
    """سجلات الدفع التي ليس لها عملية خزينة نشطة."""
    from payments.models import PaymentRecord
    from treasury_management.models import Transaction

    linked = Transaction.objects.filter(
        related_model=RELATED_MODEL, is_cancelled=False
    ).values_list('related_id', flat=True)
    return PaymentRecord.objects.filter(~Q(pk__in=linked)).select_related('tuition', 'tuition__student')


_state = threading.local()


@contextmanager
def keep_treasury_entries():
    """
    حذف سجلات الدفع داخل هذا السياق لا يلغي قيودها في الخزينة.

    يُستخدم عند أرشفة الطالب: المال تم تحصيله فعلاً ويجب أن يبقى في الخزينة،
    بينما حذف دفعة مُدخلة بالخطأ (خارج هذا السياق) يعكس القيد كالمعتاد.
    """
    previous = getattr(_state, 'keep', False)
    _state.keep = True
    try:
        yield
    finally:
        _state.keep = previous


def treasury_entries_kept():
    return getattr(_state, 'keep', False)


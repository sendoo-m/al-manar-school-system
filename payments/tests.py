from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from core.tests.factories import TreasurySetup, make_academic_year, make_student, make_superuser
from payments.models import PaymentRecord, Tuition
from treasury_management.models import Transaction

# المدفوعات (مثل الخزينة) لا تسمح إلا لمديري النظام الموثوقين بالاسم
# (TRUSTED_ADMIN_USERNAMES في payments/decorators.py)، لذلك نستخدم المستخدم 'admin'.
TRUSTED_ADMIN = 'admin'


def linked_transactions(record):
    return Transaction.objects.filter(related_model='PaymentRecord', related_id=record.pk)


class PaymentToTreasuryTests(TestCase):
    """كل دفعة طالب يجب أن تظهر مرة واحدة كإيراد معتمد في الخزينة."""

    def setUp(self):
        self.user = make_superuser(username=TRUSTED_ADMIN)
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.year = make_academic_year()
        self.student = make_student()
        self.tuition = Tuition.objects.create(
            student=self.student, academic_year=self.year, fee_type='TUITION',
            installment_number=1, amount_tuition=Decimal('2000'),
        )

    def pay(self, amount, method='cash'):
        return PaymentRecord.objects.create(
            tuition=self.tuition, amount_paid=Decimal(amount), payment_method=method,
            payment_user=self.user.username,
        )

    def test_payment_creates_one_approved_income_transaction(self):
        record = self.pay('500')
        trx = linked_transactions(record).get()
        self.assertTrue(trx.is_approved)
        self.assertFalse(trx.is_cancelled)
        self.assertEqual(trx.transaction_type, 'INCOME')
        self.assertEqual(trx.source_type, 'STUDENT_FEES')
        self.assertEqual(trx.account, self.t.revenue_account)
        self.assertEqual(trx.amount, Decimal('500'))
        self.assertEqual(self.t.balance, Decimal('1500'))

    def test_resaving_without_changes_does_not_duplicate(self):
        record = self.pay('500')
        record.notes = 'ملاحظة'
        record.save()
        self.assertEqual(linked_transactions(record).count(), 1)
        self.assertEqual(self.t.balance, Decimal('1500'))

    def test_editing_amount_reverses_and_reposts(self):
        record = self.pay('500')
        record.amount_paid = Decimal('800')
        record.save()
        active = linked_transactions(record).filter(is_cancelled=False)
        self.assertEqual(active.count(), 1)
        self.assertEqual(active.get().amount, Decimal('800'))
        self.assertEqual(linked_transactions(record).filter(is_cancelled=True).count(), 1)
        self.assertEqual(self.t.balance, Decimal('1800'))

    def test_deleting_record_reverses(self):
        record = self.pay('500')
        with self.captureOnCommitCallbacks(execute=True):
            record.delete()
        self.assertFalse(Transaction.objects.filter(related_model='PaymentRecord', is_cancelled=False).exists())
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_cancel_installment_view_reverses_treasury(self):
        self.pay('500')
        self.pay('300')
        self.assertEqual(self.t.balance, Decimal('1800'))
        self.client.force_login(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('payments:delete_installment', args=[self.tuition.pk]), {'reason': 'استرداد'})
        self.tuition.refresh_from_db()
        self.assertEqual(self.tuition.payment_status, 'CANCELLED')
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_payment_without_treasury_still_saves(self):
        Transaction.objects.all().delete()
        self.t.treasury.delete()
        record = self.pay('100')
        self.assertTrue(PaymentRecord.objects.filter(pk=record.pk).exists())
        self.assertFalse(linked_transactions(record).exists())


class RecordPaymentAjaxTests(TestCase):
    def setUp(self):
        self.user = make_superuser(username=TRUSTED_ADMIN)
        self.t = TreasurySetup()
        make_academic_year()
        self.student = make_student()
        self.client.force_login(self.user)
        self.url = reverse('payments:record_payment_ajax')

    def test_success_returns_receipt_link_and_posts_to_treasury(self):
        response = self.client.post(self.url, {
            'student_id': self.student.pk, 'amount_paid': '150', 'payment_method': 'cash',
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        tuition = Tuition.objects.get(student=self.student)
        self.assertEqual(data['data']['receipt_url'], reverse('payments:receipt', kwargs={'pk': tuition.pk}))
        self.assertEqual(data['data']['installment_number'], 1)
        self.assertEqual(self.t.balance, Decimal('150'))
        self.assertEqual(self.client.get(data['data']['receipt_url']).status_code, 200)

    def test_rejects_zero_amount(self):
        response = self.client.post(self.url, {'student_id': self.student.pk, 'amount_paid': '0'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Tuition.objects.exists())

    def test_rejects_bad_amount(self):
        response = self.client.post(self.url, {'student_id': self.student.pk, 'amount_paid': 'abc'})
        self.assertEqual(response.status_code, 400)

    def test_unknown_student(self):
        response = self.client.post(self.url, {'student_id': 999999, 'amount_paid': '10'})
        self.assertEqual(response.status_code, 404)

    def test_second_payment_gets_next_installment_number(self):
        for _ in range(2):
            self.client.post(self.url, {'student_id': self.student.pk, 'amount_paid': '100'})
        self.assertEqual(
            sorted(Tuition.objects.filter(student=self.student).values_list('installment_number', flat=True)),
            [1, 2],
        )
        self.assertEqual(self.t.balance, Decimal('200'))


class SyncCommandTests(TestCase):
    def test_sync_posts_unsynced_records(self):
        from django.core.management import call_command

        user = make_superuser()
        student = make_student()
        tuition = Tuition.objects.create(student=student, installment_number=1, amount_tuition=Decimal('100'))
        # لا توجد خزنة وقت الدفع → لم يُرحَّل
        record = PaymentRecord.objects.create(
            tuition=tuition, amount_paid=Decimal('100'), payment_method='cash', payment_user=user.username,
        )
        self.assertFalse(linked_transactions(record).exists())
        t = TreasurySetup()
        call_command('sync_payments_to_treasury', verbosity=0)
        self.assertEqual(linked_transactions(record).filter(is_cancelled=False).count(), 1)
        self.assertEqual(t.balance, Decimal('100'))


class PaymentAccessTests(TestCase):
    @override_settings(TRUSTED_ADMIN_USERNAMES=['admin'])
    def test_untrusted_superuser_blocked_from_payments(self):
        self.client.force_login(make_superuser(username='owner'))
        response = self.client.get(reverse('payments:payments_home'))
        self.assertEqual(response.status_code, 302)

    def test_trusted_admin_can_open_payments(self):
        self.client.force_login(make_superuser(username=TRUSTED_ADMIN))
        self.assertEqual(self.client.get(reverse('payments:payments_home')).status_code, 200)


class PaymentsAdminTests(TestCase):
    """Admin payments keep the tuition, the receipts and the treasury in step."""

    def setUp(self):
        from django.utils import translation

        self.user = make_superuser(username=TRUSTED_ADMIN)
        self.client.force_login(self.user)
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.tuition = Tuition.objects.create(
            student=make_student(), academic_year=make_academic_year(), fee_type='TUITION',
            installment_number=1, amount_tuition=Decimal('2000'))
        translation.activate('en')
        self.addCleanup(translation.deactivate)

    def add_payment(self, amount):
        return self.client.post(reverse('admin:payments_paymentrecord_add'), {
            'tuition': self.tuition.pk, 'amount_paid': amount, 'payment_method': 'cash',
            'payment_user': '', 'notes': '',
        })

    def test_tuition_changelist_is_english(self):
        html = self.client.get(reverse('admin:payments_tuition_changelist')).content.decode()
        self.assertIn('Installments', html)
        self.assertIn('Pending', html)

    def test_admin_payment_updates_tuition_and_treasury(self):
        response = self.add_payment('500')
        self.assertEqual(response.status_code, 302)
        self.tuition.refresh_from_db()
        self.assertEqual(self.tuition.amount_paid, Decimal('500'))
        self.assertEqual(self.tuition.payment_status, 'PARTIALLY_PAID')
        self.assertEqual(self.t.balance, Decimal('1500'))

    def test_overpayment_rejected(self):
        response = self.add_payment('2500')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'exceeds what is left')
        self.assertFalse(PaymentRecord.objects.exists())
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_deleting_payment_reverses_treasury_and_tuition(self):
        self.add_payment('500')
        record = PaymentRecord.objects.get()
        with self.captureOnCommitCallbacks(execute=True):  # the treasury reversal runs on commit
            self.client.post(reverse('admin:payments_paymentrecord_delete', args=[record.pk]), {'post': 'yes'})
        self.tuition.refresh_from_db()
        self.assertEqual(self.tuition.amount_paid, Decimal('0'))
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_paid_amount_not_editable_and_paid_tuition_not_deletable(self):
        self.add_payment('500')
        url = reverse('admin:payments_tuition_change', args=[self.tuition.pk])
        self.assertNotIn('name="amount_paid"', self.client.get(url).content.decode())
        delete_url = reverse('admin:payments_tuition_delete', args=[self.tuition.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 403)


class StudentArchiveKeepsTreasuryTests(TestCase):
    """أرشفة طالب دفع مصروفاته لا يجب أن تُنقص رصيد الخزينة (المال تم تحصيله)."""

    def setUp(self):
        self.user = make_superuser(username=TRUSTED_ADMIN)
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.year = make_academic_year()
        self.student = make_student()
        tuition = Tuition.objects.create(
            student=self.student, academic_year=self.year, fee_type='TUITION',
            installment_number=1, amount_tuition=Decimal('2000'),
        )
        PaymentRecord.objects.create(tuition=tuition, amount_paid=Decimal('700'),
                                     payment_method='cash', payment_user=self.user.username)

    def test_archiving_student_keeps_collected_money(self):
        from students.models import ArchiveStudent, Student

        self.assertEqual(self.t.balance, Decimal('1700'))
        self.client.force_login(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('students:confirm_delete_student', args=[self.student.pk]))
        self.assertFalse(Student.objects.filter(pk=self.student.pk).exists())
        self.assertTrue(ArchiveStudent.objects.exists())
        self.assertEqual(self.t.balance, Decimal('1700'))

    def test_deleting_a_wrong_payment_still_reverses(self):
        with self.captureOnCommitCallbacks(execute=True):
            PaymentRecord.objects.get().delete()
        self.assertEqual(self.t.balance, Decimal('1000'))

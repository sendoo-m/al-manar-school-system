from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from core.tests.factories import TreasurySetup, make_superuser, make_treasury_admin, make_user
from treasury_management.models import DailyExpense, Transaction


class TransactionBalanceTests(TestCase):
    def setUp(self):
        self.user = make_superuser()
        self.t = TreasurySetup(opening=Decimal('1000'))

    def test_approve_income_raises_balance(self):
        trx = self.t.income('500', self.user, approve=False)
        self.assertEqual(self.t.balance, Decimal('1000'))
        trx.approve(self.user)
        self.assertTrue(trx.is_approved)
        self.assertEqual(self.t.balance, Decimal('1500'))
        self.t.revenue_account.refresh_from_db()
        self.assertEqual(self.t.revenue_account.current_balance, Decimal('500'))

    def test_double_approve_is_noop(self):
        trx = self.t.income('500', self.user)
        trx.approve(self.user)
        Transaction.objects.get(pk=trx.pk).approve(self.user)  # نسخة قديمة من الذاكرة
        self.assertEqual(self.t.balance, Decimal('1500'))

    def test_cancel_reverses_balance(self):
        trx = self.t.income('500', self.user)
        trx.cancel('خطأ إدخال', self.user)
        self.assertTrue(trx.is_cancelled)
        self.assertEqual(self.t.balance, Decimal('1000'))
        trx.cancel('مرة ثانية', self.user)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_cancelled_transaction_cannot_be_approved(self):
        trx = self.t.income('500', self.user, approve=False)
        trx.cancel('إلغاء', self.user)
        with self.assertRaises(ValidationError):
            trx.approve(self.user)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_expense_larger_than_balance_refused(self):
        trx = self.t.expense('5000', self.user)
        with self.assertRaises(ValidationError):
            trx.approve(self.user)
        trx.refresh_from_db()
        self.assertFalse(trx.is_approved)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_expense_lowers_balance(self):
        trx = self.t.expense('300', self.user)
        trx.approve(self.user)
        self.assertEqual(self.t.balance, Decimal('700'))

    def test_transaction_numbers_unique(self):
        a = self.t.income('1', self.user)
        b = self.t.income('2', self.user)
        self.assertNotEqual(a.transaction_number, b.transaction_number)


class TreasuryViewTests(TestCase):
    def setUp(self):
        self.user = make_treasury_admin()
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.client.force_login(self.user)

    def test_approve_and_cancel_views(self):
        trx = self.t.income('200', self.user, approve=False)
        self.client.post(reverse('treasury_management:approve_transaction', args=[trx.pk]))
        self.assertEqual(self.t.balance, Decimal('1200'))
        self.client.post(reverse('treasury_management:approve_transaction', args=[trx.pk]))
        self.assertEqual(self.t.balance, Decimal('1200'))
        self.client.post(
            reverse('treasury_management:cancel_transaction', args=[trx.pk]),
            {'reason': 'اختبار', 'cancellation_reason': 'اختبار'},
        )
        trx.refresh_from_db()
        self.assertTrue(trx.is_cancelled)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_expense_view_refuses_overdraft(self):
        trx = self.t.expense('999999', self.user)
        self.client.post(reverse('treasury_management:approve_transaction', args=[trx.pk]))
        trx.refresh_from_db()
        self.assertFalse(trx.is_approved)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_daily_expense_creates_approved_transaction_and_lowers_balance(self):
        response = self.client.post(reverse('treasury_management:add_expense'), {
            'category': self.t.expense_category.pk, 'expense_type': 'SUPPLIES',
            'description': 'أقلام', 'amount': '50', 'treasury': self.t.treasury.pk,
            'expense_date': '2026-12-02', 'vendor_name': '', 'invoice_number': '', 'notes': '',
        })
        self.assertIn(response.status_code, (200, 302))
        expense = DailyExpense.objects.get()
        self.assertTrue(expense.is_approved)
        self.assertIsNotNone(expense.transaction_id)
        self.assertTrue(expense.transaction.is_approved)
        self.assertEqual(self.t.balance, Decimal('950'))

    def test_daily_expense_approve_model(self):
        trx = self.t.expense('100', self.user)
        expense = DailyExpense.objects.create(
            category=self.t.expense_category, expense_type='SUPPLIES', description='ورق',
            amount=Decimal('100'), transaction=trx, created_by=self.user,
        )
        expense.approve(self.user)
        expense.approve(self.user)
        self.assertTrue(expense.is_approved)
        self.assertEqual(self.t.balance, Decimal('900'))

    def test_dashboard_renders(self):
        self.assertEqual(self.client.get(reverse('treasury_management:dashboard')).status_code, 200)


class TreasuryAccessTests(TestCase):
    def setUp(self):
        TreasurySetup()

    def test_user_without_treasury_group_is_blocked(self):
        self.client.force_login(make_user())
        response = self.client.get(reverse('treasury_management:dashboard'))
        self.assertNotEqual(response.status_code, 200)

    def test_trusted_superuser_has_access(self):
        self.client.force_login(make_superuser(username='admin'))
        self.assertEqual(self.client.get(reverse('treasury_management:dashboard')).status_code, 200)


class TreasuryAdminTests(TestCase):
    """English admin: balances never change outside approve/cancel; posted rows are locked."""

    def setUp(self):
        from django.utils import translation

        self.user = make_superuser()
        self.client.force_login(self.user)
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.changelist = reverse('admin:treasury_management_transaction_changelist')
        translation.activate('en')
        self.addCleanup(translation.deactivate)

    def test_changelist_is_english(self):
        self.t.income('500', self.user, approve=False)
        html = self.client.get(self.changelist).content.decode()
        self.assertIn('Pending', html)
        self.assertIn('Approve selected transactions', html)
        self.assertIn('Income', html)          # choice label translated
        self.assertNotIn('عملية مالية', html)  # model name translated

    def test_approve_action_updates_balance(self):
        trx = self.t.income('500', self.user, approve=False)
        self.client.post(self.changelist, {'action': 'approve_selected', '_selected_action': [trx.pk]})
        trx.refresh_from_db()
        self.assertTrue(trx.is_approved)
        self.assertEqual(self.t.balance, Decimal('1500'))

    def test_cancel_action_reverses_balance(self):
        trx = self.t.income('500', self.user)
        self.assertEqual(self.t.balance, Decimal('1500'))
        self.client.post(self.changelist, {'action': 'cancel_selected', '_selected_action': [trx.pk]})
        trx.refresh_from_db()
        self.assertTrue(trx.is_cancelled)
        self.assertEqual(self.t.balance, Decimal('1000'))

    def test_overdraft_reported_not_applied(self):
        trx = Transaction.objects.create(
            transaction_type='EXPENSE', treasury=self.t.treasury, account=self.t.expense_account,
            amount=Decimal('5000'), description='x', created_by=self.user)
        response = self.client.post(self.changelist, {'action': 'approve_selected', '_selected_action': [trx.pk]},
                                    follow=True)
        trx.refresh_from_db()
        self.assertFalse(trx.is_approved)
        self.assertEqual(self.t.balance, Decimal('1000'))
        self.assertContains(response, 'Insufficient balance')

    def test_approved_transaction_is_read_only_and_not_deletable(self):
        trx = self.t.income('500', self.user)
        change_url = reverse('admin:treasury_management_transaction_change', args=[trx.pk])
        html = self.client.get(change_url).content.decode()
        self.assertNotIn('name="amount"', html)
        self.client.post(change_url, {'amount': '99999'})
        trx.refresh_from_db()
        self.assertEqual(trx.amount, Decimal('500'))
        delete_url = reverse('admin:treasury_management_transaction_delete', args=[trx.pk])
        self.assertEqual(self.client.post(delete_url, {'post': 'yes'}).status_code, 403)
        self.assertTrue(Transaction.objects.filter(pk=trx.pk).exists())

    def test_no_bulk_delete_action(self):
        html = self.client.get(self.changelist).content.decode()
        self.assertNotIn('value="delete_selected"', html)

    def test_account_balance_read_only(self):
        url = reverse('admin:treasury_management_account_change', args=[self.t.cash_account.pk])
        html = self.client.get(url).content.decode()
        self.assertNotIn('name="current_balance"', html)
        self.assertNotIn('name="opening_balance"', html)

    def test_treasury_with_transactions_cannot_be_deleted(self):
        self.t.income('500', self.user)
        url = reverse('admin:treasury_management_treasury_delete', args=[self.t.treasury.pk])
        self.assertEqual(self.client.get(url).status_code, 403)

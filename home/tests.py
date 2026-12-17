from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.tests.factories import TreasurySetup, make_academic_year, make_student, make_superuser
from payments.models import PaymentRecord, Tuition


class HomeDashboardTests(TestCase):
    def setUp(self):
        self.user = make_superuser(username='admin')
        self.client.force_login(self.user)
        make_academic_year()
        self.t = TreasurySetup()

    def test_home_redirects_superuser_to_admin_dashboard(self):
        response = self.client.get(reverse('home:home'))
        self.assertRedirects(response, reverse('home:admin_dashboard'), fetch_redirect_response=False)

    def test_admin_dashboard_renders_with_payment_data(self):
        student = make_student()
        tuition = Tuition.objects.create(student=student, installment_number=1, amount_tuition=Decimal('1000'))
        PaymentRecord.objects.create(
            tuition=tuition, amount_paid=Decimal('600'), payment_method='cash', payment_user='admin',
        )
        response = self.client.get(reverse('home:admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.t.balance, Decimal('600'))

    def test_role_dashboards_render(self):
        for name in ('manager_dashboard', 'accountant_dashboard', 'student_affairs_dashboard',
                     'books_inventory_dashboard', 'default_dashboard'):
            with self.subTest(name=name):
                response = self.client.get(reverse(f'home:{name}'))
                self.assertIn(response.status_code, (200, 302))
                self.assertLess(response.status_code, 500)


class AnonymousAccessTests(TestCase):
    """أي صفحة داخلية يجب أن تحوّل الزائر غير المسجل لصفحة الدخول."""

    PROTECTED = [
        'home:admin_dashboard', 'students:student_list', 'payments:payments_home',
        'treasury_management:dashboard', 'books_inventory:books_list', 'report:reports_home',
        'report:daily_report', 'report:financial_report', 'account:signup',
    ]

    def test_protected_pages_redirect_to_login(self):
        for name in self.PROTECTED:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn('login', response['Location'])

    def test_login_page_is_public(self):
        self.assertEqual(self.client.get(reverse('account:login')).status_code, 200)

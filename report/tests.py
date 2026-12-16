from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.tests.factories import TreasurySetup, make_academic_year, make_student, make_superuser


class ReportsShowTreasuryTests(TestCase):
    """التقارير الموحدة تقرأ إيرادات الخزينة الفعلية (كانت فارغة دائماً بسبب أسماء حقول خاطئة)."""

    def setUp(self):
        self.user = make_superuser(username='admin')
        self.client.force_login(self.user)
        make_academic_year()
        make_student()
        self.t = TreasurySetup(opening=Decimal('1000'))
        self.t.income('3000', self.user)
        self.t.expense('400', self.user).approve(self.user)
        self.t.income('999', self.user).cancel('ملغي', self.user)  # الملغي لا يُحتسب

    def test_reports_home(self):
        response = self.client.get(reverse('report:reports_home'))
        self.assertEqual(response.status_code, 200)
        stats = response.context['treasury_stats']
        self.assertTrue(stats['available'])
        self.assertEqual(stats['today_income'], Decimal('3000'))
        self.assertEqual(stats['today_expense'], Decimal('400'))
        self.assertEqual(stats['month_income'], Decimal('3000'))

    def test_daily_report(self):
        response = self.client.get(reverse('report:daily_report'))
        self.assertEqual(response.status_code, 200)
        stats = response.context['treasury_stats']
        self.assertTrue(stats['available'])
        self.assertEqual(stats['income'], Decimal('3000'))
        self.assertEqual(stats['expense'], Decimal('400'))
        self.assertEqual(stats['net'], Decimal('2600'))

    def test_monthly_report(self):
        response = self.client.get(reverse('report:monthly_report'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['treasury_stats']['available'])

    def test_financial_report(self):
        response = self.client.get(reverse('report:financial_report'))
        self.assertEqual(response.status_code, 200)
        data = response.context['treasury_data']
        self.assertEqual(data['month_income'], Decimal('3000'))
        self.assertEqual(data['month_net'], Decimal('2600'))

    def test_other_reports_render(self):
        for name in ('student_list_report', 'statistics_report', 'archived_students_report'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f'report:{name}')).status_code, 200)

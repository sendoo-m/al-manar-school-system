from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.tests.factories import (
    TreasurySetup,
    make_academic_year,
    make_book,
    make_grade_level,
    make_student,
    make_superuser,
    make_supplier,
)
from LYS_schoolapp.context_processors import clear_school_branding_cache, get_school_branding
from school_settings.models import SystemSettings


class SetupSchoolTests(TestCase):
    def setUp(self):
        clear_school_branding_cache()

    def tearDown(self):
        clear_school_branding_cache()

    def test_setup_school_sets_system_settings(self):
        call_command('setup_school', name='مدرسة النور', name_en='Al-Noor School',
                     phone='0123456789', stdout=StringIO())
        obj = SystemSettings.objects.get()
        self.assertEqual(obj.school_name, 'مدرسة النور')
        self.assertEqual(obj.school_name_en, 'Al-Noor School')
        self.assertEqual(obj.school_phone, '0123456789')

    def test_setup_school_is_idempotent(self):
        call_command('setup_school', name='أ', stdout=StringIO())
        call_command('setup_school', name='ب', stdout=StringIO())
        self.assertEqual(SystemSettings.objects.count(), 1)
        self.assertEqual(SystemSettings.objects.get().school_name, 'ب')

    def test_school_name_appears_in_rendered_page(self):
        call_command('setup_school', name='مدرسة النور التجريبية', stdout=StringIO())
        self.client.force_login(make_superuser(username='admin'))
        response = self.client.get(reverse('home:admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['SCHOOL_NAME'], 'مدرسة النور التجريبية')
        self.assertContains(response, 'مدرسة النور التجريبية')

    def test_branding_cache_cleared_when_settings_change(self):
        call_command('setup_school', name='قديم', stdout=StringIO())
        self.assertEqual(get_school_branding()['name'], 'قديم')
        obj = SystemSettings.objects.get()
        obj.school_name = 'جديد'
        obj.save()
        self.assertEqual(get_school_branding()['name'], 'جديد')

    def test_default_branding_without_settings(self):
        self.assertTrue(get_school_branding()['name'])


class SmokeCheckTests(TestCase):
    """يفتح كل صفحات النظام على قاعدة بيانات الاختبار ويتأكد من عدم وجود أي خطأ 500."""

    def test_smoke_check_has_no_errors(self):
        user = make_superuser(username='admin')
        make_academic_year()
        make_grade_level()
        make_student(national_number='31501010100011')
        TreasurySetup().income('100', user)
        make_book()
        make_supplier()
        out = StringIO()
        call_command('smoke_check', stdout=out)  # يرفع CommandError عند وجود أي خطأ
        self.assertIn('أخطاء: 0', out.getvalue())


class TrustedAdminSettingTests(TestCase):
    """TRUSTED_ADMIN_USERNAMES: فارغة = كل superuser موثوق، وإلا فقط الأسماء المحددة."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.boss = get_user_model().objects.create_superuser('principal', password='pass12345!')

    def test_any_superuser_trusted_when_list_empty(self):
        from core.permissions import is_trusted_admin

        with self.settings(TRUSTED_ADMIN_USERNAMES=[]):
            self.assertTrue(is_trusted_admin(self.boss))

    def test_only_listed_superusers_trusted(self):
        from core.permissions import is_trusted_admin

        with self.settings(TRUSTED_ADMIN_USERNAMES=['sendoo']):
            self.assertFalse(is_trusted_admin(self.boss))

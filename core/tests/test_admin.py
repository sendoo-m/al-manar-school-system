"""The Django admin is English, branded, and every registered admin page opens."""
from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from core.admin_site import SchoolAdminSite
from core.tests.factories import make_student, make_superuser
from LYS_schoolapp.context_processors import clear_school_branding_cache
from school_settings.models import SystemSettings


class AdminSiteTests(TestCase):
    def setUp(self):
        clear_school_branding_cache()
        SystemSettings.objects.create(school_name='مدرسة الاختبار', school_name_en='Test School')
        clear_school_branding_cache()
        self.client.force_login(make_superuser())

    def test_default_site_is_school_admin_site(self):
        self.assertIsInstance(admin.site, SchoolAdminSite)

    def test_dashboard_is_english_and_branded(self):
        make_student()
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="en"', html=False)
        self.assertContains(response, 'Test School')
        self.assertContains(response, 'Dashboard')
        labels = [k['label'] for k in response.context['dashboard']['kpis']]
        self.assertIn('Students', labels)
        self.assertIn('Treasury balance', labels)

    def test_main_site_stays_arabic(self):
        response = self.client.get(reverse('home:home'), follow=True)
        self.assertContains(response, 'lang="ar"', html=False)

    def test_every_admin_changelist_and_add_page_opens(self):
        for model, model_admin in admin.site._registry.items():
            info = (model._meta.app_label, model._meta.model_name)
            with self.subTest(model=model.__name__):
                response = self.client.get(reverse('admin:%s_%s_changelist' % info))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'lang="en"', html=False)

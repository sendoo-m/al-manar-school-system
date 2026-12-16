from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from core.tests.factories import make_superuser
from school_settings.models import SystemSettings


class SettingsAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(make_superuser())

    def test_system_settings_is_a_singleton(self):
        SystemSettings.objects.create(school_name='مدرسة النور', school_name_en='Al-Noor School')
        model_admin_url = reverse('admin:school_settings_systemsettings_add')
        self.assertEqual(self.client.get(model_admin_url).status_code, 403)
        obj = SystemSettings.objects.get()
        delete_url = reverse('admin:school_settings_systemsettings_delete', args=[obj.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 403)

    def test_admin_pages_are_english(self):
        response = self.client.get(reverse('admin:school_settings_schoolfeessettings_add'))
        self.assertContains(response, 'Amount &amp; installments')
        self.assertContains(response, 'Tuition fees')
        self.assertNotContains(response, 'مصروفات دراسية')

    def test_labels_stay_arabic_outside_admin(self):
        with translation.override('ar'):
            self.assertEqual(str(SystemSettings._meta.get_field('school_name').verbose_name), 'اسم المدرسة')
        with translation.override('en'):
            self.assertEqual(str(SystemSettings._meta.get_field('school_name').verbose_name), 'school name')

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.tests.factories import make_superuser, make_user


class SignupPermissionTests(TestCase):
    """إنشاء الحسابات متاح لمدير النظام فقط — لا تسجيل عام في نظام مالي."""

    def setUp(self):
        self.url = reverse('account:signup')

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_anonymous_post_creates_nothing(self):
        count = get_user_model().objects.count()
        self.client.post(self.url, {'username': 'hacker', 'password1': 'Xx12345678!', 'password2': 'Xx12345678!'})
        self.assertEqual(get_user_model().objects.count(), count)

    def test_normal_user_cannot_create_accounts(self):
        self.client.force_login(make_user())
        count = get_user_model().objects.count()
        response = self.client.post(self.url, {
            'username': 'newstaff', 'password1': 'Xx12345678!', 'password2': 'Xx12345678!',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(get_user_model().objects.count(), count)
        self.assertFalse(get_user_model().objects.filter(username='newstaff').exists())

    def test_superuser_can_open_signup(self):
        self.client.force_login(make_superuser())
        self.assertEqual(self.client.get(self.url).status_code, 200)


class LoginTests(TestCase):
    def test_superuser_login(self):
        make_superuser(username='boss')
        response = self.client.post(reverse('account:login'), {'username': 'boss', 'password': 'pass12345'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_user_without_role_is_refused(self):
        # المستخدم العادي يحتاج دوراً نشطاً (is_role_active) قبل الدخول
        make_user(username='staff1')
        self.client.post(reverse('account:login'), {'username': 'staff1', 'password': 'pass12345'})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_with_wrong_password(self):
        make_user(username='staff2')
        self.client.post(reverse('account:login'), {'username': 'staff2', 'password': 'wrong'})
        self.assertNotIn('_auth_user_id', self.client.session)


class LoginNextRedirectTests(TestCase):
    """بعد الدخول يرجع المستخدم للصفحة المطلوبة، ولا يُحوَّل لمواقع خارجية."""

    def setUp(self):
        make_superuser(username='boss')

    def test_redirects_to_safe_next(self):
        response = self.client.post(
            reverse('account:login') + '?next=/students/',
            {'username': 'boss', 'password': 'pass12345'},
        )
        self.assertEqual(response['Location'], '/students/')

    def test_ignores_external_next(self):
        response = self.client.post(
            reverse('account:login'),
            {'username': 'boss', 'password': 'pass12345', 'next': 'https://evil.example.com/'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('evil.example.com', response['Location'])


class UserAdminTests(TestCase):
    """Only superusers manage superuser status and groups; role groups keep their Arabic names."""

    def test_manager_cannot_grant_superuser(self):
        from school_settings.models import SystemRole

        manager = make_user(username='manager1', is_staff=True)
        SystemRole.objects.create(user=manager, role='SCHOOL_MANAGER', is_active=True)
        target = make_user(username='clerk1')
        self.client.force_login(manager)
        response = self.client.get(reverse('admin:account_user_change', args=[target.pk]))
        if response.status_code == 200:
            form = response.context['adminform'].form
            self.assertNotIn('is_superuser', form.fields)
            self.assertNotIn('groups', form.fields)

    def test_role_assigns_arabic_group_name(self):
        from django.contrib.auth.models import Group
        from school_settings.models import SystemRole

        from account.admin import CustomUserAdmin

        user = make_user(username='acc1')
        role = SystemRole.objects.create(user=user, role='ACCOUNTANT', is_active=True)
        CustomUserAdmin(get_user_model(), None).assign_user_permissions(role)
        self.assertTrue(Group.objects.filter(name='موظف الحسابات', user=user).exists())

    def test_user_admin_english(self):
        self.client.force_login(make_superuser())
        response = self.client.get(reverse('admin:account_user_changelist'))
        self.assertContains(response, 'Role')
        self.assertNotContains(response, 'الدور')

"""صلاحيات مشتركة بين التطبيقات."""
from django.conf import settings


def trusted_admin_usernames():
    """قائمة مديري النظام الموثوقين للخزينة والمدفوعات (من الإعدادات / .env)."""
    return list(getattr(settings, 'TRUSTED_ADMIN_USERNAMES', []))


def is_trusted_admin(user):
    """
    المدير الموثوق له كل صلاحيات المال.

    - إذا كانت TRUSTED_ADMIN_USERNAMES فارغة: كل superuser موثوق (الافتراضي لأي مدرسة جديدة).
    - إذا ضُبطت: فقط هذه الأسماء، وأي superuser آخر يُمنع من الخزينة والمدفوعات.
    """
    if not (user and user.is_authenticated and user.is_superuser):
        return False
    allowed = trusted_admin_usernames()
    return not allowed or user.username in allowed

from django.contrib.admin.apps import AdminConfig


class SchoolAdminConfig(AdminConfig):
    """Replaces django.contrib.admin so admin.site is the English SchoolAdminSite."""

    default_site = 'core.admin_site.SchoolAdminSite'

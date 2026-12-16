from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class TreasuryManagementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'treasury_management'
    verbose_name = _('إدارة الخزنة والحسابات')

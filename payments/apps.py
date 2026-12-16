from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payments'
    verbose_name = _('المدفوعات والأقساط')

    def ready(self):
        # ربط سجلات الدفع بالخزينة
        from . import signals  # noqa: F401

from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payments'
    verbose_name = 'المدفوعات والأقساط'

    def ready(self):
        # ربط سجلات الدفع بالخزينة
        from . import signals  # noqa: F401

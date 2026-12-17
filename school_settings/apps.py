from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

class SchoolSettingsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'school_settings'
    verbose_name = _('إعدادات المدرسة')
    
    def ready(self):
        import school_settings.signals

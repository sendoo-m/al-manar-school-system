from django.apps import AppConfig


class CoreConfig(AppConfig):
    """أدوات مشتركة للنظام: هوية المدرسة، أوامر الفحص والإعداد."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'أدوات النظام'

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from LYS_schoolapp.context_processors import clear_school_branding_cache

        # أي تعديل على إعدادات المدرسة يظهر فوراً في كل الصفحات
        for signal in (post_save, post_delete):
            signal.connect(
                clear_school_branding_cache,
                sender='school_settings.SystemSettings',
                dispatch_uid=f'clear_school_branding_{signal}',
            )

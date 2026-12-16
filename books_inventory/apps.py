from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BooksInventoryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'books_inventory'
    verbose_name = _('مخزن الكتب والأدوات')

"""
بيانات هوية المدرسة (White-label) المتاحة في كل القوالب.

كل مدرسة تغيّر اسمها وشعارها من شاشة «إعدادات النظام» فقط،
ويظهر التغيير تلقائياً في كل صفحات النظام والإيصالات والتقارير.
"""
import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

BRANDING_CACHE_KEY = 'school_branding_v1'
DEFAULT_SCHOOL_NAME = 'مدرستي'


def get_school_branding():
    branding = cache.get(BRANDING_CACHE_KEY)
    if branding is not None:
        return branding

    branding = {
        'name': DEFAULT_SCHOOL_NAME,
        'name_en': 'My School',
        'logo_url': '',
        'address': '',
        'phone': '',
        'email': '',
        'currency': 'ج.م',
    }
    try:
        from school_settings.models import SystemSettings

        obj = SystemSettings.objects.first()
        if obj:
            branding.update({
                'name': obj.school_name or DEFAULT_SCHOOL_NAME,
                'name_en': obj.school_name_en or branding['name_en'],
                'logo_url': obj.school_logo.url if obj.school_logo else '',
                'address': obj.school_address,
                'phone': obj.school_phone,
                'email': obj.school_email,
                'currency': obj.currency_symbol or branding['currency'],
            })
    except Exception:  # قاعدة البيانات غير جاهزة (أثناء migrate مثلاً)
        logger.debug('تعذر تحميل هوية المدرسة', exc_info=True)
        return branding

    cache.set(BRANDING_CACHE_KEY, branding, 300)
    return branding


def clear_school_branding_cache(**kwargs):
    cache.delete(BRANDING_CACHE_KEY)


def school_branding(request):
    branding = get_school_branding()
    return {'SCHOOL': branding, 'SCHOOL_NAME': branding['name']}

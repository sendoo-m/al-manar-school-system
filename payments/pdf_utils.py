"""
أدوات تقارير PDF بالعربية (ReportLab).

ReportLab لا يدعم العربية تلقائياً، فنحتاج:
1) خط TTF يدعم الحروف العربية: يُبحث عنه في PDF_ARABIC_FONT (إعداد/متغير بيئة)
   ثم static/fonts/ ثم خطوط النظام الشائعة.
2) تشكيل الحروف واتجاه النص: عبر مكتبتي arabic-reshaper و python-bidi إن كانتا مثبتتين.
إن لم يتوفر أي منهما يعمل التقرير بخط Helvetica بدون أن يتعطل (لكن العربية لن تظهر بشكل صحيح).
"""
import logging
import os
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

_FONT_CANDIDATES = [
    'Amiri-Regular.ttf', 'NotoNaskhArabic-Regular.ttf', 'Cairo-Regular.ttf',
    'Tajawal-Regular.ttf', 'DejaVuSans.ttf', 'arial.ttf', 'Arial.ttf',
]
_SYSTEM_DIRS = [
    '/usr/share/fonts', '/usr/local/share/fonts', '/Library/Fonts',
    'C:/Windows/Fonts', os.path.expanduser('~/.fonts'),
]

_state = {'loaded': False, 'regular': 'Helvetica', 'bold': 'Helvetica-Bold'}


def _find_font():
    explicit = getattr(settings, 'PDF_ARABIC_FONT', '') or os.environ.get('PDF_ARABIC_FONT', '')
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    search_dirs = [Path(settings.BASE_DIR) / 'static' / 'fonts'] + [Path(d) for d in _SYSTEM_DIRS]
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for name in _FONT_CANDIDATES:
            matches = list(directory.rglob(name))
            if matches:
                return matches[0]
    return None


def get_fonts():
    """ترجع (اسم الخط العادي, اسم الخط العريض) بعد تسجيلهما مرة واحدة."""
    if not _state['loaded']:
        _state['loaded'] = True
        font_path = _find_font()
        if font_path:
            try:
                from reportlab.pdfbase import pdfmetrics
                from reportlab.pdfbase.ttfonts import TTFont

                pdfmetrics.registerFont(TTFont('ArabicFont', str(font_path)))
                _state['regular'] = _state['bold'] = 'ArabicFont'
            except Exception:  # noqa: BLE001
                logger.exception('تعذر تسجيل الخط العربي %s', font_path)
        else:
            logger.warning('لا يوجد خط عربي لتقارير PDF؛ ضع ملف خط في static/fonts/ أو اضبط PDF_ARABIC_FONT.')
    return _state['regular'], _state['bold']


def ar(text):
    """تشكيل النص العربي وترتيبه من اليمين لليسار للعرض داخل PDF."""
    text = '' if text is None else str(text)
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return text
    return get_display(arabic_reshaper.reshape(text))

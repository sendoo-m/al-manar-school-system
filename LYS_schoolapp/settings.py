"""
Django settings for LYS_schoolapp project.
"""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(path):
    """تحميل متغيرات البيئة من ملف .env بدون أي مكتبات إضافية."""
    if not path.exists():
        return
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(BASE_DIR / '.env')


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]

# =====================================================
# Security
# =====================================================

# كل الإعدادات الحساسة تُقرأ من متغيرات البيئة أو من ملف .env (انظر .env.example)
DEBUG = env_bool('DJANGO_DEBUG', True)

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError('DJANGO_SECRET_KEY مطلوب عند تشغيل النظام في وضع الإنتاج (DJANGO_DEBUG=False)')
    # مفتاح للتطوير فقط — لا يُستخدم أبداً في الإنتاج
    SECRET_KEY = 'dev-only-insecure-key-change-me'

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1' if not DEBUG else '*')
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')

# مديرو النظام الموثوقون للخزينة والمدفوعات. فارغة = كل superuser موثوق.
TRUSTED_ADMIN_USERNAMES = env_list('TRUSTED_ADMIN_USERNAMES')

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env_bool('DJANGO_SECURE_SSL_REDIRECT', True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_SECURE_HSTS_SECONDS', '0'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'SAMEORIGIN'

# =====================================================
# Applications
# =====================================================

INSTALLED_APPS = [
    # Django apps
    'core.admin_apps.SchoolAdminConfig',  # English admin site (replaces django.contrib.admin)
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    # Third-party apps
    'django_extensions',
    'crispy_forms',
    'crispy_bootstrap5',
    'import_export',

    # Project apps
    'account',
    'students',
    'report',
    'payments',
    'school_settings',
    'home',
    'books_inventory',
    # 'uniforms_inventory',
    'treasury_management',
    'core',
]

# =====================================================
# Middleware
# =====================================================


# ─── Session Settings ───────────────────────────────────────
# مدة الـ Session الكلية (بالثواني) — 8 ساعات
SESSION_COOKIE_AGE = 60 * 60 * 8

# إعادة تعيين العداد عند كل request
SESSION_SAVE_EVERY_REQUEST = True

# حذف الـ Session لما يقفل المتصفح
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# مدة الخمول قبل تسجيل الخروج (بالثواني) — 30 دقيقة
SESSION_IDLE_TIMEOUT = 60 * 30

# Middleware — لازم يكون بعد SessionMiddleware وقبل CommonMiddleware
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # خدمة الملفات الثابتة في الإنتاج بدون إعداد Nginx إضافي
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',

    'LYS_schoolapp.middleware.AdminEnglishSiteArabicMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',

    # لازم يكون بعد AuthenticationMiddleware لأنه يعتمد على request.user
    'LYS_schoolapp.middleware.SessionIdleTimeoutMiddleware',

    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'LYS_schoolapp.urls'

# =====================================================
# Templates
# =====================================================

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'templates',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',

                # هوية المدرسة (الاسم والشعار) لكل القوالب — White-label
                'LYS_schoolapp.context_processors.school_branding',

                # صلاحيات الخزينة في القوالب
                'treasury_management.context_processors.treasury_permissions',
                # صلاحيات الطلاب في القوالب
                'students.context_processors.students_permissions',
            ],
        },
    },
]

WSGI_APPLICATION = 'LYS_schoolapp.wsgi.application'

# =====================================================
# Database
# =====================================================

# SQLite افتراضياً، أو PostgreSQL عند ضبط DB_ENGINE=postgresql
if os.environ.get('DB_ENGINE', 'sqlite').lower() in ('postgres', 'postgresql'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'school'),
            'USER': os.environ.get('DB_USER', 'postgres'),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('SQLITE_PATH', str(BASE_DIR / 'db.sqlite3')),
        }
    }

# =====================================================
# Custom user model
# =====================================================

AUTH_USER_MODEL = 'account.User'

# =====================================================
# Password validation
# =====================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# =====================================================
# Internationalization
# =====================================================

LANGUAGE_CODE = 'ar'
FORMAT_MODULE_PATH = ['LYS_schoolapp.formats']
TIME_ZONE = 'Africa/Cairo'
USE_I18N = True
USE_TZ = True

# =====================================================
# Crispy Forms
# =====================================================

CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# =====================================================
# Static and media files
# =====================================================

STATIC_URL = '/static/'

STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage' if DEBUG
        else 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# =====================================================
# Auth redirects
# =====================================================

LOGIN_URL = 'account:login'

# بعد تسجيل الدخول الأفضل يروح للصفحة الرئيسية وليس صفحة تسجيل الدخول مرة أخرى
LOGIN_REDIRECT_URL = 'home:home'  # لو اسم رابط الصفحة الرئيسية مختلف عدله حسب home/urls.py

LOGOUT_REDIRECT_URL = 'account:login'

# =====================================================
# Default primary key
# =====================================================

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# =====================================================
# Logging
# =====================================================

# مهم جداً: إنشاء فولدر logs قبل تفعيل FileHandler
LOGS_DIR = BASE_DIR / 'logs'
LOGS_DIR.mkdir(exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,

    'formatters': {
        'verbose': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname}: {message}',
            'style': '{',
        },
    },

    'handlers': {
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
        'treasury_file': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': LOGS_DIR / 'treasury_permissions.log',
            'formatter': 'verbose',
            'encoding': 'utf-8',
        },
    },

    'loggers': {
        'treasury_management.decorators': {
            'handlers': ['console', 'treasury_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'school_settings': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

FORMS_URLFIELD_ASSUME_HTTPS = True



# =====================================================
# Email
# =====================================================

EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend',
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'no-reply@school.local')

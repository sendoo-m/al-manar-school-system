"""
Admin for school settings: school identity, academic years, education/grade levels,
fees, discounts, roles and the settings audit log.

Labels are Arabic msgids translated to English via school_settings/locale/en.
"""
import logging

from django.contrib import admin
from django.db.models import Count, Q
from django.forms import ModelForm, PasswordInput, ValidationError
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy as _

from .models import (
    AcademicYear,
    DiscountSettings,
    EducationLevel,
    GradeLevel,
    NotificationSettings,
    ReportSettings,
    SchoolFeesSettings,
    SecuritySettings,
    SettingsLog,
    StudentDiscount,
    SystemRole,
    SystemSettings,
)

logger = logging.getLogger(__name__)

AUDIT = _('معلومات النظام')


def pill(text, tone='gray'):
    return format_html('<span class="pill pill-{}">{}</span>', tone, text)


def active_pill(is_active):
    return pill(_('نشط'), 'green') if is_active else pill(_('غير نشط'), 'gray')


def log_settings_change(user, action, setting_type, obj=None, description='', request=None):
    """Record a settings change in SettingsLog (never raises)."""
    try:
        return SettingsLog.log_action(
            user=user, action=action, setting_type=setting_type,
            object_id=obj.pk if obj else None, object_name=str(obj) if obj else '',
            description=description, request=request,
        )
    except Exception:
        logger.exception('Could not write settings log')
        return None


class SingletonAdminMixin:
    """One row only: no add once it exists, never deleted."""

    def has_add_permission(self, request):
        return not self.model.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


# ======================================================================
# School identity
# ======================================================================

class SystemSettingsForm(ModelForm):
    class Meta:
        model = SystemSettings
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        if not self.instance.pk and SystemSettings.objects.exists():
            raise ValidationError(_('يمكن وجود إعدادات نظام واحدة فقط في النظام'))
        penalty = cleaned.get('late_payment_penalty_rate')
        if penalty is not None and not 0 <= penalty <= 50:
            raise ValidationError(_('نسبة غرامة التأخير يجب أن تكون بين 0% و 50%'))
        max_students = cleaned.get('max_students_per_classroom')
        if max_students and not 5 <= max_students <= 100:
            raise ValidationError(_('الحد الأقصى للطلاب يجب أن يكون بين 5 و 100 طالب'))
        return cleaned


@admin.register(SystemSettings)
class SystemSettingsAdmin(SingletonAdminMixin, admin.ModelAdmin):
    form = SystemSettingsForm
    list_display = ('school_display', 'school_phone', 'school_email', 'currency_symbol',
                    'default_installments_count', 'updated_date', 'updated_by')
    list_select_related = ('updated_by',)
    readonly_fields = ('logo_preview', 'created_date', 'updated_date', 'updated_by')
    fieldsets = (
        (_('معلومات المدرسة الأساسية'), {
            'fields': (('school_name', 'school_name_en'), ('school_logo', 'logo_preview'), 'school_stamp',
                       'school_address', ('school_phone', 'school_fax'), ('school_email', 'school_website')),
            'description': _('المعلومات الأساسية التي تظهر في جميع المستندات والتقارير'),
        }),
        (_('الإعدادات المالية'), {
            'fields': (('currency_symbol', 'currency_name'), 'default_installments_count',
                       ('late_payment_penalty_rate', 'grace_period_days')),
        }),
        (_('إعدادات النظام العامة'), {'fields': (('system_language', 'max_students_per_classroom'),)}),
        (_('إعدادات الإيصالات والتقارير'), {
            'fields': ('receipt_footer_text', 'receipt_terms'),
            'classes': ('collapse',),
        }),
        (AUDIT, {'fields': ('created_date', 'updated_date', 'updated_by'), 'classes': ('collapse',)}),
    )

    @admin.display(description=_('المدرسة'), ordering='school_name')
    def school_display(self, obj):
        if obj.school_logo:
            return format_html(
                '<img src="{}" alt="" style="height:28px;width:28px;object-fit:contain;'
                'vertical-align:middle;margin-inline-end:8px;border-radius:6px">'
                '<strong>{}</strong> <span class="quiet">{}</span>',
                obj.school_logo.url, obj.school_name_en or obj.school_name, obj.school_name)
        return format_html('<strong>{}</strong> <span class="quiet">{}</span>',
                           obj.school_name_en or obj.school_name, obj.school_name)

    @admin.display(description=_('معاينة الشعار'))
    def logo_preview(self, obj):
        if obj and obj.school_logo:
            return format_html('<img src="{}" alt="" style="max-height:80px;border-radius:8px">', obj.school_logo.url)
        return '—'

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
        log_settings_change(request.user, 'UPDATE' if change else 'CREATE', 'SCHOOL_INFO', obj, request=request)


@admin.register(NotificationSettings)
class NotificationSettingsAdmin(SingletonAdminMixin, admin.ModelAdmin):
    list_display = ('__str__', 'notification_method', 'payment_due_notification_days', 'updated_date')
    readonly_fields = ('created_date', 'updated_date')
    fieldsets = (
        (_('التنبيهات'), {'fields': ('payment_due_notification_days', 'overdue_payment_notification',
                                     'low_balance_notification', 'new_student_registration_notification',
                                     'notification_method')}),
        (_('البريد الإلكتروني'), {'fields': (('email_host', 'email_port'), 'email_username', 'email_password',
                                            'email_use_tls'), 'classes': ('collapse',)}),
        (AUDIT, {'fields': ('created_date', 'updated_date'), 'classes': ('collapse',)}),
    )

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if 'email_password' in form.base_fields:
            form.base_fields['email_password'].widget = PasswordInput(render_value=True)
        return form


@admin.register(ReportSettings)
class ReportSettingsAdmin(SingletonAdminMixin, admin.ModelAdmin):
    list_display = ('__str__', 'default_export_format', 'reports_per_page', 'updated_date')
    readonly_fields = ('created_date', 'updated_date')


@admin.register(SecuritySettings)
class SecuritySettingsAdmin(SingletonAdminMixin, admin.ModelAdmin):
    list_display = ('__str__', 'min_password_length', 'session_timeout_minutes', 'max_login_attempts', 'updated_date')
    readonly_fields = ('created_date', 'updated_date')


# ======================================================================
# Academic structure
# ======================================================================

class CurrentYearFilter(admin.SimpleListFilter):
    title = _('العام الحالي')
    parameter_name = 'current'

    def lookups(self, request, model_admin):
        return (('1', _('العام الحالي')), ('0', _('أعوام أخرى')))

    def queryset(self, request, queryset):
        if self.value() in ('0', '1'):
            return queryset.filter(is_current=self.value() == '1')
        return queryset


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'current_badge', 'status_badge', 'students')
    list_filter = (CurrentYearFilter, 'is_active')
    search_fields = ('name',)
    ordering = ('-start_date',)
    date_hierarchy = 'start_date'
    readonly_fields = ('created_date', 'updated_date')
    actions = ('make_current',)
    fieldsets = (
        (_('معلومات السنة الدراسية'), {'fields': ('name', ('start_date', 'end_date'), ('is_current', 'is_active'))}),
        (_('إعدادات الفصول الدراسية'), {
            'fields': (('first_term_start', 'first_term_end'), ('second_term_start', 'second_term_end')),
            'description': _('تواريخ بداية ونهاية كل فصل دراسي'),
        }),
        (AUDIT, {'fields': ('created_date', 'updated_date'), 'classes': ('collapse',)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _students=Count('student', filter=Q(student__is_active=True), distinct=True))

    @admin.display(description=_('الطلاب'), ordering='_students')
    def students(self, obj):
        return obj._students

    @admin.display(description=_('العام الحالي'), ordering='is_current')
    def current_badge(self, obj):
        return pill(_('العام الحالي'), 'blue') if obj.is_current else '—'

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)

    @admin.action(description=_('تعيين كعام دراسي حالي'))
    def make_current(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, _('اختر عاماً دراسياً واحداً فقط.'), level='error')
            return
        year = queryset.first()
        year.is_current = True
        year.save()  # the model unsets the previous current year
        self.message_user(request, gettext('تم تعيين %(name)s كعام دراسي حالي.') % {'name': year.name})

    def save_model(self, request, obj, form, change):
        if obj.is_current:
            AcademicYear.objects.exclude(pk=obj.pk).update(is_current=False)
        super().save_model(request, obj, form, change)


class GradeLevelInline(admin.TabularInline):
    model = GradeLevel
    extra = 0
    fields = ('name', 'name_en', 'grade_number', 'typical_age', 'order', 'is_active')
    ordering = ('order', 'grade_number')
    show_change_link = True


@admin.register(EducationLevel)
class EducationLevelAdmin(admin.ModelAdmin):
    list_display = ('name', 'name_en', 'age_range', 'grades', 'order', 'status_badge')
    list_editable = ('order',)
    list_filter = ('is_active',)
    search_fields = ('name', 'name_en', 'description')
    ordering = ('order', 'name')
    inlines = (GradeLevelInline,)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_grades=Count('gradelevel', distinct=True))

    @admin.display(description=_('الفئة العمرية'))
    def age_range(self, obj):
        if obj.min_age is not None and obj.max_age is not None:
            return gettext('%(min)s – %(max)s سنة') % {'min': obj.min_age, 'max': obj.max_age}
        return '—'

    @admin.display(description=_('الصفوف'), ordering='_grades')
    def grades(self, obj):
        return obj._grades

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


@admin.register(GradeLevel)
class GradeLevelAdmin(admin.ModelAdmin):
    list_display = ('name', 'name_en', 'education_level', 'grade_number', 'typical_age', 'students', 'order',
                    'status_badge')
    list_filter = ('education_level', 'is_active')
    list_select_related = ('education_level',)
    search_fields = ('name', 'name_en', 'education_level__name')
    autocomplete_fields = ('education_level',)
    ordering = ('education_level__order', 'order', 'grade_number')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _students=Count('student', filter=Q(student__is_active=True), distinct=True))

    @admin.display(description=_('الطلاب'), ordering='_students')
    def students(self, obj):
        return obj._students

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


# ======================================================================
# Fees & discounts
# ======================================================================

@admin.register(SchoolFeesSettings)
class SchoolFeesSettingsAdmin(admin.ModelAdmin):
    list_display = ('fee_name', 'fee_type', 'grade_level', 'academic_year', 'total_amount', 'installments_count',
                    'installment_amount', 'mandatory_badge', 'status_badge')
    list_filter = ('academic_year', 'fee_type', 'grade_level__education_level', 'is_mandatory', 'is_active')
    list_select_related = ('academic_year', 'grade_level', 'grade_level__education_level')
    search_fields = ('fee_name', 'grade_level__name', 'academic_year__name')
    autocomplete_fields = ('academic_year', 'grade_level')
    ordering = ('academic_year__name', 'grade_level__order', 'fee_name')
    readonly_fields = ('installment_amount', 'created_date', 'updated_date')
    list_per_page = 50
    fieldsets = (
        (_('المصروف'), {'fields': (('academic_year', 'grade_level'), ('fee_type', 'fee_name'),
                                   ('is_mandatory', 'is_active'))}),
        (_('المبلغ والأقساط'), {'fields': ('total_amount', ('installments_count', 'installment_amount'),
                                          ('first_installment_due_date', 'installment_interval_days'))}),
        (AUDIT, {'fields': ('created_date', 'updated_date'), 'classes': ('collapse',)}),
    )

    @admin.display(description=_('إلزامي'), ordering='is_mandatory')
    def mandatory_badge(self, obj):
        return pill(_('إلزامي'), 'blue') if obj.is_mandatory else pill(_('اختياري'), 'gray')

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


@admin.register(DiscountSettings)
class DiscountSettingsAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'discount_type', 'value_display', 'application_scope', 'validity',
                    'approval_badge', 'status_badge')
    list_filter = ('category', 'discount_type', 'application_scope', 'requires_approval', 'is_active')
    search_fields = ('name', 'description')
    filter_horizontal = ('applicable_to_grades',)
    ordering = ('category', 'name')
    readonly_fields = ('created_date', 'updated_date')
    fieldsets = (
        (_('الخصم'), {'fields': ('name', ('category', 'discount_type'), 'application_scope', 'description')}),
        (_('القيمة والحدود'), {'fields': (('percentage_value', 'fixed_amount'),
                                         ('max_discount_amount', 'min_payment_amount'),
                                         'applicable_to_fee_types', 'applicable_to_grades')}),
        (_('الصلاحية'), {'fields': (('valid_from_date', 'valid_to_date'), ('requires_approval', 'is_active'))}),
        (AUDIT, {'fields': ('created_date', 'updated_date'), 'classes': ('collapse',)}),
    )

    @admin.display(description=_('قيمة الخصم'))
    def value_display(self, obj):
        if obj.discount_type == 'PERCENTAGE':
            return f'{obj.percentage_value or 0}%'
        return f'{obj.fixed_amount or 0:,.2f}'

    @admin.display(description=_('الصلاحية'), ordering='valid_to_date')
    def validity(self, obj):
        if obj.valid_from_date or obj.valid_to_date:
            return f"{obj.valid_from_date or '…'} → {obj.valid_to_date or '…'}"
        return gettext('مفتوح')

    @admin.display(description=_('يتطلب موافقة'), ordering='requires_approval')
    def approval_badge(self, obj):
        return pill(_('يتطلب موافقة'), 'orange') if obj.requires_approval else '—'

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


STATUS_TONES = {'PENDING': 'orange', 'APPROVED': 'green', 'REJECTED': 'red', 'EXPIRED': 'gray'}


@admin.register(StudentDiscount)
class StudentDiscountAdmin(admin.ModelAdmin):
    list_display = ('student', 'discount_setting', 'academic_year', 'original_amount', 'applied_amount',
                    'final_amount', 'status_badge', 'approved_by', 'created_date')
    list_filter = ('status', 'academic_year', 'discount_setting__category', 'application_scope')
    list_select_related = ('student', 'discount_setting', 'academic_year', 'approved_by')
    search_fields = ('student__name', 'student__national_number', 'discount_setting__name')
    autocomplete_fields = ('student', 'discount_setting', 'academic_year')
    raw_id_fields = ('tuition',)
    date_hierarchy = 'created_date'
    readonly_fields = ('approved_by', 'approval_date', 'created_by', 'created_date', 'updated_date')
    list_per_page = 50

    @admin.display(description=_('الحالة'), ordering='status')
    def status_badge(self, obj):
        return pill(obj.get_status_display(), STATUS_TONES.get(obj.status, 'gray'))

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


# ======================================================================
# Roles & audit log
# ======================================================================

@admin.register(SystemRole)
class SystemRoleAdmin(admin.ModelAdmin):
    list_display = ('user', 'user_full_name', 'role', 'status_badge', 'created_date')
    list_filter = ('role', 'is_active')
    list_select_related = ('user',)
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'user__email')
    autocomplete_fields = ('user',)
    readonly_fields = ('created_date',)
    ordering = ('user__username',)

    @admin.display(description=_('الاسم الكامل'), ordering='user__first_name')
    def user_full_name(self, obj):
        return obj.user.get_full_name() or '—'

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


ACTION_TONES = {'CREATE': 'green', 'UPDATE': 'blue', 'DELETE': 'red', 'LOGIN': 'purple', 'LOGOUT': 'gray'}


@admin.register(SettingsLog)
class SettingsLogAdmin(admin.ModelAdmin):
    """Read-only audit trail."""

    list_display = ('timestamp', 'user', 'action_badge', 'setting_type', 'object_name', 'ip_address')
    list_filter = ('action', 'setting_type', 'timestamp')
    list_select_related = ('user',)
    search_fields = ('user__username', 'object_name', 'description', 'ip_address')
    date_hierarchy = 'timestamp'
    ordering = ('-timestamp',)
    readonly_fields = ('user', 'action', 'setting_type', 'object_id', 'object_name', 'old_value', 'new_value',
                       'description', 'timestamp', 'ip_address', 'user_agent')

    @admin.display(description=_('العملية'), ordering='action')
    def action_badge(self, obj):
        return pill(obj.get_action_display(), ACTION_TONES.get(obj.action, 'gray'))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

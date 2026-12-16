"""
Students admin (English).

Model/field labels come from students/locale/en; everything written here is admin-only
and therefore in English. Spreadsheet import/export keeps the Arabic file format
(see admin_import_export.py).
"""
from decimal import Decimal

from django.contrib import admin
from django.contrib.admin import SimpleListFilter
from django.db import models
from django.db.models import F, Sum
from django.forms import Textarea, TextInput
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .admin_import_export import (
    StudentImportExportMixin,
    archive_selected_students,
    export_students_to_csv,
)
from .models import ArchiveStudent, Student, UserProfile


def pill(text, tone='gray'):
    return format_html('<span class="pill pill-{}">{}</span>', tone, text)


def money(value):
    return f'{(value or Decimal("0")):,.2f}'


# ===================================
# List filters
# ===================================

class FinancialStatusFilter(SimpleListFilter):
    title = _('financial status')
    parameter_name = 'financial_status'

    def lookups(self, request, model_admin):
        return (
            ('paid', _('Fully paid')),
            ('partial', _('Partially paid')),
            ('owing', _('Nothing paid')),
        )

    def queryset(self, request, queryset):
        if self.value() == 'paid':
            return queryset.filter(total_owed__lte=0)
        if self.value() == 'partial':
            return queryset.filter(total_owed__gt=0, total_owed__lt=F('total_fees'))
        if self.value() == 'owing':
            return queryset.filter(total_owed__gt=0, total_owed__gte=F('total_fees'))
        return queryset


class AgeRangeFilter(SimpleListFilter):
    title = _('age range')
    parameter_name = 'age_range'
    RANGES = {
        '3-6': (3, 6, _('3–6 years (kindergarten)')),
        '6-12': (6, 12, _('6–12 years (primary)')),
        '12-15': (12, 15, _('12–15 years (preparatory)')),
        '15-18': (15, 18, _('15–18 years (secondary)')),
    }

    def lookups(self, request, model_admin):
        return [(key, label) for key, (_lo, _hi, label) in self.RANGES.items()]

    def queryset(self, request, queryset):
        if self.value() in self.RANGES:
            low, high, _label = self.RANGES[self.value()]
            return queryset.filter(age__gte=low, age__lte=high)
        return queryset


# ===================================
# Students
# ===================================

@admin.register(Student)
class StudentAdmin(StudentImportExportMixin, admin.ModelAdmin):
    change_list_template = 'admin/students/student/change_list.html'

    list_display = (
        'student_icon',
        'name_link',
        'identity',
        'categories',
        'age_gender',
        'academic_info',
        'guardian',
        'financial_status',
        'created_at',
        'is_active',
    )
    list_display_links = None
    list_filter = (
        'is_active',
        'student_type',
        'enrollment_status',
        'gender',
        'religion',
        'is_integration_student',
        'is_staff_child',
        FinancialStatusFilter,
        AgeRangeFilter,
        'grade_level__education_level',
        'grade_level',
        'academic_year',
    )
    search_fields = (
        'name',
        'national_number',
        'passport_number',
        'phone_number',
        'parent_name',
        'parent_phone',
        'educational_guardian_name',
        'staff_parent_name',
        'transferred_from_school',
        'transferred_to_school',
    )
    search_help_text = _('Search by name, national ID, passport, phone, guardian or previous school.')
    autocomplete_fields = ('academic_year', 'grade_level')
    list_select_related = ('academic_year', 'grade_level__education_level')
    date_hierarchy = 'created_at'
    ordering = ('-created_at', 'name')
    list_per_page = 50
    save_on_top = True
    show_full_result_count = False

    readonly_fields = ('age', 'total_owed', 'created_at', 'updated_at', 'site_link')

    fieldsets = (
        (_('Basic information'), {
            'fields': (
                'name',
                ('student_type', 'is_active'),
                ('national_number', 'passport_number'),
                ('nationality', 'religion'),
                ('gender', 'date_of_birth', 'age'),
            ),
            'description': _('Birth date, gender and age are filled automatically from a 14-digit Egyptian national ID.'),
        }),
        (_('Contact'), {
            'fields': ('phone_number', 'address'),
        }),
        (_('Academic & enrollment'), {
            'fields': (
                ('academic_year', 'grade_level'),
                'enrollment_status',
                ('transferred_from_school', 'transferred_to_school'),
            ),
        }),
        (_('Integration / special needs'), {
            'fields': (
                'is_integration_student',
                'disability_type',
                ('exempt_from_arabic', 'exempt_from_english', 'exempt_from_french'),
                'other_subject_exemptions',
            ),
            'classes': ('collapse',),
        }),
        (_('Parent & educational guardian'), {
            'fields': (
                ('parent_name', 'parent_phone'),
                'parent_email',
                'father_job',
                ('educational_guardian', 'educational_guardian_name'),
                'educational_guardian_phone',
            ),
        }),
        (_('Staff child'), {
            'fields': ('is_staff_child', ('staff_parent_name', 'staff_parent_job')),
            'classes': ('collapse',),
        }),
        (_('Finance'), {
            'fields': (('total_fees', 'total_payments', 'total_owed'),),
            'description': _('Totals are kept in sync by the Payments module; the amount owed is calculated.'),
        }),
        (_('System'), {
            'fields': (('created_at', 'updated_at'), 'site_link'),
            'classes': ('collapse',),
        }),
    )

    actions = [export_students_to_csv, archive_selected_students, 'mark_active', 'mark_inactive']

    formfield_overrides = {
        models.CharField: {'widget': TextInput(attrs={'size': '40'})},
        models.TextField: {'widget': Textarea(attrs={'rows': 3, 'cols': 60})},
    }

    # ---------- columns ----------
    @admin.display(description='')
    def student_icon(self, obj):
        if obj.is_integration_student:
            icon, color = 'fa-wheelchair', '#d97706'
        elif obj.student_type == 'EXPATRIATE':
            icon, color = 'fa-passport', '#0891b2'
        elif obj.gender == 'F':
            icon, color = 'fa-person-dress', '#db2777'
        elif obj.gender == 'M':
            icon, color = 'fa-person', '#2563eb'
        else:
            icon, color = 'fa-user', '#64748b'
        return format_html('<i class="fa-solid {}" style="color:{};font-size:18px"></i>', icon, color)

    @admin.display(description=_('Student'), ordering='name')
    def name_link(self, obj):
        return format_html(
            '<a href="{}"><strong><bdi>{}</bdi></strong></a>',
            reverse('admin:students_student_change', args=[obj.pk]),
            obj.name,
        )

    @admin.display(description=_('ID'))
    def identity(self, obj):
        if obj.national_number and len(str(obj.national_number)) == 14:
            n = str(obj.national_number)
            return format_html('<code>{} {} {}</code><br><small>National ID</small>', n[:1], n[1:7], n[7:])
        if obj.passport_number:
            return format_html('<code>{}</code><br><small>Passport</small>', obj.passport_number)
        return '—'

    @admin.display(description=_('Category'))
    def categories(self, obj):
        pills = []
        if obj.enrollment_status:
            pills.append(pill(obj.get_enrollment_status_display(), 'blue'))
        if obj.student_type == 'EXPATRIATE':
            pills.append(pill(_('Expatriate'), 'purple'))
        if obj.is_integration_student:
            pills.append(pill(_('Integration'), 'orange'))
        if obj.is_staff_child:
            pills.append(pill(_('Staff child'), 'green'))
        return format_html(' '.join(['{}'] * len(pills)), *pills) if pills else '—'

    @admin.display(description=_('Age / gender'), ordering='age')
    def age_gender(self, obj):
        age = f'{obj.age} yrs' if obj.age else '—'
        if obj.gender in ('M', 'F'):
            return format_html('{}<br>{}', age, pill(obj.get_gender_display(), 'blue' if obj.gender == 'M' else 'purple'))
        return age

    @admin.display(description=_('Grade / year'), ordering='grade_level__name')
    def academic_info(self, obj):
        grade = obj.grade_level.name if obj.grade_level else '—'
        level = obj.grade_level.education_level.name if obj.grade_level and obj.grade_level.education_level else ''
        year = str(obj.academic_year) if obj.academic_year else ''
        return format_html('<strong><bdi>{}</bdi></strong><br><small><bdi>{}</bdi></small><br><small class="quiet">{}</small>',
                           grade, level, year)

    @admin.display(description=_('Guardian'))
    def guardian(self, obj):
        name = obj.parent_name or obj.educational_guardian_name or '—'
        phone = obj.parent_phone or obj.educational_guardian_phone or ''
        relation = obj.get_educational_guardian_display() if obj.educational_guardian else ''
        return format_html('<bdi>{}</bdi><br><small>{}</small>{}', name, relation,
                           format_html('<br><small><i class="fa-solid fa-phone"></i> {}</small>', phone) if phone else '')

    @admin.display(description=_('Finance'), ordering='total_owed')
    def financial_status(self, obj):
        owed = obj.total_owed or Decimal('0')
        fees = obj.total_fees or Decimal('0')
        if owed <= 0:
            label, tone = _('Paid'), 'green'
        elif owed < fees:
            label, tone = _('Partial'), 'orange'
        else:
            label, tone = _('Unpaid'), 'red'
        return format_html('{}<br><small>Owed: <strong>{}</strong></small>', pill(label, tone), money(owed))

    @admin.display(description=_('Open in main system'))
    def site_link(self, obj):
        if not obj.pk:
            return '—'
        try:
            url = reverse('students:student_detail', args=[obj.pk])
        except Exception:
            return '—'
        return format_html('<a href="{}" target="_blank" rel="noopener">View student page ↗</a>', url)

    # ---------- actions ----------
    @admin.action(description=_('Mark selected students as active'))
    def mark_active(self, request, queryset):
        updated = queryset.update(is_active=True)
        self.message_user(request, f'{updated} student(s) marked as active.')

    @admin.action(description=_('Mark selected students as inactive'))
    def mark_inactive(self, request, queryset):
        updated = queryset.update(is_active=False)
        self.message_user(request, f'{updated} student(s) marked as inactive.')

    # ---------- list page summary ----------
    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        active = Student.objects.filter(is_active=True)
        extra_context['stats'] = [
            {'label': 'Active students', 'value': active.count(), 'tone': 'blue'},
            {'label': 'Boys', 'value': active.filter(gender='M').count(), 'tone': 'blue'},
            {'label': 'Girls', 'value': active.filter(gender='F').count(), 'tone': 'purple'},
            {'label': 'Expatriates', 'value': active.filter(student_type='EXPATRIATE').count(), 'tone': 'gray'},
            {'label': 'Integration', 'value': active.filter(is_integration_student=True).count(), 'tone': 'orange'},
            {'label': 'Staff children', 'value': active.filter(is_staff_child=True).count(), 'tone': 'green'},
            {'label': 'With balance due', 'value': active.filter(total_owed__gt=0).count(), 'tone': 'red'},
            {'label': 'Total owed', 'value': money(active.aggregate(t=Sum('total_owed'))['t']), 'tone': 'red'},
        ]
        extra_context['show_import_export'] = True
        return super().changelist_view(request, extra_context)


# ===================================
# User profiles
# ===================================

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'username', 'phone_number', 'address', 'account_status', 'created_at')
    list_filter = ('user__is_active', 'user__is_staff', 'user__is_superuser')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'phone_number', 'address')
    list_select_related = ('user',)
    autocomplete_fields = ('user',)
    readonly_fields = ('created_at',)
    ordering = ('user__username',)
    list_per_page = 50

    @admin.display(description=_('Full name'), ordering='user__first_name')
    def full_name(self, obj):
        return obj.user.get_full_name() or format_html('<em>{}</em>', obj.user.username)

    @admin.display(description=_('Username'), ordering='user__username')
    def username(self, obj):
        return format_html('<code>{}</code>', obj.user.username)

    @admin.display(description=_('Account'))
    def account_status(self, obj):
        if not obj.user.is_active:
            return pill(_('Disabled'), 'gray')
        if obj.user.is_superuser:
            return pill(_('Superuser'), 'red')
        if obj.user.is_staff:
            return pill(_('Staff'), 'orange')
        return pill(_('Active'), 'green')


# ===================================
# Archived students (read-only history)
# ===================================

@admin.register(ArchiveStudent)
class ArchiveStudentAdmin(admin.ModelAdmin):
    list_display = (
        'archive_name',
        'identity',
        'categories',
        'age_gender',
        'academic_info',
        'finance',
        'archived_date',
        'archived_reason',
        'archived_by',
    )
    list_filter = (
        'archive_gender',
        'archive_student_type',
        'archive_is_integration_student',
        'archive_is_staff_child',
        'archived_date',
    )
    search_fields = (
        'archive_name',
        'archive_national_number',
        'archive_passport_number',
        'archive_parent_name',
        'archive_parent_phone',
        'archived_reason',
    )
    list_select_related = ('archived_by',)
    date_hierarchy = 'archived_date'
    ordering = ('-archived_date',)
    list_per_page = 50

    fieldsets = (
        (_('Student'), {
            'fields': (
                'archive_name',
                ('archive_national_number', 'archive_passport_number'),
                ('archive_student_type', 'archive_nationality', 'archive_religion'),
                ('archive_age', 'archive_gender', 'archive_date_of_birth'),
            ),
        }),
        (_('Academic'), {
            'fields': (
                'archive_academic_year',
                'archive_grade_level',
                'archive_education_level',
                'archive_enrollment_status',
                ('archive_transferred_from_school', 'archive_transferred_to_school'),
            ),
        }),
        (_('Integration'), {
            'fields': ('archive_is_integration_student', 'archive_disability_type', 'archive_subject_exemptions'),
            'classes': ('collapse',),
        }),
        (_('Parent & staff'), {
            'fields': (
                ('archive_parent_name', 'archive_parent_phone'),
                'archive_father_job',
                ('archive_educational_guardian', 'archive_educational_guardian_name'),
                'archive_is_staff_child',
                ('archive_staff_parent_name', 'archive_staff_parent_job'),
            ),
            'classes': ('collapse',),
        }),
        (_('Finance'), {
            'fields': (('archive_total_fees', 'archive_total_payments', 'archive_total_owed'),),
        }),
        (_('Archive details'), {
            'fields': ('archived_date', 'archived_reason', 'archived_by'),
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        # The archive is a historical record: only the reason can be corrected.
        return [f.name for f in self.model._meta.fields if f.name not in ('id', 'archived_reason')]

    def has_add_permission(self, request):
        return False

    @admin.display(description=_('ID'))
    def identity(self, obj):
        if obj.archive_national_number:
            return format_html('<code>{}</code><br><small>National ID</small>', obj.archive_national_number)
        if obj.archive_passport_number:
            return format_html('<code>{}</code><br><small>Passport</small>', obj.archive_passport_number)
        return '—'

    @admin.display(description=_('Category'))
    def categories(self, obj):
        pills = []
        if obj.archive_student_type:
            pills.append(pill(obj.archive_student_type, 'blue'))
        if obj.archive_is_integration_student:
            pills.append(pill(_('Integration'), 'orange'))
        if obj.archive_is_staff_child:
            pills.append(pill(_('Staff child'), 'green'))
        return format_html(' '.join(['{}'] * len(pills)), *pills) if pills else '—'

    @admin.display(description=_('Age / gender'), ordering='archive_age')
    def age_gender(self, obj):
        age = f'{obj.archive_age} yrs' if obj.archive_age else '—'
        if obj.archive_gender in ('M', 'F'):
            return format_html('{}<br>{}', age, pill(obj.get_archive_gender_display(),
                                                       'blue' if obj.archive_gender == 'M' else 'purple'))
        return age

    @admin.display(description=_('Grade / year'))
    def academic_info(self, obj):
        return format_html('<strong><bdi>{}</bdi></strong><br><small><bdi>{}</bdi></small><br><small>{}</small>',
                           obj.archive_grade_level, obj.archive_education_level, obj.archive_academic_year)

    @admin.display(description=_('Finance'))
    def finance(self, obj):
        return format_html('Paid: <strong>{}</strong><br>Owed: <strong>{}</strong>',
                           money(obj.archive_total_payments), money(obj.archive_total_owed))

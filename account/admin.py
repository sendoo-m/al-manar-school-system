from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group, Permission
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from school_settings.models import SystemRole

from .models import User

# Fieldset titles — compared by identity in get_fieldsets(), never by text.
ACCOUNT = _('معلومات الحساب')
PERSONAL = _('المعلومات الشخصية')
BASIC_PERMISSIONS = _('الصلاحيات الأساسية')
ADVANCED_PERMISSIONS = _('صلاحيات متقدمة')
IMPORTANT_DATES = _('التواريخ المهمة')

# Role → auth group name. These are DATA (stored group names used by the main
# site's permission checks), so they must stay plain strings — never translated.
ROLE_GROUP_MAPPING = {
    'SYSTEM_ADMIN': 'مدير النظام',
    'SCHOOL_MANAGER': 'مدير المدرسة',
    'ACCOUNTANT': 'موظف الحسابات',
    'STUDENT_AFFAIRS': 'موظف شؤون الطلاب',
    'BOOKS_INVENTORY': 'موظف مخزن الكتب',
    'UNIFORMS_INVENTORY': 'موظف مخزن الملابس',
    'TREASURY_ADMIN': 'treasury_admin',
    'TREASURY_MANAGER': 'treasury_manager',
    'TREASURY_ACCOUNTANT': 'treasury_accountant',
    'TREASURY_CASHIER': 'treasury_cashier',
    'TREASURY_VIEWER': 'treasury_viewer',
    'INVENTORY_MANAGER': 'inventory_manager',
}
MANAGER_ROLES = ('SYSTEM_ADMIN', 'SCHOOL_MANAGER')


def _user_role(user):
    role = getattr(user, 'system_role', None)
    return role.role if role else None


class SystemRoleInline(admin.StackedInline):
    """Edit the user's system role directly on the user page."""

    model = SystemRole
    fk_name = 'user'
    extra = 0
    max_num = 1
    can_delete = True
    fieldsets = (
        (_('الدور والصلاحيات'), {
            'fields': ('role', 'is_active'),
            'description': _('تحديد دور المستخدم في النظام'),
        }),
    )


class CustomUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name', 'email')


class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    add_form = CustomUserCreationForm
    form = CustomUserChangeForm
    model = User
    inlines = [SystemRoleInline]
    list_display = (
        'username', 'full_name', 'email', 'role_badge', 'is_staff', 'is_superuser', 'is_active', 'last_login',
    )
    list_display_links = ('username', 'full_name')
    list_filter = ('is_active', 'is_staff', 'is_superuser', 'system_role__role', 'system_role__is_active', 'groups')
    list_select_related = ('system_role',)
    search_fields = ('username', 'first_name', 'last_name', 'email', 'national_id')
    ordering = ('username',)
    date_hierarchy = 'date_joined'
    list_per_page = 50
    readonly_fields = ('last_login', 'date_joined')

    fieldsets = (
        (ACCOUNT, {'fields': ('username', 'password')}),
        (PERSONAL, {'fields': ('first_name', 'last_name', 'email', 'date_of_enrollment', 'national_id')}),
        (BASIC_PERMISSIONS, {
            'fields': ('is_active', 'is_staff', 'is_superuser'),
            'description': _('الصلاحيات الأساسية - الدور يُحدد في القسم أدناه'),
        }),
        (ADVANCED_PERMISSIONS, {
            'fields': ('groups', 'user_permissions'),
            'classes': ('collapse',),
            'description': _('تُحدد تلقائياً حسب الدور - لا تعدلها يدوياً إلا عند الحاجة'),
        }),
        (IMPORTANT_DATES, {'fields': ('last_login', 'date_joined'), 'classes': ('collapse',)}),
    )
    add_fieldsets = (
        (_('معلومات الحساب الأساسية'), {
            'classes': ('wide',),
            'fields': ('username', 'password1', 'password2'),
            'description': _('أدخل اسم المستخدم وكلمة المرور'),
        }),
        (PERSONAL, {
            'classes': ('wide',),
            'fields': ('first_name', 'last_name', 'email', 'date_of_enrollment', 'national_id'),
        }),
        (BASIC_PERMISSIONS, {
            'classes': ('wide',),
            'fields': ('is_active', 'is_staff', 'is_superuser'),
        }),
    )

    @admin.display(description=_('الاسم الكامل'), ordering='first_name')
    def full_name(self, obj):
        return obj.get_full_name() or '—'

    @admin.display(description=_('الدور'), ordering='system_role__role')
    def role_badge(self, obj):
        role = getattr(obj, 'system_role', None)
        if obj.is_superuser and not role:
            return format_html('<span class="pill pill-purple">{}</span>', _('مدير النظام الأعلى'))
        if not role:
            return format_html('<span class="pill pill-gray">{}</span>', _('بدون دور'))
        css = 'pill-blue' if role.is_active else 'pill-gray'
        return format_html('<span class="pill {}">{}</span>', css, role.get_role_display())

    # ------------------------------------------------------------------
    # Role → groups
    # ------------------------------------------------------------------
    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        user = form.instance
        if hasattr(user, 'system_role'):
            self.assign_user_permissions(user.system_role)

    def assign_user_permissions(self, system_role):
        """Put the user in the auth group that matches their role."""
        user = system_role.user
        role = system_role.role
        if system_role.is_active and role in ROLE_GROUP_MAPPING:
            group, _created = Group.objects.get_or_create(name=ROLE_GROUP_MAPPING[role])
            if not user.is_superuser:
                user.groups.clear()
            user.groups.add(group)
            if not user.is_staff:
                user.is_staff = True
                user.save(update_fields=['is_staff'])
        elif not system_role.is_active:
            if not user.is_superuser:
                user.groups.clear()
                if user.is_staff:
                    user.is_staff = False
                    user.save(update_fields=['is_staff'])

    # ------------------------------------------------------------------
    # Permissions: only superusers manage superuser status, groups and permissions
    # ------------------------------------------------------------------
    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if request.user.is_superuser:
            return fieldsets
        result = []
        for name, options in fieldsets:
            if name is ADVANCED_PERMISSIONS:
                continue
            if name is BASIC_PERMISSIONS:
                options = {**options, 'fields': ('is_active', 'is_staff')}
            result.append((name, options))
        return result

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.extend(['is_superuser', 'groups', 'user_permissions'])
            if _user_role(request.user) not in MANAGER_ROLES or obj == request.user:
                readonly.append('is_staff')
        return list(dict.fromkeys(readonly))

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj == request.user:
            return False
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return request.user.is_superuser or _user_role(request.user) in MANAGER_ROLES

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj == request.user:
            return True
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return request.user.is_superuser or _user_role(request.user) in MANAGER_ROLES

    def has_add_permission(self, request):
        return request.user.is_superuser or _user_role(request.user) in MANAGER_ROLES


def create_user_groups():
    """
    Create the role groups with their permissions.

    Run manually (shell / management command) after migrations — never at import time.
    Group names are data used by the main site, so they stay in Arabic.
    """
    groups_permissions = {
        'مدير النظام': None,  # all permissions
        'مدير المدرسة': [
            'view_user', 'change_user', 'add_user',
            'add_student', 'change_student', 'view_student', 'delete_student',
            'add_classroom', 'change_classroom', 'view_classroom',
            'view_tuition', 'change_tuition',
            'add_expense', 'change_expense', 'view_expense',
            'view_systemsettings', 'change_systemsettings',
            'view_systemrole', 'change_systemrole', 'add_systemrole',
        ],
        'موظف الحسابات': [
            'view_student',
            'add_tuition', 'change_tuition', 'view_tuition',
            'add_expense', 'change_expense', 'view_expense',
            'view_systemsettings',
        ],
        'موظف شؤون الطلاب': [
            'add_student', 'change_student', 'view_student',
            'view_classroom',
            'add_archivestudent', 'change_archivestudent', 'view_archivestudent',
            'view_tuition',
        ],
        'موظف مخزن الكتب': ['view_student', 'view_classroom'],
        'موظف مخزن الملابس': ['view_student', 'view_classroom'],
        'treasury_admin': None,
        'treasury_manager': ['view_student', 'view_tuition', 'change_tuition', 'view_systemsettings'],
        'treasury_accountant': ['view_student', 'add_tuition', 'change_tuition', 'view_tuition'],
        'treasury_cashier': ['view_student', 'add_tuition', 'view_tuition'],
        'treasury_viewer': ['view_student', 'view_tuition'],
        'inventory_manager': ['view_student', 'view_classroom'],
    }

    created_groups = []
    for group_name, permission_codenames in groups_permissions.items():
        group, created = Group.objects.get_or_create(name=group_name)
        if permission_codenames is None:
            permissions = Permission.objects.all()
        else:
            permissions = Permission.objects.filter(codename__in=permission_codenames)
        group.permissions.set(permissions)
        if created:
            created_groups.append(group_name)
    return created_groups

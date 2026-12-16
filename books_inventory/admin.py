"""
Admin for the books & supplies inventory.

Stock counters (total / available / distributed / damaged) are read-only here:
they change only through receipt items and distribution items (see adjust_item_stock).
"""
import csv
from datetime import datetime

from django import forms
from django.contrib import admin
from django.db.models import Count, F
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy as _

from .models import (
    Book,
    BookDistributionItem,
    BookReceiptItem,
    Notebook,
    NotebookDistributionItem,
    NotebookReceiptItem,
    SchoolSupply,
    ShortageReport,
    StockReceipt,
    StockShortage,
    StudentDistribution,
    Subject,
    Supplier,
    SupplyDistributionItem,
    SupplyReceiptItem,
)

STOCK_FIELDS = ('total_stock', 'available_stock', 'distributed_count', 'damaged_count')
AUDIT = _('معلومات النظام')


def pill(text, tone='gray'):
    return format_html('<span class="pill pill-{}">{}</span>', tone, text)


def active_pill(is_active):
    return pill(_('نشط'), 'green') if is_active else pill(_('غير نشط'), 'gray')


@admin.action(description=_('تصدير المحدد إلى CSV'))
def export_selected_to_csv(modeladmin, request, queryset):
    meta = modeladmin.model._meta
    field_names = [field.name for field in meta.fields]
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = (
        f'attachment; filename={meta.model_name}_{datetime.now().strftime("%Y%m%d")}.csv')
    writer = csv.writer(response)
    writer.writerow([str(meta.get_field(name).verbose_name) for name in field_names])
    for obj in queryset:
        writer.writerow([getattr(obj, name) for name in field_names])
    return response


class LowStockFilter(admin.SimpleListFilter):
    title = _('حالة المخزون')
    parameter_name = 'stock'

    def lookups(self, request, model_admin):
        return (('out', _('نفد المخزون')), ('low', _('مخزون منخفض')), ('ok', _('متوفر')))

    def queryset(self, request, queryset):
        if self.value() == 'out':
            return queryset.filter(available_stock__lte=0)
        if self.value() == 'low':
            return queryset.filter(available_stock__gt=0, available_stock__lte=F('minimum_stock_level'))
        if self.value() == 'ok':
            return queryset.filter(available_stock__gt=F('minimum_stock_level'))
        return queryset


class StockItemAdmin(admin.ModelAdmin):
    """Shared behaviour for books, notebooks and supplies."""

    list_filter = (LowStockFilter, 'is_active')
    readonly_fields = STOCK_FIELDS + ('created_at', 'updated_at')
    filter_horizontal = ('grade_levels',)
    actions = (export_selected_to_csv,)
    list_per_page = 50

    @admin.display(description=_('المخزون'), ordering='available_stock')
    def stock(self, obj):
        return format_html('<strong>{}</strong> <span class="quiet">/ {}</span>', obj.available_stock, obj.total_stock)

    @admin.display(description=_('حالة المخزون'))
    def stock_status(self, obj):
        if obj.available_stock <= 0:
            return pill(_('نفد المخزون'), 'red')
        if obj.available_stock <= obj.minimum_stock_level:
            return pill(_('مخزون منخفض'), 'orange')
        return pill(_('متوفر'), 'green')

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


# ======================================================================
# Catalog
# ======================================================================

@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'contact_person', 'phone_number', 'email', 'receipts', 'status_badge')
    list_filter = ('is_active',)
    search_fields = ('name', 'contact_person', 'phone_number', 'email')
    readonly_fields = ('created_at', 'updated_at')
    actions = (export_selected_to_csv,)
    fieldsets = (
        (None, {'fields': ('name', 'contact_person', ('phone_number', 'email'), 'address', 'is_active', 'notes')}),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_receipts=Count('stockreceipt'))

    @admin.display(description=_('الإيصالات'), ordering='_receipts')
    def receipts(self, obj):
        return obj._receipts

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'name_en', 'code', 'color_swatch', 'is_core_subject', 'weekly_hours', 'books',
                    'status_badge')
    list_filter = ('is_core_subject', 'is_active', 'education_levels')
    search_fields = ('name', 'name_en', 'code', 'subject_code')
    filter_horizontal = ('grade_levels', 'education_levels')
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('name',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_books=Count('book'))

    @admin.display(description=_('الكتب'), ordering='_books')
    def books(self, obj):
        return obj._books

    @admin.display(description=_('اللون'))
    def color_swatch(self, obj):
        if not obj.color:
            return '—'
        return format_html('<span style="display:inline-block;width:16px;height:16px;border-radius:4px;'
                           'background:{};vertical-align:middle"></span>', obj.color)

    @admin.display(description=_('الحالة'), ordering='is_active')
    def status_badge(self, obj):
        return active_pill(obj.is_active)


@admin.register(Book)
class BookAdmin(StockItemAdmin):
    list_display = ('title', 'subject', 'book_type', 'term', 'academic_year', 'stock', 'minimum_stock_level',
                    'stock_status', 'cost_price', 'status_badge')
    list_filter = (LowStockFilter, 'book_type', 'term', 'subject', 'grade_levels', 'is_active')
    list_select_related = ('subject',)
    search_fields = ('title', 'description', 'subject__name')
    autocomplete_fields = ('subject',)
    fieldsets = (
        (_('الكتاب'), {'fields': ('title', ('subject', 'book_type'), ('academic_year', 'term', 'edition_year'),
                                  'pages_count', 'grade_levels', 'description', 'is_active')}),
        (_('المخزون'), {
            'fields': (STOCK_FIELDS, ('minimum_stock_level', 'cost_price')),
            'description': _('يتغير المخزون فقط من خلال إيصالات الاستلام وعمليات التوزيع.'),
        }),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(Notebook)
class NotebookAdmin(StockItemAdmin):
    list_display = ('name', 'notebook_type', 'size', 'pages_count', 'stock', 'minimum_stock_level',
                    'stock_status', 'cost_price', 'status_badge')
    list_filter = (LowStockFilter, 'notebook_type', 'size', 'is_active')
    search_fields = ('name',)
    fieldsets = (
        (_('الكراسة'), {'fields': ('name', ('notebook_type', 'size'), 'pages_count', 'grade_levels', 'is_active')}),
        (_('المخزون'), {
            'fields': (STOCK_FIELDS, ('minimum_stock_level', 'cost_price')),
            'description': _('يتغير المخزون فقط من خلال إيصالات الاستلام وعمليات التوزيع.'),
        }),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SchoolSupply)
class SchoolSupplyAdmin(StockItemAdmin):
    list_display = ('name', 'category', 'unit', 'stock', 'minimum_stock_level', 'stock_status', 'cost_price',
                    'status_badge')
    list_filter = (LowStockFilter, 'category', 'is_active')
    search_fields = ('name', 'description')
    fieldsets = (
        (_('الأداة المدرسية'), {'fields': ('name', ('category', 'unit'), 'grade_levels', 'description', 'is_active')}),
        (_('المخزون'), {
            'fields': (STOCK_FIELDS, ('minimum_stock_level', 'cost_price')),
            'description': _('يتغير المخزون فقط من خلال إيصالات الاستلام وعمليات التوزيع.'),
        }),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


# ======================================================================
# Stock receipts
# ======================================================================

class ReceiptItemInline(admin.TabularInline):
    """Stock is added when an item is created; existing items are locked (delete and re-add to correct)."""

    extra = 0
    readonly_fields = ('total_cost',)

    def has_change_permission(self, request, obj=None):
        # existing rows render read-only; new rows can still be added
        return False


class BookReceiptItemInline(ReceiptItemInline):
    model = BookReceiptItem
    fields = ('book', 'quantity_received', 'quantity_damaged', 'unit_cost', 'total_cost')
    autocomplete_fields = ('book',)


class NotebookReceiptItemInline(ReceiptItemInline):
    model = NotebookReceiptItem
    fields = ('notebook', 'quantity_received', 'quantity_damaged', 'unit_cost', 'total_cost')
    autocomplete_fields = ('notebook',)


class SupplyReceiptItemInline(ReceiptItemInline):
    model = SupplyReceiptItem
    fields = ('supply', 'quantity_received', 'quantity_damaged', 'unit_cost', 'total_cost')
    autocomplete_fields = ('supply',)


RECEIPT_INLINES = {
    'BOOKS': BookReceiptItemInline,
    'NOTEBOOKS': NotebookReceiptItemInline,
    'SUPPLIES': SupplyReceiptItemInline,
}


@admin.register(StockReceipt)
class StockReceiptAdmin(admin.ModelAdmin):
    list_display = ('receipt_number', 'receipt_date', 'supplier', 'receipt_type', 'total_items', 'damaged_items',
                    'total_cost', 'invoice_number', 'received_by')
    list_filter = ('receipt_type', 'supplier', 'receipt_date')
    list_select_related = ('supplier', 'received_by')
    search_fields = ('receipt_number', 'supplier__name', 'invoice_number')
    autocomplete_fields = ('supplier',)
    date_hierarchy = 'receipt_date'
    ordering = ('-receipt_date', '-receipt_number')
    readonly_fields = ('receipt_number', 'received_by', 'created_at', 'updated_at')
    actions = (export_selected_to_csv,)
    fieldsets = (
        (_('الإيصال'), {'fields': ('receipt_number', ('supplier', 'receipt_type'), ('receipt_date', 'invoice_number'),
                                    'received_by', 'notes')}),
        (_('الإجماليات'), {'fields': (('total_items', 'damaged_items', 'total_cost'),)}),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def get_inlines(self, request, obj=None):
        # Items are added after the receipt type is chosen (save once, then add items).
        inline = RECEIPT_INLINES.get(obj.receipt_type) if obj else None
        return [inline] if inline else []

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append('receipt_type')  # changing the type would orphan its items
        return fields

    def save_model(self, request, obj, form, change):
        if not obj.received_by_id:
            obj.received_by = request.user
        super().save_model(request, obj, form, change)


# ======================================================================
# Distributions to students
# ======================================================================

class DistributionItemForm(forms.ModelForm):
    """Refuse distributing more than the available stock."""

    item_field = None

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get(self.item_field)
        if not item:
            return cleaned
        qty = cleaned.get('quantity_distributed') or 0
        new_effect = qty if (cleaned.get('is_distributed') and qty > 0) else 0
        old_effect = 0
        if self.instance.pk:
            old_effect = self.instance.quantity_distributed if (
                self.instance.is_distributed and self.instance.quantity_distributed > 0) else 0
            if getattr(self.instance, f'{self.item_field}_id') != item.pk:
                old_effect = 0
        if new_effect - old_effect > item.available_stock:
            raise forms.ValidationError(
                gettext('الكمية المتاحة من «%(item)s» هي %(available)s فقط.')
                % {'item': item, 'available': item.available_stock})
        return cleaned


def _distribution_form(field):
    return type(f'{field.title()}DistributionItemForm', (DistributionItemForm,),
                {'item_field': field, 'Meta': type('Meta', (), {'fields': '__all__'})})


class DistributionItemInline(admin.TabularInline):
    extra = 0
    readonly_fields = ('distribution_date',)


class BookDistributionItemInline(DistributionItemInline):
    model = BookDistributionItem
    form = _distribution_form('book')
    fields = ('book', 'quantity_requested', 'quantity_distributed', 'is_distributed', 'distribution_date', 'notes')
    autocomplete_fields = ('book',)


class NotebookDistributionItemInline(DistributionItemInline):
    model = NotebookDistributionItem
    form = _distribution_form('notebook')
    fields = ('notebook', 'quantity_requested', 'quantity_distributed', 'is_distributed', 'distribution_date',
              'notes')
    autocomplete_fields = ('notebook',)


class SupplyDistributionItemInline(DistributionItemInline):
    model = SupplyDistributionItem
    form = _distribution_form('supply')
    fields = ('supply', 'quantity_requested', 'quantity_distributed', 'is_distributed', 'distribution_date', 'notes')
    autocomplete_fields = ('supply',)


DISTRIBUTION_TONES = {'PENDING': 'orange', 'PARTIAL': 'blue', 'COMPLETED': 'green', 'CANCELLED': 'gray'}


@admin.register(StudentDistribution)
class StudentDistributionAdmin(admin.ModelAdmin):
    list_display = ('student', 'student_grade', 'distribution_date', 'total_items', 'verified_badge', 'status_badge',
                    'distributed_by')
    list_filter = ('status', 'first_installment_verified', 'distribution_date')
    list_select_related = ('student', 'student__grade_level', 'distributed_by')
    search_fields = ('student__name', 'student__national_number')
    autocomplete_fields = ('student',)
    date_hierarchy = 'distribution_date'
    ordering = ('-distribution_date',)
    inlines = (BookDistributionItemInline, NotebookDistributionItemInline, SupplyDistributionItemInline)
    readonly_fields = ('distributed_by', 'verification_date', 'created_at', 'updated_at')
    fieldsets = (
        (_('التوزيع'), {'fields': ('student', ('distribution_date', 'status'), 'distributed_by', 'total_items',
                                   'notes')}),
        (_('التحقق من القسط الأول'), {'fields': ('first_installment_verified', 'verification_date',
                                                 'verification_notes')}),
        (AUDIT, {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    @admin.display(description=_('الصف'), ordering='student__grade_level__name')
    def student_grade(self, obj):
        return obj.student.grade_level or '—'

    @admin.display(description=_('القسط الأول'), ordering='first_installment_verified')
    def verified_badge(self, obj):
        return pill(_('تم التحقق'), 'green') if obj.first_installment_verified else pill(_('لم يتم التحقق'), 'orange')

    @admin.display(description=_('الحالة'), ordering='status')
    def status_badge(self, obj):
        return pill(obj.get_status_display(), DISTRIBUTION_TONES.get(obj.status, 'gray'))

    def save_model(self, request, obj, form, change):
        if not obj.distributed_by_id:
            obj.distributed_by = request.user
        if obj.first_installment_verified and not obj.verification_date:
            obj.verification_date = timezone.now()
        super().save_model(request, obj, form, change)


# ======================================================================
# Shortages
# ======================================================================

PRIORITY_TONES = {'URGENT': 'red', 'HIGH': 'red', 'MEDIUM': 'orange', 'LOW': 'gray'}
SHORTAGE_TONES = {'REPORTED': 'orange', 'PENDING': 'orange', 'ACKNOWLEDGED': 'blue', 'IN_PROGRESS': 'blue',
                  'ORDERED': 'purple', 'RESOLVED': 'green', 'CANCELLED': 'gray'}


@admin.register(StockShortage)
class StockShortageAdmin(admin.ModelAdmin):
    list_display = ('item_name', 'item_type', 'current_stock', 'required_quantity', 'shortage_quantity',
                    'priority_badge', 'status_badge', 'reported_by', 'reported_date')
    list_filter = ('status', 'priority', 'item_type', 'reported_date')
    list_select_related = ('reported_by',)
    search_fields = ('item_name', 'notes')
    raw_id_fields = ('book', 'notebook', 'supply')
    date_hierarchy = 'reported_date'
    ordering = ('-reported_date',)
    readonly_fields = ('reported_by', 'reported_date', 'resolved_date')
    actions = ('mark_resolved',)

    @admin.display(description=_('الأولوية'), ordering='priority')
    def priority_badge(self, obj):
        return pill(obj.get_priority_display(), PRIORITY_TONES.get(obj.priority, 'gray'))

    @admin.display(description=_('الحالة'), ordering='status')
    def status_badge(self, obj):
        return pill(obj.get_status_display(), SHORTAGE_TONES.get(obj.status, 'gray'))

    @admin.action(description=_('تحديد كمحلول'))
    def mark_resolved(self, request, queryset):
        updated = queryset.exclude(status='RESOLVED').update(status='RESOLVED', resolved_date=timezone.now())
        self.message_user(request, gettext('تم تحديث %(count)s سجل.') % {'count': updated})

    def save_model(self, request, obj, form, change):
        if not obj.reported_by_id:
            obj.reported_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(ShortageReport)
class ShortageReportAdmin(admin.ModelAdmin):
    list_display = ('item_name', 'item_type', 'current_stock', 'requested_quantity', 'priority_badge',
                    'status_badge', 'reported_by', 'report_date', 'resolved_by')
    list_filter = ('status', 'priority', 'item_type', 'report_date')
    list_select_related = ('reported_by', 'resolved_by')
    search_fields = ('item_name', 'notes')
    date_hierarchy = 'report_date'
    ordering = ('-report_date',)
    readonly_fields = ('reported_by', 'report_date', 'resolved_by', 'resolved_date')
    actions = ('mark_resolved',)

    @admin.display(description=_('الأولوية'), ordering='priority')
    def priority_badge(self, obj):
        return pill(obj.get_priority_display(), PRIORITY_TONES.get(obj.priority, 'gray'))

    @admin.display(description=_('الحالة'), ordering='status')
    def status_badge(self, obj):
        return pill(obj.get_status_display(), SHORTAGE_TONES.get(obj.status, 'gray'))

    @admin.action(description=_('تحديد كمحلول'))
    def mark_resolved(self, request, queryset):
        count = 0
        for report in queryset.exclude(status='RESOLVED'):
            report.mark_as_resolved(request.user)
            count += 1
        self.message_user(request, gettext('تم تحديث %(count)s سجل.') % {'count': count})

    def save_model(self, request, obj, form, change):
        if not obj.reported_by_id:
            obj.reported_by = request.user
        super().save_model(request, obj, form, change)

"""
Payments admin (English).

Money rules:
- A tuition's paid amount is never typed in by hand. It is the sum of its payment
  records, so it always matches the receipts and the treasury.
- Every payment record posts to the treasury through payments/signals.py.
  Saving, changing or deleting a record here keeps the treasury and the tuition
  in step.
"""
import csv
from decimal import Decimal

from django import forms
from django.contrib import admin
from django.db import transaction as db_transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import Discount, PaymentRecord, PaymentSettings, Tuition

STATUS_PILLS = {
    'PAID': 'pill-green',
    'PARTIALLY_PAID': 'pill-blue',
    'PENDING': 'pill-orange',
    'OVERDUE': 'pill-red',
    'CANCELLED': 'pill-gray',
}


def money(value):
    try:
        return f'{Decimal(value or 0):,.2f}'
    except Exception:  # noqa: BLE001
        return '0.00'


def money_cell(value, css=''):
    return format_html('<span style="font-variant-numeric:tabular-nums" class="{}">{}</span>', css, money(value))


def recalculate_tuition(tuition):
    """Set the tuition's paid amount from its payment records and save it."""
    total = tuition.payment_records.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')
    if tuition.amount_paid != total:
        tuition.amount_paid = total
        if total > 0 and not tuition.payment_date:
            tuition.payment_date = timezone.now()
        tuition.save()


# ---------------------------------------------------------------------------
# Payment records
# ---------------------------------------------------------------------------

class PaymentRecordForm(forms.ModelForm):
    class Meta:
        model = PaymentRecord
        fields = ('tuition', 'amount_paid', 'payment_method', 'payment_user', 'notes')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'payment_user' in self.fields:
            self.fields['payment_user'].required = False
            self.fields['payment_user'].help_text = 'Leave empty to use your username.'

    def clean(self):
        cleaned = super().clean()
        tuition = cleaned.get('tuition')
        if tuition is None and self.instance.tuition_id:
            tuition = self.instance.tuition
        amount = cleaned.get('amount_paid')
        if tuition is None or tuition.pk is None or amount is None:
            return cleaned
        if amount <= 0:
            raise forms.ValidationError('The amount must be greater than zero.')
        if tuition.payment_status == 'CANCELLED':
            raise forms.ValidationError('This installment is cancelled; payments cannot be recorded on it.')

        others = tuition.payment_records.exclude(pk=self.instance.pk).aggregate(
            total=Sum('amount_paid'))['total'] or Decimal('0.00')
        allowed = (tuition.amount_tuition or Decimal('0.00')) - (tuition.discount_amount or Decimal('0.00')) - others
        allow_over = getattr(PaymentSettings.get_settings(), 'allow_overpayment', False)
        if amount > allowed and not allow_over:
            raise forms.ValidationError(
                f'The amount exceeds what is left on this installment ({money(max(allowed, 0))}).')
        return cleaned


class PaymentRecordInline(admin.TabularInline):
    model = PaymentRecord
    form = PaymentRecordForm
    extra = 0
    fields = ('payment_date', 'amount_paid', 'payment_method', 'payment_user', 'notes')
    readonly_fields = ('payment_date',)
    can_delete = False
    show_change_link = True
    verbose_name = 'payment'
    verbose_name_plural = 'Payments (each one is posted to the treasury)'

    def get_readonly_fields(self, request, obj=None):
        # Existing payments are changed from their own page, so the treasury reversal is explicit.
        return ('payment_date',)

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PaymentRecord)
class PaymentRecordAdmin(admin.ModelAdmin):
    form = PaymentRecordForm
    list_display = ('receipt', 'student', 'installment', 'amount', 'payment_method', 'payment_user',
                    'payment_date', 'treasury_status')
    list_filter = ('payment_method', 'payment_date', 'tuition__fee_type')
    search_fields = ('tuition__student__name', 'tuition__student__national_number',
                     'tuition__receipt_number', 'payment_user')
    autocomplete_fields = ('tuition',)
    list_select_related = ('tuition', 'tuition__student')
    date_hierarchy = 'payment_date'
    ordering = ('-payment_date',)
    list_per_page = 50
    readonly_fields = ('payment_date', 'treasury_status')
    fieldsets = (
        ('Payment', {'fields': ('tuition', 'amount_paid', 'payment_method', 'payment_user', 'notes')}),
        ('Status', {'fields': ('payment_date', 'treasury_status')}),
    )

    @admin.display(description='Receipt', ordering='tuition__receipt_number')
    def receipt(self, obj):
        return obj.tuition.receipt_number or f'#{obj.pk}'

    @admin.display(description='Student', ordering='tuition__student__name')
    def student(self, obj):
        return format_html('<bdi>{}</bdi>', obj.tuition.student.name if obj.tuition.student_id else '-')

    @admin.display(description='Installment', ordering='tuition__installment_number')
    def installment(self, obj):
        return f'{obj.tuition.get_fee_type_display()} #{obj.tuition.installment_number}'

    @admin.display(description='Amount', ordering='amount_paid')
    def amount(self, obj):
        return money_cell(obj.amount_paid)

    @admin.display(description='Treasury')
    def treasury_status(self, obj):
        if not obj.pk:
            return '-'
        from .treasury_sync import get_active_transaction

        trx = get_active_transaction(obj.pk)
        if trx is None:
            return format_html('<span class="pill pill-orange">Not posted</span>')
        url = reverse('admin:treasury_management_transaction_change', args=[trx.pk])
        return format_html('<a class="pill pill-green" href="{}">Posted · {}</a>', url, trx.transaction_number)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)  # deleting a payment is a refund: one at a time, on purpose
        return actions

    def save_model(self, request, obj, form, change):
        if not obj.payment_user:
            obj.payment_user = request.user.get_username()
        with db_transaction.atomic():
            super().save_model(request, obj, form, change)
            recalculate_tuition(obj.tuition)

    def delete_model(self, request, obj):
        tuition = obj.tuition
        with db_transaction.atomic():
            super().delete_model(request, obj)
            recalculate_tuition(tuition)


# ---------------------------------------------------------------------------
# Tuition / installments
# ---------------------------------------------------------------------------

@admin.action(description='Export selected installments to CSV')
def export_tuitions_csv(modeladmin, request, queryset):
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="installments_{timezone.now():%Y%m%d_%H%M}.csv"'
    writer = csv.writer(response)
    writer.writerow(['Student', 'National ID', 'Fee type', 'Installment', 'Amount', 'Discount', 'Paid',
                     'Remaining', 'Status', 'Due date', 'Payment date', 'Method', 'Cashier', 'Receipt'])
    for t in queryset.select_related('student'):
        writer.writerow([
            t.student.name if t.student_id else '', t.student.national_number if t.student_id else '',
            t.get_fee_type_display(), t.installment_number, t.amount_tuition, t.discount_amount, t.amount_paid,
            t.remaining_amount, t.get_payment_status_display(),
            t.due_date.isoformat() if t.due_date else '',
            t.payment_date.strftime('%Y-%m-%d %H:%M') if t.payment_date else '',
            t.get_payment_method_display(), t.payment_user, t.receipt_number,
        ])
    return response


class OverdueFilter(admin.SimpleListFilter):
    title = 'due date'
    parameter_name = 'due'

    def lookups(self, request, model_admin):
        return (('overdue', 'Overdue'), ('week', 'Due within 7 days'), ('none', 'No due date'))

    def queryset(self, request, queryset):
        today = timezone.localdate()
        open_qs = queryset.exclude(payment_status__in=('PAID', 'CANCELLED'))
        if self.value() == 'overdue':
            return open_qs.filter(due_date__lt=today)
        if self.value() == 'week':
            return open_qs.filter(due_date__gte=today, due_date__lte=today + timezone.timedelta(days=7))
        if self.value() == 'none':
            return queryset.filter(due_date__isnull=True)
        return queryset


@admin.register(Tuition)
class TuitionAdmin(admin.ModelAdmin):
    list_display = ('student_name', 'fee_type', 'installment_number', 'amount', 'paid', 'remaining',
                    'status', 'due', 'receipt_number')
    list_display_links = ('student_name',)
    list_filter = ('payment_status', OverdueFilter, 'fee_type', 'payment_method', 'academic_year', 'created_date')
    search_fields = ('student__name', 'student__national_number', 'receipt_number', 'payment_user', 'fee_name')
    autocomplete_fields = ('student',)
    raw_id_fields = ('applied_discount',)
    list_select_related = ('student', 'academic_year')
    date_hierarchy = 'created_date'
    ordering = ('-created_date', 'student__name', 'installment_number')
    list_per_page = 50
    actions = (export_tuitions_csv,)
    inlines = (PaymentRecordInline,)
    readonly_fields = ('amount_paid', 'remaining_display', 'payment_status', 'payment_date', 'receipt_number',
                       'created_date', 'updated_date')
    fieldsets = (
        ('Installment', {'fields': ('student', 'academic_year', 'fee_type', 'fee_name', 'installment_number',
                                    'amount_tuition', 'due_date')}),
        ('Discount', {'fields': ('applied_discount', 'discount_amount'), 'classes': ('collapse',)}),
        ('Payment status', {
            'fields': ('amount_paid', 'remaining_display', 'payment_status', 'payment_method', 'payment_user',
                       'payment_date', 'receipt_number'),
            'description': 'The paid amount is the total of the payments below. Add a payment to change it.',
        }),
        ('Notes', {'fields': ('notes',), 'classes': ('collapse',)}),
        ('Record', {'fields': ('created_date', 'updated_date'), 'classes': ('collapse',)}),
    )

    @admin.display(description='Student', ordering='student__name')
    def student_name(self, obj):
        if not obj.student_id:
            return '-'
        return format_html('<bdi>{}</bdi><br><small class="quiet">{}</small>',
                           obj.student.name, obj.student.national_number or '')

    @admin.display(description='Amount', ordering='amount_tuition')
    def amount(self, obj):
        return money_cell(obj.amount_tuition)

    @admin.display(description='Paid', ordering='amount_paid')
    def paid(self, obj):
        return money_cell(obj.amount_paid)

    @admin.display(description='Remaining')
    def remaining(self, obj):
        value = obj.remaining_amount
        return money_cell(value, 'pill pill-red' if value > 0 and obj.is_overdue else '')

    @admin.display(description='Remaining')
    def remaining_display(self, obj):
        return money(obj.remaining_amount) if obj.pk else '-'

    @admin.display(description='Status', ordering='payment_status')
    def status(self, obj):
        return format_html('<span class="pill {}">{}</span>', STATUS_PILLS.get(obj.payment_status, 'pill-gray'),
                           obj.get_payment_status_display())

    @admin.display(description='Due', ordering='due_date')
    def due(self, obj):
        if not obj.due_date:
            return '-'
        if obj.is_overdue:
            days = (timezone.localdate() - obj.due_date).days
            return format_html('{}<br><small class="pill pill-red">{} days late</small>', obj.due_date, days)
        return obj.due_date

    def has_delete_permission(self, request, obj=None):
        # An installment with payments is cancelled from the payments app (which reverses
        # the treasury), never deleted.
        if obj is not None and obj.payment_records.exists():
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        with db_transaction.atomic():
            for inst in instances:
                if isinstance(inst, PaymentRecord) and not inst.payment_user:
                    inst.payment_user = request.user.get_username()
                inst.save()
            formset.save_m2m()
            if formset.model is PaymentRecord:
                recalculate_tuition(form.instance)


# ---------------------------------------------------------------------------
# Discounts & settings
# ---------------------------------------------------------------------------

@admin.register(Discount)
class DiscountAdmin(admin.ModelAdmin):
    list_display = ('student_name', 'value', 'academic_year', 'reason_short', 'is_active', 'created_date')
    list_filter = ('is_active', 'academic_year', 'created_date')
    search_fields = ('student__name', 'student__national_number', 'reason')
    autocomplete_fields = ('student',)
    list_select_related = ('student', 'academic_year')
    list_editable = ('is_active',)
    readonly_fields = ('created_date',)
    ordering = ('-created_date',)
    list_per_page = 50
    fieldsets = (
        ('Discount', {'fields': ('student', 'academic_year', ('discount_amount', 'discount_percentage'), 'reason')}),
        ('Status', {'fields': ('is_active', 'created_date')}),
    )

    @admin.display(description='Student', ordering='student__name')
    def student_name(self, obj):
        return format_html('<bdi>{}</bdi>', obj.student.name if obj.student_id else '-')

    @admin.display(description='Value')
    def value(self, obj):
        if obj.discount_amount:
            return money_cell(obj.discount_amount)
        if obj.discount_percentage:
            return f'{obj.discount_percentage}%'
        return '-'

    @admin.display(description='Reason')
    def reason_short(self, obj):
        text = obj.reason or ''
        return format_html('<bdi>{}</bdi>', text[:60] + ('…' if len(text) > 60 else ''))


@admin.register(PaymentSettings)
class PaymentSettingsAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'receipt_prefix', 'default_payment_method', 'allow_overpayment', 'is_active',
                    'updated_at')
    readonly_fields = ('updated_at',)
    fieldsets = (
        ('Receipts', {'fields': ('school_name_ar', 'school_name_en', 'receipt_prefix', 'receipt_footer_text',
                                 'auto_generate_receipt_number', 'show_school_name_on_receipt',
                                 'show_payment_records_on_receipt')}),
        ('Collection', {'fields': ('default_payment_method', 'daily_collection_target',
                                   'monthly_collection_target', 'allow_overpayment')}),
        ('Status', {'fields': ('is_active', 'updated_at')}),
    )

    def has_add_permission(self, request):
        return not PaymentSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

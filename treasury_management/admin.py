"""
Treasury admin (English).

Balances only change through the model methods (Transaction.approve / cancel,
DailyExpense.approve). This admin never lets anyone type a balance or edit a
posted transaction:
- account balances are read-only;
- approved or cancelled transactions are read-only and cannot be deleted. To undo
  one, cancel it, which reverses its effect on the balances;
- approval and cancellation go through admin actions that call the model methods.
"""
from decimal import Decimal

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.html import format_html

from .models import (
    Account,
    AccountCategory,
    DailyClosing,
    DailyExpense,
    ExpenseCategory,
    StudentPaymentTransaction,
    Transaction,
    Treasury,
    TreasuryReconciliation,
    TreasurySettings,
    TreasurySnapshot,
)

TYPE_PILLS = {'INCOME': 'pill-green', 'EXPENSE': 'pill-red', 'TRANSFER': 'pill-blue'}


def money(value):
    try:
        return f'{Decimal(value or 0):,.2f}'
    except Exception:  # noqa: BLE001
        return '0.00'


def money_cell(value, css=''):
    return format_html('<span style="font-variant-numeric:tabular-nums" class="{}">{}</span>', css, money(value))


def error_text(exc):
    if isinstance(exc, ValidationError):
        return ' '.join(str(m) for m in exc.messages)
    return str(exc)


class NoBulkDeleteMixin:
    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


class ReadOnlyAdminMixin:
    """For rows the system writes itself (snapshots, closings, payment links)."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ---------------------------------------------------------------------------
# Chart of accounts
# ---------------------------------------------------------------------------

@admin.register(AccountCategory)
class AccountCategoryAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('code', 'name', 'category_type', 'parent', 'accounts_count', 'is_active')
    list_filter = ('category_type', 'is_active')
    search_fields = ('name', 'code', 'description')
    list_select_related = ('parent',)
    list_editable = ('is_active',)
    ordering = ('code',)

    @admin.display(description='Accounts')
    def accounts_count(self, obj):
        return obj.accounts.count()

    def has_delete_permission(self, request, obj=None):
        # deleting a category would cascade to its accounts and their transactions
        if obj is not None and obj.accounts.exists():
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Account)
class AccountAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('code', 'name', 'category', 'account_type', 'opening', 'balance', 'is_active')
    list_filter = ('category__category_type', 'category', 'is_active')
    search_fields = ('name', 'code', 'description', 'category__name')
    autocomplete_fields = ('category',)
    list_select_related = ('category',)
    list_editable = ('is_active',)
    ordering = ('code',)
    fieldsets = (
        ('Account', {'fields': ('category', 'name', 'code', 'description', 'is_active')}),
        ('Balances', {
            'fields': ('opening_balance', 'current_balance'),
            'description': 'The current balance changes only when transactions are approved or cancelled.',
        }),
        ('Record', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def get_readonly_fields(self, request, obj=None):
        fields = ['current_balance', 'created_at', 'updated_at']
        if obj is not None:
            fields.append('opening_balance')
        return fields

    @admin.display(description='Type', ordering='category__category_type')
    def account_type(self, obj):
        return obj.category.get_category_type_display() if obj.category_id else '-'

    @admin.display(description='Opening balance', ordering='opening_balance')
    def opening(self, obj):
        return money_cell(obj.opening_balance)

    @admin.display(description='Current balance', ordering='current_balance')
    def balance(self, obj):
        return money_cell(obj.current_balance, 'strong')

    def has_delete_permission(self, request, obj=None):
        if obj is not None and (obj.transactions.exists() or hasattr(obj, 'treasury')):
            return False
        return super().has_delete_permission(request, obj)


# ---------------------------------------------------------------------------
# Treasuries
# ---------------------------------------------------------------------------

@admin.register(Treasury)
class TreasuryAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('code', 'name', 'account', 'balance', 'limits', 'limit_status', 'responsible_person',
                    'location', 'is_active')
    list_filter = ('is_active', ('responsible_person', admin.RelatedOnlyFieldListFilter))
    search_fields = ('name', 'code', 'location', 'account__name', 'account__code')
    autocomplete_fields = ('account',)
    list_select_related = ('account', 'responsible_person')
    list_editable = ('is_active',)
    fieldsets = (
        ('Treasury', {'fields': ('name', 'code', 'account', 'responsible_person', 'location', 'is_active')}),
        ('Limits', {'fields': ('balance', 'min_limit', 'max_limit')}),
        ('Record', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    def get_readonly_fields(self, request, obj=None):
        fields = ['balance', 'created_at']
        if obj is not None:
            fields.append('account')  # moving a treasury to another account would corrupt its history
        return fields

    @admin.display(description='Balance')
    def balance(self, obj):
        return money_cell(obj.current_balance, 'strong') if obj.pk else '-'

    @admin.display(description='Min / max')
    def limits(self, obj):
        return f'{money(obj.min_limit)} / {money(obj.max_limit) if obj.max_limit is not None else "—"}'

    @admin.display(description='Limit status')
    def limit_status(self, obj):
        bal = obj.current_balance
        if bal < (obj.min_limit or 0):
            return format_html('<span class="pill pill-red">Below minimum</span>')
        if obj.max_limit is not None and bal > obj.max_limit:
            return format_html('<span class="pill pill-orange">Above maximum</span>')
        return format_html('<span class="pill pill-green">OK</span>')

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.transactions.exists():
            return False
        return super().has_delete_permission(request, obj)


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------

class TransactionStatusFilter(admin.SimpleListFilter):
    title = 'status'
    parameter_name = 'status'

    def lookups(self, request, model_admin):
        return (('pending', 'Pending'), ('approved', 'Approved'), ('cancelled', 'Cancelled'))

    def queryset(self, request, queryset):
        if self.value() == 'pending':
            return queryset.filter(is_approved=False, is_cancelled=False)
        if self.value() == 'approved':
            return queryset.filter(is_approved=True, is_cancelled=False)
        if self.value() == 'cancelled':
            return queryset.filter(is_cancelled=True)
        return queryset


@admin.register(Transaction)
class TransactionAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('transaction_number', 'transaction_date', 'type_pill', 'source_type', 'treasury_name',
                    'account', 'signed_amount', 'status', 'created_by')
    list_filter = (TransactionStatusFilter, 'transaction_type', 'source_type', 'treasury', 'payment_method',
                   'transaction_date')
    search_fields = ('transaction_number', 'description', 'reference_number', 'notes', 'treasury__name',
                     'to_treasury__name', 'account__name', 'account__code', 'created_by__username')
    autocomplete_fields = ('treasury', 'to_treasury', 'account')
    list_select_related = ('treasury', 'to_treasury', 'account', 'created_by')
    date_hierarchy = 'transaction_date'
    ordering = ('-transaction_date', '-created_at')
    list_per_page = 50
    actions = ('approve_selected', 'cancel_selected')
    fieldsets = (
        ('Transaction', {'fields': ('transaction_number', 'transaction_type', 'source_type', 'treasury',
                                    'to_treasury', 'account', 'amount', 'description', 'notes')}),
        ('Payment & references', {'fields': ('payment_method', 'reference_number', 'related_model', 'related_id'),
                                  'classes': ('collapse',)}),
        ('Date', {'fields': ('transaction_date', 'academic_year')}),
        ('Status', {
            'fields': ('status', 'created_by', 'approved_by', 'approved_at', 'cancelled_by', 'cancelled_at',
                       'cancellation_reason'),
            'description': 'Use the "Approve" and "Cancel" actions on the list page; they update the balances.',
        }),
        ('Record', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )
    SYSTEM_FIELDS = ('transaction_number', 'status', 'created_by', 'approved_by', 'approved_at', 'cancelled_by',
                     'cancelled_at', 'cancellation_reason', 'created_at', 'updated_at', 'related_model',
                     'related_id')

    @staticmethod
    def _is_posted(obj):
        return obj is not None and (obj.is_approved or obj.is_cancelled)

    def get_readonly_fields(self, request, obj=None):
        if self._is_posted(obj):
            # approved/cancelled: nothing may change (the balances already reflect it)
            return [f for fs in self.fieldsets for f in fs[1]['fields']]
        return list(self.SYSTEM_FIELDS)

    def has_delete_permission(self, request, obj=None):
        if self._is_posted(obj):
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if self._is_posted(obj):
            return  # defensive: posted rows are read-only
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description='Type', ordering='transaction_type')
    def type_pill(self, obj):
        return format_html('<span class="pill {}">{}</span>', TYPE_PILLS.get(obj.transaction_type, 'pill-gray'),
                           obj.get_transaction_type_display())

    @admin.display(description='Treasury', ordering='treasury__name')
    def treasury_name(self, obj):
        if obj.transaction_type == 'TRANSFER' and obj.to_treasury_id:
            return format_html('<bdi>{}</bdi> → <bdi>{}</bdi>', obj.treasury.name, obj.to_treasury.name)
        return format_html('<bdi>{}</bdi>', obj.treasury.name)

    @admin.display(description='Amount', ordering='amount')
    def signed_amount(self, obj):
        sign = {'INCOME': '+', 'EXPENSE': '−'}.get(obj.transaction_type, '')
        color = {'INCOME': '#15803d', 'EXPENSE': '#b91c1c'}.get(obj.transaction_type, 'inherit')
        return format_html('<strong style="color:{};font-variant-numeric:tabular-nums">{}{}</strong>',
                           color, sign, money(obj.amount))

    @admin.display(description='Status')
    def status(self, obj):
        if obj.is_cancelled:
            return format_html('<span class="pill pill-gray">Cancelled</span>')
        if obj.is_approved:
            return format_html('<span class="pill pill-green">Approved</span>')
        return format_html('<span class="pill pill-orange">Pending</span>')

    @admin.action(description='Approve selected transactions (updates balances)')
    def approve_selected(self, request, queryset):
        done = 0
        for obj in queryset.select_related('treasury', 'account'):
            if obj.is_approved or obj.is_cancelled:
                continue
            try:
                obj.approve(request.user)
                done += 1
            except Exception as exc:  # noqa: BLE001
                self.message_user(request, f'{obj.transaction_number}: not approved — {error_text(exc)}',
                                  level=messages.ERROR)
        if done:
            self.message_user(request, f'{done} transaction(s) approved.', level=messages.SUCCESS)
        elif not queryset.filter(is_approved=False, is_cancelled=False).exists():
            self.message_user(request, 'Nothing to approve: the selected transactions are already approved or '
                                       'cancelled.', level=messages.WARNING)

    @admin.action(description='Cancel selected transactions (reverses balances)')
    def cancel_selected(self, request, queryset):
        done = 0
        reason = f'Cancelled from the admin by {request.user.get_username()}'
        for obj in queryset.select_related('treasury', 'to_treasury', 'account'):
            if obj.is_cancelled:
                continue
            try:
                obj.cancel(reason, request.user)
                done += 1
            except Exception as exc:  # noqa: BLE001
                self.message_user(request, f'{obj.transaction_number}: not cancelled — {error_text(exc)}',
                                  level=messages.ERROR)
        if done:
            self.message_user(request, f'{done} transaction(s) cancelled.', level=messages.SUCCESS)


# ---------------------------------------------------------------------------
# Expenses
# ---------------------------------------------------------------------------

@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('code', 'name', 'account', 'budget', 'spent', 'usage', 'left', 'is_active')
    list_filter = ('is_active', 'account')
    search_fields = ('name', 'code', 'description', 'account__name')
    autocomplete_fields = ('account',)
    list_select_related = ('account',)
    list_editable = ('is_active',)
    ordering = ('code',)
    readonly_fields = ('spent', 'usage', 'left', 'created_at', 'updated_at')
    fieldsets = (
        ('Category', {'fields': ('name', 'code', 'account', 'description', 'monthly_budget', 'is_active')}),
        ('This month', {'fields': ('spent', 'usage', 'left')}),
        ('Record', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    @admin.display(description='Monthly budget', ordering='monthly_budget')
    def budget(self, obj):
        return money_cell(obj.monthly_budget) if obj.monthly_budget is not None else '-'

    @admin.display(description='Spent this month')
    def spent(self, obj):
        return money_cell(obj.current_month_spending) if obj.pk else '-'

    @admin.display(description='Budget used')
    def usage(self, obj):
        if not obj.pk or not obj.monthly_budget:
            return '-'
        pct = obj.budget_percentage
        css = 'pill-red' if pct >= 100 else 'pill-orange' if pct >= 80 else 'pill-green'
        return format_html('<span class="pill {}">{}%</span>', css, pct)

    @admin.display(description='Remaining')
    def left(self, obj):
        return money_cell(obj.remaining_budget) if obj.pk and obj.monthly_budget else '-'

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.daily_expenses.exists():
            return False
        return super().has_delete_permission(request, obj)


@admin.register(DailyExpense)
class DailyExpenseAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('expense_number', 'expense_date', 'category', 'expense_type', 'amount_cell', 'vendor_name',
                    'status', 'transaction_link', 'created_by')
    list_filter = ('is_approved', 'expense_type', 'category', 'expense_date')
    search_fields = ('expense_number', 'description', 'vendor_name', 'invoice_number', 'notes')
    list_select_related = ('category', 'transaction', 'created_by')
    date_hierarchy = 'expense_date'
    ordering = ('-expense_date', '-created_at')
    list_per_page = 50
    actions = ('approve_selected',)
    fieldsets = (
        ('Expense', {'fields': ('expense_number', 'category', 'expense_type', 'description', 'amount', 'notes')}),
        ('Vendor & invoice', {'fields': ('vendor_name', 'invoice_number')}),
        ('Posting', {'fields': ('expense_date', 'transaction_link')}),
        ('Status', {'fields': ('is_approved', 'created_by', 'approved_by', 'approved_at')}),
        ('Record', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )
    LOCKED = ('expense_number', 'category', 'expense_type', 'amount', 'expense_date', 'transaction_link',
              'is_approved', 'created_by', 'approved_by', 'approved_at', 'created_at')

    def has_add_permission(self, request):
        # Expenses are recorded from the treasury app, which also creates the treasury transaction.
        return False

    def get_readonly_fields(self, request, obj=None):
        return self.LOCKED  # only the description, notes, vendor and invoice may be corrected

    def has_delete_permission(self, request, obj=None):
        if obj is not None and (obj.is_approved or obj.transaction_id):
            return False
        return super().has_delete_permission(request, obj)

    @admin.display(description='Amount', ordering='amount')
    def amount_cell(self, obj):
        return money_cell(obj.amount)

    @admin.display(description='Status', ordering='is_approved')
    def status(self, obj):
        if obj.is_approved:
            return format_html('<span class="pill pill-green">Approved</span>')
        return format_html('<span class="pill pill-orange">Pending</span>')

    @admin.display(description='Transaction')
    def transaction_link(self, obj):
        if not obj.transaction_id:
            return '-'
        from django.urls import reverse

        url = reverse('admin:treasury_management_transaction_change', args=[obj.transaction_id])
        return format_html('<a href="{}">{}</a>', url, obj.transaction.transaction_number)

    @admin.action(description='Approve selected expenses (updates balances)')
    def approve_selected(self, request, queryset):
        done = 0
        for obj in queryset.select_related('transaction'):
            if obj.is_approved:
                continue
            try:
                obj.approve(request.user)
                done += 1
            except Exception as exc:  # noqa: BLE001
                self.message_user(request, f'{obj.expense_number}: not approved — {error_text(exc)}',
                                  level=messages.ERROR)
        if done:
            self.message_user(request, f'{done} expense(s) approved.', level=messages.SUCCESS)


# ---------------------------------------------------------------------------
# Snapshots, closings, reconciliations
# ---------------------------------------------------------------------------

@admin.register(TreasurySnapshot)
class TreasurySnapshotAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ('treasury', 'snapshot_date', 'opening_balance', 'total_income', 'total_expenses',
                    'closing_balance', 'transactions_count')
    list_filter = ('treasury', 'snapshot_date')
    list_select_related = ('treasury', 'treasury__account')
    date_hierarchy = 'snapshot_date'
    ordering = ('-snapshot_date',)


@admin.register(DailyClosing)
class DailyClosingAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ('treasury', 'closing_date', 'opening_balance', 'total_income', 'total_expenses',
                    'closing_balance', 'closed_by', 'closed_at')
    list_filter = ('treasury', 'closing_date')
    search_fields = ('treasury__name', 'treasury__code', 'notes')
    list_select_related = ('treasury', 'treasury__account', 'closed_by')
    date_hierarchy = 'closing_date'
    ordering = ('-closing_date', '-closed_at')


@admin.register(TreasuryReconciliation)
class TreasuryReconciliationAdmin(NoBulkDeleteMixin, admin.ModelAdmin):
    list_display = ('treasury', 'reconciliation_date', 'book', 'actual', 'diff', 'status', 'created_by',
                    'approved_by')
    list_filter = ('is_approved', 'treasury', 'reconciliation_date')
    search_fields = ('treasury__name', 'reason')
    autocomplete_fields = ('treasury',)
    list_select_related = ('treasury', 'treasury__account', 'created_by', 'approved_by')
    date_hierarchy = 'reconciliation_date'
    ordering = ('-reconciliation_date', '-created_at')
    actions = ('approve_selected',)
    fieldsets = (
        ('Count', {'fields': ('treasury', 'reconciliation_date', 'book_balance', 'actual_balance', 'difference',
                              'reason')}),
        ('Status', {'fields': ('is_approved', 'created_by', 'approved_by', 'approved_at')}),
        ('Record', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    def get_readonly_fields(self, request, obj=None):
        base = ['difference', 'is_approved', 'created_by', 'approved_by', 'approved_at', 'created_at']
        if obj is not None and obj.is_approved:
            return [f for fs in self.fieldsets for f in fs[1]['fields']]
        return base

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_approved:
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if obj.is_approved and change:
            return
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description='Book balance', ordering='book_balance')
    def book(self, obj):
        return money_cell(obj.book_balance)

    @admin.display(description='Counted', ordering='actual_balance')
    def actual(self, obj):
        return money_cell(obj.actual_balance)

    @admin.display(description='Difference', ordering='difference')
    def diff(self, obj):
        value = obj.difference or 0
        css = 'pill pill-green' if value == 0 else 'pill pill-red'
        return format_html('<span class="{}">{}</span>', css, money(value))

    @admin.display(description='Status', ordering='is_approved')
    def status(self, obj):
        if obj.is_approved:
            return format_html('<span class="pill pill-green">Approved</span>')
        return format_html('<span class="pill pill-orange">Pending</span>')

    @admin.action(description='Approve selected counts')
    def approve_selected(self, request, queryset):
        count = queryset.filter(is_approved=False).update(
            is_approved=True, approved_by=request.user, approved_at=timezone.now())
        self.message_user(request, f'{count} count(s) approved.', level=messages.SUCCESS)


@admin.register(StudentPaymentTransaction)
class StudentPaymentTransactionAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ('transaction', 'created_at')
    search_fields = ('transaction__transaction_number',)
    list_select_related = ('transaction',)
    ordering = ('-created_at',)


# ---------------------------------------------------------------------------
# Settings (single row)
# ---------------------------------------------------------------------------

@admin.register(TreasurySettings)
class TreasurySettingsAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'currency', 'payment_limits', 'require_approval', 'enable_notifications',
                    'updated_at', 'updated_by')
    readonly_fields = ('updated_at', 'updated_by')
    fieldsets = (
        ('Treasury', {'fields': ('currency', 'min_payment', 'max_payment')}),
        ('Reports', {'fields': ('date_format', 'report_language')}),
        ('Security & notifications', {'fields': ('require_approval', 'enable_notifications')}),
        ('Last update', {'fields': ('updated_at', 'updated_by')}),
    )

    def has_add_permission(self, request):
        return not TreasurySettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.pk = 1
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description='Payment limits')
    def payment_limits(self, obj):
        return f'{money(obj.min_payment)} – {money(obj.max_payment)}'

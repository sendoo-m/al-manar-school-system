"""
English Django admin for the school system.

The public site stays Arabic; /admin/ is switched to English by
LYS_schoolapp.middleware.AdminEnglishSiteArabicMiddleware, and model/field labels
are translated through each app's locale/en catalog.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.contrib import admin
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from LYS_schoolapp.context_processors import get_school_branding

logger = logging.getLogger(__name__)

# Order and icons of apps on the admin home page / sidebar.
APP_LAYOUT = [
    ('students', 'fa-user-graduate'),
    ('payments', 'fa-money-bill-wave'),
    ('treasury_management', 'fa-vault'),
    ('books_inventory', 'fa-book'),
    ('school_settings', 'fa-sliders'),
    ('account', 'fa-users-gear'),
    ('auth', 'fa-shield-halved'),
]
APP_LABELS = {
    'students': 'Students',
    'payments': 'Payments & Fees',
    'treasury_management': 'Treasury',
    'books_inventory': 'Books & Inventory',
    'school_settings': 'School Settings',
    'account': 'Users',
    'auth': 'Authentication & Groups',
}


def _sum(qs, field):
    return qs.aggregate(total=Sum(field))['total'] or Decimal('0')


class SchoolAdminSite(admin.AdminSite):
    site_title = 'School Admin'
    index_title = 'Dashboard'
    enable_nav_sidebar = True
    index_template = 'admin/school_index.html'

    @property
    def site_header(self):
        return f"{get_school_branding()['name_en']} · Administration"

    def each_context(self, request):
        context = super().each_context(request)
        context['SCHOOL'] = get_school_branding()
        return context

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        order = {label: i for i, (label, _icon) in enumerate(APP_LAYOUT)}
        icons = dict(APP_LAYOUT)
        for app in apps:
            app['name'] = APP_LABELS.get(app['app_label'], app['name'])
            app['icon'] = icons.get(app['app_label'], 'fa-folder')
            app['models'].sort(key=lambda m: str(m['name']))
        apps.sort(key=lambda a: (order.get(a['app_label'], 99), str(a['name'])))
        return apps

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    def index(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['dashboard'] = self._dashboard_data()
        return super().index(request, extra_context)

    def _dashboard_data(self):
        data = {'kpis': [], 'recent_transactions': [], 'low_stock': [], 'chart': None, 'alerts': []}
        today = timezone.localdate()
        month_start = today.replace(day=1)
        currency = get_school_branding()['currency']

        try:
            from students.models import Student

            students = Student.objects.all()
            data['kpis'].append({
                'label': 'Students', 'value': students.count(), 'icon': 'fa-user-graduate', 'tone': 'blue',
                'hint': f"{students.filter(enrollment_status='NEW').count()} new this year",
                'url': 'admin:students_student_changelist',
            })
        except Exception:
            logger.exception('Admin dashboard: students stats failed')

        try:
            from payments.models import PaymentRecord, Tuition

            month_paid = _sum(PaymentRecord.objects.filter(payment_date__date__gte=month_start), 'amount_paid')
            outstanding = Tuition.objects.exclude(payment_status='CANCELLED').aggregate(
                total=Sum(F('amount_tuition') - F('amount_paid') - F('discount_amount')))['total'] or Decimal('0')
            data['kpis'].append({
                'label': 'Collected this month', 'value': f'{month_paid:,.2f} {currency}', 'icon': 'fa-coins',
                'tone': 'green', 'hint': f'Outstanding: {max(outstanding, 0):,.2f} {currency}',
                'url': 'admin:payments_paymentrecord_changelist',
            })

            six_months_ago = (month_start - timedelta(days=150)).replace(day=1)
            rows = (PaymentRecord.objects.filter(payment_date__date__gte=six_months_ago)
                    .annotate(month=TruncMonth('payment_date')).values('month')
                    .annotate(total=Sum('amount_paid')).order_by('month'))
            data['chart'] = {
                'labels': [r['month'].strftime('%b %Y') for r in rows if r['month']],
                'values': [float(r['total'] or 0) for r in rows if r['month']],
            }
        except Exception:
            logger.exception('Admin dashboard: payments stats failed')

        try:
            from treasury_management.models import Transaction, Treasury

            treasuries = Treasury.objects.filter(is_active=True).select_related('account')
            balance = sum((t.account.current_balance for t in treasuries if t.account_id), Decimal('0'))
            pending = Transaction.objects.filter(is_approved=False, is_cancelled=False)
            data['kpis'].append({
                'label': 'Treasury balance', 'value': f'{balance:,.2f} {currency}', 'icon': 'fa-vault',
                'tone': 'purple', 'hint': f'{treasuries.count()} active treasuries',
                'url': 'admin:treasury_management_treasury_changelist',
            })
            data['kpis'].append({
                'label': 'Pending approvals', 'value': pending.count(), 'icon': 'fa-hourglass-half',
                'tone': 'orange' if pending.exists() else 'gray', 'hint': 'Transactions awaiting approval',
                'url': 'admin:treasury_management_transaction_changelist',
            })
            for t in treasuries:
                if t.account_id and t.account.current_balance < t.min_limit:
                    data['alerts'].append(f'Treasury "{t.name}" is below its minimum limit.')
            data['recent_transactions'] = list(
                Transaction.objects.select_related('treasury').order_by('-created_at')[:8])
        except Exception:
            logger.exception('Admin dashboard: treasury stats failed')

        try:
            from books_inventory.models import Book

            low = Book.objects.filter(available_stock__lte=F('minimum_stock_level'))
            data['kpis'].append({
                'label': 'Low-stock books', 'value': low.count(), 'icon': 'fa-book',
                'tone': 'red' if low.exists() else 'gray', 'hint': 'At or below minimum level',
                'url': 'admin:books_inventory_book_changelist',
            })
            data['low_stock'] = list(low.order_by('available_stock')[:8])
        except Exception:
            logger.exception('Admin dashboard: inventory stats failed')

        return data

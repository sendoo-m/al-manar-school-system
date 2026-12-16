"""
بيانات اختبار مشتركة لكل تطبيقات النظام.

كل دالة تنشئ أقل قدر من البيانات المطلوبة باستخدام النماذج الحقيقية،
ولا تعتمد أبداً على محتوى db.sqlite3.
"""
from datetime import date
from decimal import Decimal
from itertools import count

from django.contrib.auth import get_user_model

_seq = count(1)


def _n():
    return next(_seq)


def make_superuser(username=None):
    User = get_user_model()
    return User.objects.create_superuser(
        username=username or f'admin{_n()}', password='pass12345', email='admin@test.local'
    )


def make_user(username=None, **extra):
    User = get_user_model()
    return User.objects.create_user(username=username or f'user{_n()}', password='pass12345', **extra)


def make_academic_year(is_current=True):
    from school_settings.models import AcademicYear

    y = date.today().year
    return AcademicYear.objects.create(
        name=f'{y}/{y + 1}-{_n()}',
        start_date=date(y, 9, 1), end_date=date(y + 1, 6, 30),
        first_term_start=date(y, 9, 1), first_term_end=date(y + 1, 1, 15),
        second_term_start=date(y + 1, 2, 1), second_term_end=date(y + 1, 6, 30),
        is_current=is_current, is_active=True,
    )


def make_grade_level():
    from school_settings.models import EducationLevel, GradeLevel

    n = _n()
    level = EducationLevel.objects.create(name=f'ابتدائي {n}', min_age=6, max_age=12, order=n)
    return GradeLevel.objects.create(
        education_level=level, name=f'الصف الأول {n}', grade_number=1, typical_age=6, order=n
    )


def make_student(**extra):
    from students.models import Student

    data = {'name': f'طالب اختبار {_n()}'}
    data.update(extra)
    return Student.objects.create(**data)


class TreasurySetup:
    """خزنة رئيسية + حساب إيرادات رسوم الطلاب + حساب/فئة مصروفات."""

    def __init__(self, opening=Decimal('0')):
        from treasury_management.models import Account, AccountCategory, ExpenseCategory, Treasury

        asset_cat = AccountCategory.objects.create(name='أصول', category_type='ASSET', code='AST')
        rev_cat = AccountCategory.objects.create(name='إيرادات', category_type='REVENUE', code='REV')
        exp_cat = AccountCategory.objects.create(name='مصروفات', category_type='EXPENSE', code='EXPC')

        self.cash_account = Account.objects.create(
            category=asset_cat, name='نقدية الخزنة', code='CASH-MAIN',
            opening_balance=opening, current_balance=opening,
        )
        self.revenue_account = Account.objects.create(category=rev_cat, name='رسوم الطلاب', code='REV-STUDENT-FEES')
        self.expense_account = Account.objects.create(category=exp_cat, name='مصروفات عامة', code='EXP-GENERAL')
        self.treasury = Treasury.objects.create(name='الخزنة الرئيسية', code='MAIN', account=self.cash_account)
        self.expense_category = ExpenseCategory.objects.create(
            name='أدوات', code='SUP', account=self.expense_account
        )

    @property
    def balance(self):
        self.cash_account.refresh_from_db()
        return self.cash_account.current_balance

    def income(self, amount, user, approve=True):
        from treasury_management.models import Transaction

        trx = Transaction.objects.create(
            treasury=self.treasury, account=self.revenue_account, transaction_type='INCOME',
            source_type='OTHER_INCOME', amount=Decimal(amount), description='إيراد اختبار',
            payment_method='CASH', created_by=user,
        )
        if approve:
            trx.approve(user)
        return trx

    def expense(self, amount, user):
        from treasury_management.models import Transaction

        return Transaction.objects.create(
            treasury=self.treasury, account=self.expense_account, transaction_type='EXPENSE',
            source_type='DAILY_EXPENSE', amount=Decimal(amount), description='مصروف اختبار',
            payment_method='CASH', created_by=user,
        )


def make_book(**extra):
    from books_inventory.models import Book, Subject

    subject = Subject.objects.create(name=f'مادة {_n()}')
    data = {'title': f'كتاب {_n()}', 'subject': subject}
    data.update(extra)
    return Book.objects.create(**data)


def make_supplier():
    from books_inventory.models import Supplier

    return Supplier.objects.create(name=f'مورد {_n()}')


def make_treasury_admin(username=None):
    """مستخدم عادي في مجموعة treasury_admin (الطريق الصحيح لصلاحيات الخزينة).

    ملاحظة: الخزينة ترفض أي superuser ليس في TRUSTED_ADMIN_USERNAMES
    (treasury_management/decorators.py).
    """
    from django.contrib.auth.models import Group

    user = make_user(username=username)
    user.groups.add(Group.objects.get_or_create(name='treasury_admin')[0])
    return user

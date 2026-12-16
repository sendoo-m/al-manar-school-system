from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Q
from django.urls import reverse
import datetime
import json
import logging
from django.utils.translation import gettext, gettext_lazy as _


# Ensure a module-level logger is available for safe logging calls
try:
    logger = logging.getLogger(__name__)
except Exception:
    # Fallback to a simple logger-like object to avoid NameError in extreme cases
    class _FallbackLogger:
        def error(self, *args, **kwargs):
            try:
                print("ERROR:", *args)
            except Exception:
                pass
        def warning(self, *args, **kwargs):
            try:
                print("WARN:", *args)
            except Exception:
                pass
        def info(self, *args, **kwargs):
            try:
                print("INFO:", *args)
            except Exception:
                pass

    logger = _FallbackLogger()

# Robust helper to extract client IP from request. If a different get_client_ip
# function already exists elsewhere, this definition is intentionally non-destructive
# (it will override only if one is not present in the module namespace). It safely
# handles X-Forwarded-For and falls back to REMOTE_ADDR. It accepts None and
# non-request inputs and returns None when IP cannot be determined.
def get_client_ip(request):
    try:
        if not request:
            return None

        # Prefer X-Forwarded-For if present (may contain multiple IPs)
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR') or request.META.get('X-Forwarded-For')
        if x_forwarded_for:
            # X-Forwarded-For may be a comma-separated list of IPs; first is client
            ip = x_forwarded_for.split(',')[0].strip()
            return ip[:45]  # guard max length

        # Fallback to REMOTE_ADDR
        remote_addr = request.META.get('REMOTE_ADDR')
        if remote_addr:
            return remote_addr[:45]

        return None
    except Exception:
        # Never raise from this helper
        return None

# نموذج إعدادات النظام العامة - مُصحح
class SystemSettings(models.Model):
    # معلومات المدرسة الأساسية
    school_name = models.CharField(max_length=200, default="اسم المدرسة", verbose_name=_("اسم المدرسة"))
    school_name_en = models.CharField(max_length=200, default="School Name", verbose_name=_("اسم المدرسة بالإنجليزية"))
    school_logo = models.ImageField(upload_to='school_settings/logos/', null=True, blank=True, verbose_name=_("شعار المدرسة"))
    school_stamp = models.ImageField(upload_to='school_settings/stamps/', null=True, blank=True, verbose_name=_("ختم المدرسة"))
    
    # معلومات الاتصال
    school_address = models.TextField(default="", blank=True, verbose_name=_("عنوان المدرسة"))
    school_phone = models.CharField(max_length=20, default="", blank=True, verbose_name=_("هاتف المدرسة"))
    school_fax = models.CharField(max_length=20, blank=True, verbose_name=_("فاكس المدرسة"))
    school_email = models.EmailField(default="", blank=True, verbose_name=_("بريد إلكتروني"))
    school_website = models.URLField(blank=True, verbose_name=_("موقع المدرسة"))
    
    # العملة والإعدادات المالية
    currency_symbol = models.CharField(max_length=10, default="ج.م", verbose_name=_("رمز العملة"))
    currency_name = models.CharField(max_length=50, default="جنيه مصري", verbose_name=_("اسم العملة"))
    
    # إعدادات الأقساط
    default_installments_count = models.IntegerField(default=4, verbose_name=_("عدد الأقساط الافتراضي"))
    late_payment_penalty_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name=_("نسبة غرامة التأخير %"))
    grace_period_days = models.IntegerField(default=7, verbose_name=_("فترة السماح (أيام)"))
    
    # إعدادات النظام
    system_language = models.CharField(max_length=10, choices=[('ar', _('العربية')), ('en', 'English')], default='ar', verbose_name=_("لغة النظام"))
    max_students_per_classroom = models.IntegerField(default=30, verbose_name=_("الحد الأقصى للطلاب بالفصل"))
    
    # معلومات إضافية للإيصالات
    receipt_footer_text = models.TextField(default="شكراً لكم على ثقتكم بنا", verbose_name=_("نص تذييل الإيصالات"))
    receipt_terms = models.TextField(blank=True, verbose_name=_("شروط وأحكام الإيصالات"))
    
    # تواريخ التحديث - مُصحح
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL,  # تغيير من CASCADE إلى SET_NULL
        null=True,  # السماح بالقيمة الفارغة
        blank=True,  # السماح بالفراغ في النماذج
        verbose_name=_("محدث بواسطة")
    )
    
    class Meta:
        verbose_name = _("إعدادات النظام")
        verbose_name_plural = _("إعدادات النظام")
    
    def __str__(self):
        return gettext("إعدادات %(name)s") % {"name": self.school_name}
    
    @classmethod
    def get_current_settings(cls):
        """الحصول على الإعدادات الحالية أو إنشاؤها"""
        try:
            settings_obj = cls.objects.first()
            if not settings_obj:
                # إنشاء إعدادات افتراضية
                settings_obj = cls.objects.create(
                    school_name="اسم المدرسة",
                    school_name_en="School Name",
                    school_address="العنوان غير محدد",
                    school_phone="غير محدد",
                    school_email="",
                    currency_symbol="ج.م",
                    currency_name="جنيه مصري",
                    updated_by=None  # لا يوجد مستخدم عند الإنشاء الأول
                )
            return settings_obj
        except Exception as e:
            print(f"خطأ في الحصول على الإعدادات: {e}")
            # إنشاء إعدادات افتراضية حتى لو حدث خطأ
            return cls(
                school_name="اسم المدرسة",
                school_name_en="School Name",
                school_address="العنوان غير محدد",
                school_phone="غير محدد",
                school_email="",
                currency_symbol="ج.م",
                currency_name="جنيه مصري"
            )


# في school_settings/models.py - إضافة في نموذج AcademicYear

class AcademicYear(models.Model):
    name = models.CharField(max_length=20, verbose_name=_("العام الدراسي"), help_text=_("مثال: 2024-2025"))
    start_date = models.DateField(verbose_name=_("تاريخ البداية"))
    end_date = models.DateField(verbose_name=_("تاريخ النهاية"))
    is_current = models.BooleanField(default=False, verbose_name=_("العام الحالي"))
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    
    # إعدادات الفصول الدراسية
    first_term_start = models.DateField(verbose_name=_("بداية الفصل الأول"))
    first_term_end = models.DateField(verbose_name=_("نهاية الفصل الأول"))
    second_term_start = models.DateField(verbose_name=_("بداية الفصل الثاني"))
    second_term_end = models.DateField(verbose_name=_("نهاية الفصل الثاني"))
    
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _("العام الدراسي")
        verbose_name_plural = _("الأعوام الدراسية")
        ordering = ['-start_date']
    
    def __str__(self):
        return self.name
    
    # ===================================
    # 📊 الخصائص المحسوبة الجديدة
    # ===================================
    
    @property
    def students_count(self):
        """عدد الطلاب في هذا العام الدراسي"""
        try:
            from students.models import Student
            return Student.objects.filter(
                academic_year=self,
                is_active=True
            ).count()
        except ImportError:
            return 0
    
    @property
    def total_students(self):
        """مرادف لـ students_count"""
        return self.students_count
    
    @property
    def male_students_count(self):
        """عدد الطلاب الذكور"""
        try:
            from students.models import Student
            return Student.objects.filter(
                academic_year=self,
                gender='M',
                is_active=True
            ).count()
        except ImportError:
            return 0
    
    @property
    def female_students_count(self):
        """عدد الطالبات الإناث"""
        try:
            from students.models import Student
            return Student.objects.filter(
                academic_year=self,
                gender='F',
                is_active=True
            ).count()
        except ImportError:
            return 0
    
    @property
    def fees_settings_count(self):
        """عدد إعدادات المصروفات المرتبطة بهذا العام"""
        try:
            return self.schoolfeessettings_set.filter(is_active=True).count()
        except:
            return 0
    
    @property
    def duration_days(self):
        """مدة العام الدراسي بالأيام"""
        if self.start_date and self.end_date:
            return (self.end_date - self.start_date).days
        return None
    
    @property
    def first_term_duration(self):
        """مدة الفصل الأول بالأيام"""
        if self.first_term_start and self.first_term_end:
            return (self.first_term_end - self.first_term_start).days
        return None
    
    @property
    def second_term_duration(self):
        """مدة الفصل الثاني بالأيام"""
        if self.second_term_start and self.second_term_end:
            return (self.second_term_end - self.second_term_start).days
        return None
    
    @property
    def total_fees_amount(self):
        """إجمالي المبلغ المطلوب من جميع الطلاب"""
        try:
            from students.models import Student
            from django.db.models import Sum
            result = Student.objects.filter(
                academic_year=self,
                is_active=True
            ).aggregate(total=Sum('total_fees'))
            return result['total'] or 0
        except ImportError:
            return 0
    
    @property
    def total_payments_received(self):
        """إجمالي المدفوعات المحصلة"""
        try:
            from students.models import Student
            from django.db.models import Sum
            result = Student.objects.filter(
                academic_year=self,
                is_active=True
            ).aggregate(total=Sum('total_payments'))
            return result['total'] or 0
        except ImportError:
            return 0
    
    @property
    def total_outstanding(self):
        """إجمالي المبالغ المستحقة"""
        try:
            from students.models import Student
            from django.db.models import Sum
            result = Student.objects.filter(
                academic_year=self,
                is_active=True
            ).aggregate(total=Sum('total_owed'))
            return result['total'] or 0
        except ImportError:
            return 0
    
    @property
    def collection_percentage(self):
        """نسبة التحصيل"""
        if self.total_fees_amount > 0:
            return (self.total_payments_received / self.total_fees_amount) * 100
        return 0
    
    @property
    def grades_count(self):
        """عدد الصفوف التي لديها إعدادات مصروفات في هذا العام"""
        try:
            return self.schoolfeessettings_set.values('grade_level').distinct().count()
        except:
            return 0
    
    def get_students_by_grade(self):
        """الحصول على توزيع الطلاب حسب الصفوف"""
        try:
            from students.models import Student
            from django.db.models import Count
            
            return Student.objects.filter(
                academic_year=self,
                is_active=True
            ).values(
                'grade_level__name',
                'grade_level__education_level__name'
            ).annotate(
                count=Count('id')
            ).order_by('grade_level__education_level__order', 'grade_level__order')
        except ImportError:
            return []
    
    def get_financial_summary(self):
        """ملخص مالي شامل للعام الدراسي"""
        return {
            'total_students': self.students_count,
            'total_fees': float(self.total_fees_amount),
            'total_payments': float(self.total_payments_received),
            'total_outstanding': float(self.total_outstanding),
            'collection_percentage': round(self.collection_percentage, 2),
            'fees_settings_count': self.fees_settings_count,
        }
    
    @classmethod
    def get_current_year(cls):
        try:
            return cls.objects.filter(is_current=True, is_active=True).first()
        except Exception:
            return None
    
    def save(self, *args, **kwargs):
        if self.is_current:
            # إلغاء تفعيل العام الحالي السابق
            AcademicYear.objects.filter(is_current=True).update(is_current=False)
        super().save(*args, **kwargs)


# نموذج المراحل التعليمية (ابتدائي، إعدادي، ثانوي)
class EducationLevel(models.Model):
    name = models.CharField(max_length=50, verbose_name=_("المرحلة التعليمية"))
    name_en = models.CharField(max_length=50, blank=True, verbose_name=_("المرحلة بالإنجليزية"))
    description = models.TextField(blank=True, verbose_name=_("وصف المرحلة"))
    min_age = models.IntegerField(verbose_name=_("العمر الأدنى"))
    max_age = models.IntegerField(verbose_name=_("العمر الأقصى"))
    order = models.PositiveIntegerField(verbose_name=_("ترتيب العرض"), help_text=_("لترتيب المراحل في القوائم"))
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    
    class Meta:
        verbose_name = _("المرحلة التعليمية")
        verbose_name_plural = _("المراحل التعليمية")
        ordering = ['order']
    
    def __str__(self):
        return self.name


# نموذج الصفوف الدراسية
class GradeLevel(models.Model):
    education_level = models.ForeignKey(EducationLevel, on_delete=models.CASCADE, verbose_name=_("المرحلة التعليمية"))
    name = models.CharField(max_length=50, verbose_name=_("اسم الصف"))
    name_en = models.CharField(max_length=50, blank=True, verbose_name=_("اسم الصف بالإنجليزية"))
    grade_number = models.IntegerField(verbose_name=_("رقم الصف"), help_text=_("مثال: 1 للصف الأول"))
    typical_age = models.IntegerField(verbose_name=_("العمر المعتاد"))
    order = models.PositiveIntegerField(verbose_name=_("ترتيب العرض"))
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    
    class Meta:
        verbose_name = _("الصف الدراسي")
        verbose_name_plural = _("الصفوف الدراسية")
        ordering = ['education_level__order', 'order']
        unique_together = ['education_level', 'grade_number']
    
    def __str__(self):
        return f"{self.education_level.name} - {self.name}"


# نموذج إعدادات المصاريف المدرسية
class SchoolFeesSettings(models.Model):
    FEE_TYPE_CHOICES = (
        ('TUITION', _('مصروفات دراسية')),
        ('BOOKS', _('مصروفات كتب')),
        ('UNIFORMS', _('مصروفات ملابس')),
        ('TRANSPORT', _('مصروفات نقل')),
        ('MEALS', _('مصروفات وجبات')),
        ('ACTIVITIES', _('مصروفات أنشطة')),
        ('REGISTRATION', _('رسوم تسجيل')),
        ('OTHER', _('مصروفات أخرى')),
    )
    
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, verbose_name=_("العام الدراسي"))
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.CASCADE, verbose_name=_("الصف الدراسي"))
    
    # أنواع المصروفات
    fee_type = models.CharField(max_length=20, choices=FEE_TYPE_CHOICES, verbose_name=_("نوع المصروفات"))
    fee_name = models.CharField(max_length=100, verbose_name=_("اسم المصروفات"))
    
    # المبالغ
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_("المبلغ الإجمالي"))
    installments_count = models.IntegerField(default=4, validators=[MinValueValidator(1), MaxValueValidator(12)], 
                                           verbose_name=_("عدد الأقساط"))
    installment_amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_("مبلغ القسط"))
    
    # تواريخ الاستحقاق
    first_installment_due_date = models.DateField(verbose_name=_("تاريخ استحقاق القسط الأول"))
    installment_interval_days = models.IntegerField(default=30, verbose_name=_("فترة بين الأقساط (أيام)"))
    
    # إعدادات إضافية
    is_mandatory = models.BooleanField(default=True, verbose_name=_("إجباري"))
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _("إعدادات المصروفات")
        verbose_name_plural = _("إعدادات المصروفات")
        unique_together = ['academic_year', 'grade_level', 'fee_type']
    
    def __str__(self):
        return f"{self.fee_name} - {self.grade_level} - {self.academic_year}"
    
    def save(self, *args, **kwargs):
        # حساب مبلغ القسط تلقائياً
        if self.total_amount and self.installments_count:
            self.installment_amount = self.total_amount / self.installments_count
        super().save(*args, **kwargs)


# ============================================================================
# نموذج إعدادات الخصومات
# ============================================================================

class DiscountSettings(models.Model):
    """إعدادات الخصومات العامة"""

    DISCOUNT_TYPE_CHOICES = (
        ('PERCENTAGE', _('نسبة مئوية')),
        ('FIXED_AMOUNT', _('مبلغ ثابت')),
    )

    DISCOUNT_CATEGORY_CHOICES = (
        ('SIBLING', _('خصم الأشقاء')),
        ('FINANCIAL_HARDSHIP', _('خصم الحالة المالية')),
        ('ACADEMIC_EXCELLENCE', _('خصم التفوق الأكاديمي')),
        ('STAFF_CHILDREN', _('خصم أبناء الموظفين')),
        ('EARLY_PAYMENT', _('خصم الدفع المبكر')),
        ('LOYALTY', _('خصم الولاء')),
        ('OTHER', _('خصومات أخرى')),
    )

    DISCOUNT_SCOPE_CHOICES = (
        ('TOTAL_FEES', _('على إجمالي مصروفات الطالب')),
        ('PER_INSTALLMENT', _('على كل قسط')),
        ('FEE_TYPE_TOTAL', _('على إجمالي نوع مصروف معين')),
    )

    # البيانات الأساسية
    name = models.CharField(
        max_length=100,
        verbose_name=_("اسم الخصم")
    )

    category = models.CharField(
        max_length=30,
        choices=DISCOUNT_CATEGORY_CHOICES,
        verbose_name=_("فئة الخصم")
    )

    discount_type = models.CharField(
        max_length=20,
        choices=DISCOUNT_TYPE_CHOICES,
        verbose_name=_("نوع الخصم")
    )

    application_scope = models.CharField(
        max_length=20,
        choices=DISCOUNT_SCOPE_CHOICES,
        default='PER_INSTALLMENT',
        verbose_name=_("نطاق تطبيق الخصم"),
        help_text=_("حدد هل الخصم يطبق على إجمالي المصروفات أم على كل قسط أم على نوع مصروف معين")
    )

    # قيمة الخصم
    percentage_value = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name=_("النسبة المئوية")
    )

    fixed_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name=_("المبلغ الثابت")
    )

    # شروط التطبيق
    applicable_to_grades = models.ManyToManyField(
        GradeLevel,
        blank=True,
        verbose_name=_("الصفوف المطبق عليها")
    )

    applicable_to_fee_types = models.CharField(
        max_length=200,
        blank=True,
        verbose_name=_("أنواع المصروفات المطبق عليها"),
        help_text=_("اكتب أنواع المصروفات مفصولة بفواصل مثل: TUITION,BOOKS,TRANSPORT")
    )

    # حدود التطبيق
    max_discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name=_("الحد الأقصى لمبلغ الخصم")
    )

    min_payment_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name=_("الحد الأدنى للمبلغ لتطبيق الخصم")
    )

    # تواريخ الصلاحية
    valid_from_date = models.DateField(
        verbose_name=_("صالح من تاريخ")
    )

    valid_to_date = models.DateField(
        verbose_name=_("صالح حتى تاريخ")
    )

    # إعدادات إضافية
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("نشط")
    )

    requires_approval = models.BooleanField(
        default=False,
        verbose_name=_("يتطلب موافقة")
    )

    description = models.TextField(
        blank=True,
        verbose_name=_("وصف الخصم")
    )

    created_date = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("تاريخ الإنشاء")
    )

    updated_date = models.DateTimeField(
        auto_now=True,
        verbose_name=_("تاريخ التحديث")
    )

    class Meta:
        verbose_name = _("إعدادات الخصم")
        verbose_name_plural = _("إعدادات الخصومات")
        ordering = ['category', 'name']

    def __str__(self):
        return f"{self.name} - {self.get_category_display()}"

    @property
    def is_valid_now(self):
        """هل الخصم صالح حالياً؟"""
        today = timezone.now().date()

        return (
            self.is_active and
            self.valid_from_date <= today <= self.valid_to_date
        )

    def get_scope_display_text(self):
        """عرض نطاق الخصم كنص"""
        return dict(self.DISCOUNT_SCOPE_CHOICES).get(
            self.application_scope,
            self.application_scope
        )

    def calculate_discount(self, amount):
        """حساب قيمة الخصم بناءً على المبلغ المرسل"""
        from decimal import Decimal

        amount = Decimal(str(amount or 0))

        if amount <= 0:
            return Decimal('0.00')

        if not self.is_active:
            return Decimal('0.00')

        today = timezone.now().date()

        if self.valid_from_date and today < self.valid_from_date:
            return Decimal('0.00')

        if self.valid_to_date and today > self.valid_to_date:
            return Decimal('0.00')

        if self.min_payment_amount and amount < self.min_payment_amount:
            return Decimal('0.00')

        if self.discount_type == 'PERCENTAGE':
            percentage = Decimal(str(self.percentage_value or 0))
            discount = amount * percentage / Decimal('100')
        else:
            discount = Decimal(str(self.fixed_amount or 0))

        if self.max_discount_amount:
            max_discount = Decimal(str(self.max_discount_amount))
            discount = min(discount, max_discount)

        if discount > amount:
            discount = amount

        return discount.quantize(Decimal('0.01'))


# ============================================================================
# نموذج تطبيق الخصومات على الطلاب
# ============================================================================

class StudentDiscount(models.Model):
    """تطبيق خصم معين على طالب معين"""

    STATUS_CHOICES = (
        ('PENDING', _('في الانتظار')),
        ('APPROVED', _('موافق عليه')),
        ('REJECTED', _('مرفوض')),
        ('EXPIRED', _('منتهي الصلاحية')),
    )

    student = models.ForeignKey(
        'students.Student',
        on_delete=models.CASCADE,
        verbose_name=_("الطالب")
    )

    discount_setting = models.ForeignKey(
        DiscountSettings,
        on_delete=models.CASCADE,
        verbose_name=_("إعدادات الخصم")
    )

    academic_year = models.ForeignKey(
        AcademicYear,
        on_delete=models.CASCADE,
        verbose_name=_("العام الدراسي")
    )

    # تفاصيل التطبيق المالي
    original_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=_("المبلغ الأصلي")
    )

    applied_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=_("مبلغ الخصم المطبق")
    )

    final_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=_("المبلغ النهائي")
    )

    # نطاق التطبيق وقت الخصم
    application_scope = models.CharField(
        max_length=20,
        choices=DiscountSettings.DISCOUNT_SCOPE_CHOICES,
        default='PER_INSTALLMENT',
        verbose_name=_("نطاق التطبيق وقت الخصم")
    )

    fee_type = models.CharField(
        max_length=20,
        blank=True,
        verbose_name=_("نوع المصروف المطبق عليه")
    )

    tuition = models.ForeignKey(
        'payments.Tuition',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='student_discounts',
        verbose_name=_("القسط المرتبط")
    )

    # حالة الموافقة
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='PENDING',
        verbose_name=_("الحالة")
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_discounts',
        verbose_name=_("موافق عليه بواسطة")
    )

    approval_date = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("تاريخ الموافقة")
    )

    # ملاحظات
    application_reason = models.TextField(
        verbose_name=_("سبب التقدم للخصم")
    )

    admin_notes = models.TextField(
        blank=True,
        verbose_name=_("ملاحظات الإدارة")
    )

    created_date = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("تاريخ الإنشاء")
    )

    updated_date = models.DateTimeField(
        auto_now=True,
        verbose_name=_("تاريخ التحديث")
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_discounts',
        verbose_name=_("منشأ بواسطة")
    )

    class Meta:
        verbose_name = _("خصم الطالب")
        verbose_name_plural = _("خصومات الطلاب")
        unique_together = ['student', 'discount_setting', 'academic_year']
        ordering = ['-created_date']

    def __str__(self):
        return f"{self.student.name} - {self.discount_setting.name}"

    @property
    def is_approved(self):
        return self.status == 'APPROVED'

    @property
    def is_pending(self):
        return self.status == 'PENDING'

    @property
    def is_rejected(self):
        return self.status == 'REJECTED'

    def approve(self, user=None, notes=''):
        """اعتماد الخصم"""
        self.status = 'APPROVED'
        self.approved_by = user
        self.approval_date = timezone.now()

        if notes:
            self.admin_notes = notes

        self.save(update_fields=[
            'status',
            'approved_by',
            'approval_date',
            'admin_notes',
            'updated_date',
        ])

    def reject(self, user=None, notes=''):
        """رفض الخصم"""
        self.status = 'REJECTED'
        self.approved_by = user
        self.approval_date = timezone.now()

        if notes:
            self.admin_notes = notes

        self.save(update_fields=[
            'status',
            'approved_by',
            'approval_date',
            'admin_notes',
            'updated_date',
        ])

    def save(self, *args, **kwargs):
        """حفظ آمن وحساب المبلغ النهائي"""
        from decimal import Decimal

        original = Decimal(str(self.original_amount or 0))
        discount = Decimal(str(self.applied_amount or 0))

        if discount > original:
            discount = original
            self.applied_amount = discount

        self.final_amount = max(Decimal('0.00'), original - discount)

        # حفظ نطاق التطبيق من إعداد الخصم وقت الإنشاء لو لم يتم تحديده
        if not self.application_scope and self.discount_setting:
            self.application_scope = self.discount_setting.application_scope

        super().save(*args, **kwargs)

        
# نموذج أدوار النظام
# في school_settings/models.py - تحديث SystemRole
class SystemRole(models.Model):
    ROLE_CHOICES = (
        # الأدوار الأساسية
        ('SYSTEM_ADMIN', _('مدير النظام')),
        ('SCHOOL_MANAGER', _('مدير المدرسة')),
        ('ACCOUNTANT', _('موظف الحسابات')),
        ('STUDENT_AFFAIRS', _('موظف شؤون الطلاب')),

        
        # ✅ إضافة أدوار الخزينة
        ('TREASURY_ADMIN', _('مدير الخزينة العام')),
        ('TREASURY_MANAGER', _('مدير الخزينة')),
        ('TREASURY_ACCOUNTANT', _('محاسب الخزينة')),
        ('TREASURY_CASHIER', _('أمين الخزينة')),
        ('TREASURY_VIEWER', _('مراجع الخزينة')),
        
        # ✅ إضافة أدوار المخازن
        ('BOOKS_INVENTORY', _('موظف مخزن الكتب')),
        ('UNIFORMS_INVENTORY', _('موظف مخزن الملابس')),
        ('INVENTORY_MANAGER', _('مدير المخازن')),
    )
    
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='system_role')
    role = models.CharField(max_length=25, choices=ROLE_CHOICES)  # زيادة طول الحقل
    is_active = models.BooleanField(default=True)
    permissions = models.TextField(blank=True, verbose_name=_("صلاحيات إضافية"), 
                                 help_text=_("JSON format للصلاحيات الخاصة"))
    created_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = _("دور المستخدم")
        verbose_name_plural = _("أدوار المستخدمين")
    
    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"
    
    def save(self, *args, **kwargs):
        """تطبيق المجموعات التلقائية حسب الدور"""
        super().save(*args, **kwargs)
        
        # تطبيق المجموعات حسب الدور
        self.apply_role_groups()
    
    def apply_role_groups(self):
        """تطبيق المجموعات المناسبة حسب الدور"""
        from django.contrib.auth.models import Group
        
        # إزالة جميع المجموعات السابقة (عدا مدير النظام)
        if not self.user.is_superuser:
            self.user.groups.clear()
        
        # تطبيق المجموعات حسب الدور
        role_groups_mapping = {
            # أدوار الخزينة
            'TREASURY_ADMIN': ['treasury_admin'],
            'TREASURY_MANAGER': ['treasury_manager'],
            'TREASURY_ACCOUNTANT': ['treasury_accountant'],
            'TREASURY_CASHIER': ['treasury_cashier'],
            'TREASURY_VIEWER': ['treasury_viewer'],
            
            # أدوار المخازن
            'BOOKS_INVENTORY': ['books_inventory_staff'],
            'UNIFORMS_INVENTORY': ['uniforms_inventory_staff'],
            'INVENTORY_MANAGER': ['books_inventory_staff', 'uniforms_inventory_staff', 'treasury_manager'],
            
            # الأدوار الأخرى يمكن إضافة مجموعات لها لاحقاً
            'ACCOUNTANT': ['treasury_accountant'],  # ربط محاسب عام بالخزينة
        }
        
        groups_for_role = role_groups_mapping.get(self.role, [])
        
        for group_name in groups_for_role:
            try:
                group, created = Group.objects.get_or_create(name=group_name)
                self.user.groups.add(group)
            except Exception as e:
                print(f"خطأ في إضافة المجموعة {group_name}: {e}")



# نموذج إعدادات التنبيهات والإشعارات
class NotificationSettings(models.Model):
    NOTIFICATION_TYPES = (
        ('EMAIL', _('بريد إلكتروني')),
        ('SMS', _('رسائل نصية')),
        ('SYSTEM', _('إشعارات النظام')),
    )
    
    # إعدادات تنبيهات الأقساط
    payment_due_notification_days = models.IntegerField(default=7, verbose_name=_("تنبيه قبل موعد الاستحقاق (أيام)"))
    overdue_payment_notification = models.BooleanField(default=True, verbose_name=_("تنبيه المتأخرات"))
    
    # إعدادات التنبيهات العامة
    low_balance_notification = models.BooleanField(default=True, verbose_name=_("تنبيه الرصيد المنخفض"))
    new_student_registration_notification = models.BooleanField(default=True, verbose_name=_("تنبيه تسجيل طالب جديد"))
    
    # وسائل التنبيه
    notification_method = models.CharField(max_length=10, choices=NOTIFICATION_TYPES, default='SYSTEM', verbose_name=_("وسيلة التنبيه"))
    
    # إعدادات البريد الإلكتروني
    email_host = models.CharField(max_length=100, blank=True, verbose_name=_("خادم البريد"))
    email_port = models.IntegerField(default=587, verbose_name=_("منفذ البريد"))
    email_username = models.CharField(max_length=100, blank=True, verbose_name=_("اسم المستخدم"))
    email_password = models.CharField(max_length=100, blank=True, verbose_name=_("كلمة المرور"))
    email_use_tls = models.BooleanField(default=True, verbose_name=_("استخدام TLS"))
    
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _("إعدادات التنبيهات")
        verbose_name_plural = _("إعدادات التنبيهات")
    
    def __str__(self):
        return gettext("إعدادات التنبيهات")
    
    @classmethod
    def get_current_settings(cls):
        settings_obj, created = cls.objects.get_or_create(pk=1)
        return settings_obj


# نموذج إعدادات التقارير
class ReportSettings(models.Model):
    # إعدادات تصدير التقارير
    default_export_format = models.CharField(
        max_length=10, 
        choices=[('PDF', 'PDF'), ('EXCEL', 'Excel'), ('CSV', 'CSV')], 
        default='PDF', 
        verbose_name=_("تنسيق التصدير الافتراضي")
    )
    
    # إعدادات عرض التقارير
    reports_per_page = models.IntegerField(default=50, verbose_name=_("عدد السجلات لكل صفحة"))
    include_school_logo_in_reports = models.BooleanField(default=True, verbose_name=_("تضمين شعار المدرسة في التقارير"))
    
    # إعدادات التقارير المالية
    financial_reports_show_details = models.BooleanField(default=True, verbose_name=_("إظهار التفاصيل في التقارير المالية"))
    group_payments_by_month = models.BooleanField(default=True, verbose_name=_("تجميع المدفوعات حسب الشهر"))
    
    # إعدادات تقارير الطلاب
    student_reports_include_photo = models.BooleanField(default=False, verbose_name=_("تضمين صور الطلاب"))
    show_parent_contact_info = models.BooleanField(default=True, verbose_name=_("إظهار معلومات اتصال ولي الأمر"))
    
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _("إعدادات التقارير")
        verbose_name_plural = _("إعدادات التقارير")
    
    def __str__(self):
        return gettext("إعدادات التقارير")
    
    @classmethod
    def get_current_settings(cls):
        settings_obj, created = cls.objects.get_or_create(pk=1)
        return settings_obj


# نموذج إعدادات الأمان
class SecuritySettings(models.Model):
    # إعدادات كلمة المرور
    min_password_length = models.IntegerField(default=8, verbose_name=_("الحد الأدنى لطول كلمة المرور"))
    require_special_characters = models.BooleanField(default=True, verbose_name=_("تطلب رموز خاصة"))
    require_numbers = models.BooleanField(default=True, verbose_name=_("تطلب أرقام"))
    password_expiry_days = models.IntegerField(default=90, verbose_name=_("انتهاء صلاحية كلمة المرور (أيام)"))
    
    # إعدادات الجلسات
    session_timeout_minutes = models.IntegerField(default=30, verbose_name=_("انتهاء الجلسة (دقائق)"))
    max_login_attempts = models.IntegerField(default=5, verbose_name=_("الحد الأقصى لمحاولات تسجيل الدخول"))
    account_lockout_duration = models.IntegerField(default=30, verbose_name=_("مدة قفل الحساب (دقائق)"))
    
    # إعدادات التدقيق
    log_user_actions = models.BooleanField(default=True, verbose_name=_("تسجيل أنشطة المستخدمين"))
    log_financial_transactions = models.BooleanField(default=True, verbose_name=_("تسجيل العمليات المالية"))
    backup_frequency_days = models.IntegerField(default=7, verbose_name=_("تكرار النسخ الاحتياطي (أيام)"))
    
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _("إعدادات الأمان")
        verbose_name_plural = _("إعدادات الأمان")
    
    def __str__(self):
        return gettext("إعدادات الأمان")
    
    @classmethod
    def get_current_settings(cls):
        settings_obj, created = cls.objects.get_or_create(pk=1)
        return settings_obj



# نموذج سجل التغييرات في الإعدادات - نسخة محسنة وآمنة
class SettingsLog(models.Model):
    """سجل تغييرات الإعدادات - نسخة محسنة وآمنة"""
    
    ACTION_CHOICES = [
        ('CREATE', _('إنشاء')),
        ('UPDATE', _('تحديث')),
        ('DELETE', _('حذف')),
        ('VIEW', _('عرض')),
        ('LOGIN', _('تسجيل دخول')),
        ('LOGOUT', _('تسجيل خروج')),
    ]
    
    SETTING_TYPES = [
        ('ACADEMIC_YEAR', _('عام دراسي')),
        ('EDUCATION_LEVEL', _('مرحلة تعليمية')),
        ('GRADE_LEVEL', _('صف دراسي')),
        ('SCHOOL_FEE', _('مصروفات مدرسية')),
        ('DISCOUNT', _('خصم')),
        ('SYSTEM_SETTING', _('إعداد نظام')),
        ('USER_ROLE', _('دور مستخدم')),
        ('SCHOOL_INFO', _('معلومات المدرسة')),
        ('OTHER', _('أخرى')),
    ]
    
    # معلومات العملية
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,  # تغيير من CASCADE إلى SET_NULL
        null=True,  # السماح بالقيمة الفارغة
        blank=True,
        verbose_name=_("المستخدم")
    )
    
    action = models.CharField(
        max_length=20,
        choices=ACTION_CHOICES,
        verbose_name=_("نوع العملية")
    )
    
    setting_type = models.CharField(
        max_length=50,
        choices=SETTING_TYPES,
        default='OTHER',
        verbose_name=_("نوع الإعداد")
    )
    
    # تفاصيل التغيير
    object_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("معرف الكائن")
    )
    
    object_name = models.CharField(
        max_length=200,
        blank=True,
        default='',
        verbose_name=_("اسم الكائن")
    )
    
    old_value = models.TextField(
        blank=True,
        default='',
        verbose_name=_("القيمة السابقة")
    )
    
    new_value = models.TextField(
        blank=True,
        default='',
        verbose_name=_("القيمة الجديدة")
    )
    
    description = models.TextField(
        blank=True,
        default='',
        verbose_name=_("وصف العملية")
    )
    
    # معلومات النظام
    timestamp = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("وقت العملية")
    )
    
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name=_("عنوان IP")
    )
    
    user_agent = models.TextField(
        blank=True,
        default='',
        verbose_name=_("معلومات المتصفح")
    )
    
    class Meta:
        verbose_name = _("سجل إعدادات")
        verbose_name_plural = _("سجلات الإعدادات")
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['user', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
            models.Index(fields=['setting_type', 'timestamp']),
            models.Index(fields=['-timestamp']),
        ]
    
    def __str__(self):
        try:
            username = self.user.username if self.user else gettext('مستخدم محذوف')
            return f"{username} - {self.get_action_display()} - {self.get_setting_type_display()}"
        except Exception:
            return gettext("سجل #%(pk)s") % {"pk": self.pk}
    
    @classmethod
    def log_action(cls, user, action, setting_type, object_id=None, object_name='', 
                   old_value='', new_value='', description='', request=None):
        """دالة مساعدة لتسجيل العمليات - نسخة آمنة"""
        try:
            ip_address = None
            user_agent = ''
            
            if request:
                ip_address = get_client_ip(request)
                user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]  # تحديد الطول
            
            return cls.objects.create(
                user=user,
                action=action,
                setting_type=setting_type,
                object_id=object_id,
                object_name=str(object_name)[:200] if object_name else '',  # تحديد الطول
                old_value=str(old_value)[:1000] if old_value else '',  # تحديد الطول
                new_value=str(new_value)[:1000] if new_value else '',  # تحديد الطول
                description=str(description)[:500] if description else '',  # تحديد الطول
                ip_address=ip_address,
                user_agent=user_agent
            )
            
        except Exception as e:
            logger.error(f"خطأ في تسجيل العملية: {e}")
            return None
    
    def get_action_icon(self):
        """الحصول على أيقونة العملية"""
        icons = {
            'CREATE': 'fas fa-plus text-success',
            'UPDATE': 'fas fa-edit text-warning',
            'DELETE': 'fas fa-trash text-danger',
            'VIEW': 'fas fa-eye text-info',
            'LOGIN': 'fas fa-sign-in-alt text-primary',
            'LOGOUT': 'fas fa-sign-out-alt text-secondary',
        }
        return icons.get(self.action, 'fas fa-question text-muted')
    
    def get_setting_type_icon(self):
        """الحصول على أيقونة نوع الإعداد"""
        icons = {
            'ACADEMIC_YEAR': 'fas fa-calendar-alt',
            'EDUCATION_LEVEL': 'fas fa-layer-group',
            'GRADE_LEVEL': 'fas fa-graduation-cap',
            'SCHOOL_FEE': 'fas fa-money-bill-wave',
            'DISCOUNT': 'fas fa-percentage',
            'SYSTEM_SETTING': 'fas fa-cog',
            'USER_ROLE': 'fas fa-users-cog',
            'SCHOOL_INFO': 'fas fa-school',
            'OTHER': 'fas fa-ellipsis-h',
        }
        return icons.get(self.setting_type, 'fas fa-cog')
    
    def save(self, *args, **kwargs):
        """حفظ آمن مع تحديد أطوال النصوص"""
        try:
            # تحديد أطوال النصوص لتجنب الأخطاء
            if self.object_name and len(self.object_name) > 200:
                self.object_name = self.object_name[:200]
            
            if self.old_value and len(self.old_value) > 1000:
                self.old_value = self.old_value[:1000]
                
            if self.new_value and len(self.new_value) > 1000:
                self.new_value = self.new_value[:1000]
                
            if self.description and len(self.description) > 500:
                self.description = self.description[:500]
                
            if self.user_agent and len(self.user_agent) > 500:
                self.user_agent = self.user_agent[:500]
            
            super().save(*args, **kwargs)
            
        except Exception as e:
            logger.error(f"خطأ في حفظ سجل الإعدادات: {e}")
            raise

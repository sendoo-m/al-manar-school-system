from django.db import models
from django.utils import timezone
from django.conf import settings
from django.core.validators import MinValueValidator
from decimal import Decimal
from django.db.models import Sum, F
from django.contrib.auth.models import User
from django.utils.translation import gettext, gettext_lazy as _


# نموذج الموردين
class Supplier(models.Model):
    name = models.CharField(max_length=200, verbose_name=_("اسم المورد"))
    contact_person = models.CharField(max_length=100, blank=True, verbose_name=_("الشخص المسؤول"))
    phone_number = models.CharField(max_length=20, blank=True, verbose_name=_("رقم الهاتف"))
    email = models.EmailField(blank=True, verbose_name=_("البريد الإلكتروني"))
    address = models.TextField(blank=True, verbose_name=_("العنوان"))
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإضافة"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("مورد")
        verbose_name_plural = _("الموردين")
        ordering = ['name']
    
    def __str__(self):
        return self.name


# نموذج المواد الدراسية
from django.utils import timezone
class Subject(models.Model):
    # البيانات الأساسية الموجودة
    name = models.CharField(max_length=100, verbose_name=_("اسم المادة"))
    name_en = models.CharField(max_length=100, blank=True, verbose_name=_("الاسم بالإنجليزية"))
    code = models.CharField(max_length=20, blank=True, verbose_name=_("كود المادة"))
    subject_code = models.CharField(max_length=20, blank=True, verbose_name=_("رمز المادة"), help_text=_("رمز مختصر للمادة"))
    description = models.TextField(blank=True, verbose_name=_("الوصف"))
    color = models.CharField(max_length=7, default='#007bff', verbose_name=_("اللون"), help_text=_("لون المادة في الواجهة"))
    
    # إضافة ربط بالصفوف الدراسية والمراحل التعليمية
    grade_levels = models.ManyToManyField(
        'school_settings.GradeLevel', 
        blank=True, 
        verbose_name=_("الصفوف الدراسية"),
        help_text=_("الصفوف التي تُدرّس فيها هذه المادة")
    )
    
    education_levels = models.ManyToManyField(
        'school_settings.EducationLevel', 
        blank=True, 
        verbose_name=_("المراحل التعليمية"),
        help_text=_("المراحل التعليمية التي تتضمن هذه المادة")
    )
    
    # إعدادات إضافية
    is_core_subject = models.BooleanField(default=True, verbose_name=_("مادة أساسية"), help_text=_("هل هذه مادة أساسية أم اختيارية"))
    weekly_hours = models.PositiveIntegerField(default=2, verbose_name=_("عدد الحصص الأسبوعية"))
    
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    created_at = models.DateTimeField(default=timezone.now, verbose_name=_("تاريخ الإضافة"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("مادة دراسية")
        verbose_name_plural = _("المواد الدراسية")
        ordering = ['name']
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['is_active']),
            models.Index(fields=['is_core_subject']),
        ]
    
    def __str__(self):
        return self.name
    
    # خصائص محسوبة
    @property
    def books_count(self):
        return self.book_set.count()
    
    @property
    def active_books_count(self):
        return self.book_set.filter(is_active=True).count()
    
    @property
    def total_books_stock(self):
        total = self.book_set.aggregate(total=models.Sum('total_stock'))['total']
        return total or 0
    
    @property
    def grade_levels_names(self):
        """أسماء الصفوف الدراسية مفصولة بفاصلة"""
        return ', '.join([grade.name for grade in self.grade_levels.all()])
    
    @property
    def education_levels_names(self):
        """أسماء المراحل التعليمية مفصولة بفاصلة"""
        return ', '.join([level.name for level in self.education_levels.all()])
    
    def get_books_for_grade(self, grade_level):
        """الحصول على الكتب المناسبة للصف الدراسي"""
        return self.book_set.filter(
            grade_levels=grade_level,
            is_active=True,
            available_stock__gt=0
        )
    
    def get_grade_levels_list(self):
        """قائمة بكافة الصفوف الدراسية للمادة"""
        return list(self.grade_levels.values('id', 'name', 'education_level__name'))

# نموذج الكتب - محدث
class Book(models.Model):
    BOOK_TYPE_CHOICES = (
        ('MINISTRY', _('كتاب وزاري')),
        ('WORKBOOK', _('كتاب تمارين وزاري')),
        ('MANAR_BOOK', _('كتاب المدرسة')),
        ('MANAR_SUMMARY', _('ملخص المدرسة')),
        ('MANAR_EXERCISES', _('تمارين المدرسة')),
        ('REFERENCE', _('كتاب مرجعي')),
        ('DICTIONARY', _('قاموس')),
        ('ATLAS', _('أطلس')),
        ('OTHER', _('أخرى')),
    )
    
    title = models.CharField(max_length=200, verbose_name=_("عنوان الكتاب"))
    book_type = models.CharField(max_length=20, choices=BOOK_TYPE_CHOICES, default='MINISTRY', verbose_name=_("نوع الكتاب"))
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, verbose_name=_("المادة الدراسية"))
    grade_levels = models.ManyToManyField('school_settings.GradeLevel', blank=True, verbose_name=_("الصفوف الدراسية"))
    
    # معلومات إضافية للكتب الخاصة بالمدرسة
    edition_year = models.CharField(max_length=10, blank=True, verbose_name=_("سنة الطبعة"))
    academic_year = models.CharField(max_length=20, blank=True, verbose_name=_("السنة الدراسية"))
    term = models.CharField(max_length=20, choices=[
        ('FIRST', _('الترم الأول')),
        ('SECOND', _('الترم الثاني')),
        ('FULL_YEAR', _('السنة كاملة'))
    ], default='FULL_YEAR', verbose_name=_("الفترة الدراسية"))
    
    # تفاصيل إضافية للملخصات والكتب الخاصة
    description = models.TextField(blank=True, verbose_name=_("الوصف"))
    pages_count = models.IntegerField(null=True, blank=True, validators=[MinValueValidator(1)], verbose_name=_("عدد الصفحات"))
    
    # المخزون
    total_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("إجمالي المخزون"))
    available_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("المتاح للتوزيع"))
    distributed_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الموزع"))
    damaged_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("التالف"))
    
    # معلومات إضافية
    cost_price = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name=_("سعر التكلفة"))
    minimum_stock_level = models.IntegerField(default=10, validators=[MinValueValidator(0)], verbose_name=_("الحد الأدنى للمخزون"))
    
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإضافة"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("كتاب")
        verbose_name_plural = _("الكتب")
        ordering = ['title']
        indexes = [
            models.Index(fields=['subject', 'book_type']),
            models.Index(fields=['available_stock']),
        ]
    
    def __str__(self):
        return f"{self.title} - {self.subject.name}"
    
    @property
    def is_low_stock(self):
        """التحقق من انخفاض المخزون"""
        return self.available_stock <= self.minimum_stock_level
    
    @property
    def stock_status(self):
        """حالة المخزون"""
        if self.available_stock == 0:
            return 'نفد المخزون'
        elif self.is_low_stock:
            return 'مخزون منخفض'
        else:
            return 'متوفر'
    
    @property
    def is_manar_material(self):
        """التحقق من كون المادة من إنتاج المدرسة"""
        return self.book_type.startswith('MANAR_')
    
    @property
    def type_display_with_icon(self):
        """عرض نوع الكتاب مع أيقونة"""
        icons = {
            'MINISTRY': '<i class="fas fa-university text-primary"></i>',
            'WORKBOOK': '<i class="fas fa-edit text-info"></i>',
            'MANAR_BOOK': '<i class="fas fa-star text-warning"></i>',
            'MANAR_SUMMARY': '<i class="fas fa-clipboard-list text-success"></i>',
            'MANAR_EXERCISES': '<i class="fas fa-pencil-alt text-info"></i>',
            'REFERENCE': '<i class="fas fa-book text-secondary"></i>',
            'DICTIONARY': '<i class="fas fa-language text-primary"></i>',
            'ATLAS': '<i class="fas fa-globe text-info"></i>',
            'OTHER': '<i class="fas fa-book-open text-muted"></i>',
        }
        return f'{icons.get(self.book_type, "")} {self.get_book_type_display()}'
    
    def update_stock(self):
        """إعادة حساب المخزون المتاح وحفظ كل عدادات المخزون"""
        self.available_stock = self.total_stock - self.distributed_count - self.damaged_count
        self.save(update_fields=['total_stock', 'distributed_count', 'damaged_count', 'available_stock', 'updated_at'])

    
    @property
    def actual_total_stock(self):
        """إجمالي المخزون الفعلي من إيصالات الاستلام"""
        from django.db.models import Sum
        
        total = BookReceiptItem.objects.filter(book=self).aggregate(
            total_received=Sum('quantity_received')
        )['total_received'] or 0
        
        return total

    @property
    def actual_damaged_count(self):
        """إجمالي التالف الفعلي من إيصالات الاستلام"""
        from django.db.models import Sum
        
        damaged = BookReceiptItem.objects.filter(book=self).aggregate(
            total_damaged=Sum('quantity_damaged')
        )['total_damaged'] or 0
        
        return damaged

    @property
    def actual_distributed_count(self):
        """إجمالي الموزع الفعلي من إيصالات التوزيع"""
        from django.db.models import Sum
        
        # إذا كان لديك نموذج للتوزيع
        try:
            distributed = BookDistributionItem.objects.filter(book=self, is_distributed=True).aggregate(
                total_distributed=Sum('quantity_distributed')
            )['total_distributed'] or 0
            return distributed
        except:
            return 0

    @property
    def actual_available_stock(self):
        """المخزون المتاح الفعلي"""
        total = self.actual_total_stock
        damaged = self.actual_damaged_count
        distributed = self.actual_distributed_count
        
        return max(0, total - damaged - distributed)

    @property
    def is_low_stock(self):
        """هل المخزون منخفض"""
        return self.actual_available_stock <= self.minimum_stock_level

    def sync_stock_from_receipts(self):
        """تحديث أرقام المخزون من إيصالات الاستلام"""
        self.total_stock = self.actual_total_stock
        self.damaged_count = self.actual_damaged_count
        self.distributed_count = self.actual_distributed_count
        self.available_stock = self.total_stock - self.distributed_count - self.damaged_count
        self.save(update_fields=['total_stock', 'damaged_count', 'distributed_count', 'available_stock'])

# نموذج الكراسات
class Notebook(models.Model):
    NOTEBOOK_TYPE_CHOICES = (
        ('LINED', _('مسطر')),
        ('SQUARED', _('مربعات')),
        ('BLANK', _('أبيض')),
        ('DRAWING', _('رسم')),
        ('MUSIC', _('موسيقى')),
        ('OTHER', _('أخرى')),
    )
    
    SIZE_CHOICES = (
        ('A4', 'A4'),
        ('A5', 'A5'),
        ('B5', 'B5'),
        ('SMALL', _('صغير')),
        ('MEDIUM', _('متوسط')),
        ('LARGE', _('كبير')),
    )
    
    name = models.CharField(max_length=150, verbose_name=_("اسم الكراسة"))
    notebook_type = models.CharField(max_length=10, choices=NOTEBOOK_TYPE_CHOICES, verbose_name=_("نوع الكراسة"))
    size = models.CharField(max_length=10, choices=SIZE_CHOICES, default='A4', verbose_name=_("الحجم"))
    pages_count = models.IntegerField(default=60, validators=[MinValueValidator(1)], verbose_name=_("عدد الصفحات"))
    
    # المخزون
    total_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("إجمالي المخزون"))
    available_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("المتاح للتوزيع"))
    distributed_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الموزع"))
    damaged_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("التالف"))
    
    # معلومات إضافية
    cost_price = models.DecimalField(max_digits=6, decimal_places=2, default=0, verbose_name=_("سعر التكلفة"))
    minimum_stock_level = models.IntegerField(default=50, validators=[MinValueValidator(0)], verbose_name=_("الحد الأدنى للمخزون"))
    
    grade_levels = models.ManyToManyField('school_settings.GradeLevel', blank=True, verbose_name=_("الصفوف الدراسية"))
    
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإضافة"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("كراسة")
        verbose_name_plural = _("الكراسات")
        ordering = ['name']
    
    def __str__(self):
        return f"{self.name} - {self.get_notebook_type_display()}"
    
    @property
    def is_low_stock(self):
        return self.available_stock <= self.minimum_stock_level
    
    @property
    def stock_status(self):
        if self.available_stock == 0:
            return 'نفد المخزون'
        elif self.is_low_stock:
            return 'مخزون منخفض'
        else:
            return 'متوفر'
    
    def update_stock(self):
        self.available_stock = self.total_stock - self.distributed_count - self.damaged_count
        self.save()


# نموذج الأدوات المكتبية والمدرسية
class SchoolSupply(models.Model):
    SUPPLY_CATEGORY_CHOICES = (
        ('STATIONERY', _('أدوات مكتبية')),
        ('ART', _('أدوات فنية')),
        ('SCIENCE', _('أدوات علمية')),
        ('SPORTS', _('أدوات رياضية')),
        ('ELECTRONICS', _('إلكترونيات')),
        ('CLEANING', _('أدوات تنظيف')),
        ('OTHER', _('أخرى')),
    )
    
    name = models.CharField(max_length=150, verbose_name=_("اسم الأداة"))
    category = models.CharField(max_length=15, choices=SUPPLY_CATEGORY_CHOICES, verbose_name=_("الفئة"))
    description = models.TextField(blank=True, verbose_name=_("الوصف"))
    unit = models.CharField(max_length=20, default='قطعة', verbose_name=_("الوحدة"))
    
    # المخزون
    total_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("إجمالي المخزون"))
    available_stock = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("المتاح للتوزيع"))
    distributed_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الموزع"))
    damaged_count = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("التالف"))
    
    cost_price = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name=_("سعر التكلفة"))
    minimum_stock_level = models.IntegerField(default=10, validators=[MinValueValidator(0)], verbose_name=_("الحد الأدنى للمخزون"))
    
    grade_levels = models.ManyToManyField('school_settings.GradeLevel', blank=True, verbose_name=_("الصفوف الدراسية"))
    
    is_active = models.BooleanField(default=True, verbose_name=_("نشط"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإضافة"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("أداة مدرسية")
        verbose_name_plural = _("الأدوات المدرسية")
        ordering = ['category', 'name']
    
    def __str__(self):
        return f"{self.name} - {self.get_category_display()}"
    
    @property
    def is_low_stock(self):
        return self.available_stock <= self.minimum_stock_level
    
    @property
    def stock_status(self):
        if self.available_stock == 0:
            return 'نفد المخزون'
        elif self.is_low_stock:
            return 'مخزون منخفض'
        else:
            return 'متوفر'
    
    def update_stock(self):
        self.available_stock = self.total_stock - self.distributed_count - self.damaged_count
        self.save()


# نموذج استلام البضائع من المورد
class StockReceipt(models.Model):
    RECEIPT_TYPE_CHOICES = (
        ('BOOKS', _('كتب')),
        ('NOTEBOOKS', _('كراسات')),
        ('SUPPLIES', _('أدوات مدرسية')),
    )
    
    receipt_number = models.CharField(max_length=20, unique=True, verbose_name=_("رقم الإيصال"))
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, verbose_name=_("المورد"))
    receipt_type = models.CharField(max_length=15, choices=RECEIPT_TYPE_CHOICES, verbose_name=_("نوع البضاعة"))
    
    receipt_date = models.DateField(default=timezone.now, verbose_name=_("تاريخ الاستلام"))
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name=_("مستلم بواسطة"))
    
    total_items = models.IntegerField(default=0, verbose_name=_("إجمالي الكمية"))
    damaged_items = models.IntegerField(default=0, verbose_name=_("الكمية التالفة"))
    total_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_("إجمالي التكلفة"))
    
    invoice_number = models.CharField(max_length=50, blank=True, verbose_name=_("رقم الفاتورة"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإنشاء"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("إيصال استلام")
        verbose_name_plural = _("إيصالات الاستلام")
        ordering = ['-receipt_date', '-created_at']
    
    def __str__(self):
        return gettext("إيصال %(number)s - %(supplier)s") % {"number": self.receipt_number, "supplier": self.supplier.name}
    
    def save(self, *args, **kwargs):
        if not self.receipt_number:
            # إنشاء رقم إيصال تلقائي
            today = timezone.now()
            prefix = f"RCP-{today.strftime('%Y%m%d')}"
            last_receipt = StockReceipt.objects.filter(
                receipt_number__startswith=prefix
            ).order_by('-receipt_number').first()
            
            if last_receipt:
                last_num = int(last_receipt.receipt_number.split('-')[-1])
                new_num = last_num + 1
            else:
                new_num = 1
            
            self.receipt_number = f"{prefix}-{new_num:04d}"
        
        super().save(*args, **kwargs)



# ============================================================================
# حركة المخزون — المكان الوحيد الذي يغيّر عدادات المخزون
# ============================================================================

def adjust_item_stock(item, total=0, distributed=0, damaged=0):
    """
    تعديل عدادات مخزون عنصر (كتاب/كراسة/أداة) بشكل ذري على مستوى قاعدة البيانات
    باستخدام F() لتجنب الكتابة فوق قيم قديمة، ثم إعادة حساب المخزون المتاح.
    """
    if not (total or distributed or damaged):
        return
    model = type(item)
    model.objects.filter(pk=item.pk).update(
        total_stock=F('total_stock') + total,
        distributed_count=F('distributed_count') + distributed,
        damaged_count=F('damaged_count') + damaged,
    )
    model.objects.filter(pk=item.pk).update(
        available_stock=F('total_stock') - F('distributed_count') - F('damaged_count'),
    )
    item.refresh_from_db(fields=['total_stock', 'distributed_count', 'damaged_count', 'available_stock'])


def _distributed_effect(quantity_distributed, is_distributed):
    return quantity_distributed if (is_distributed and quantity_distributed > 0) else 0


def _save_distribution_item(instance, item_field, *args, **kwargs):
    """
    حفظ عنصر توزيع وتطبيق فرق الكمية الموزعة فقط على المخزون،
    حتى لا تُخصم الكمية مرة أخرى عند كل حفظ.
    """
    model = type(instance)
    old_effect = 0
    if instance.pk:
        old = model.objects.filter(pk=instance.pk).values('quantity_distributed', 'is_distributed').first()
        if old:
            old_effect = _distributed_effect(old['quantity_distributed'], old['is_distributed'])

    new_effect = _distributed_effect(instance.quantity_distributed, instance.is_distributed)
    if new_effect and not instance.distribution_date:
        instance.distribution_date = timezone.now()

    models.Model.save(instance, *args, **kwargs)

    delta = new_effect - old_effect
    if delta:
        adjust_item_stock(getattr(instance, item_field), distributed=delta)


# نموذج تفاصيل استلام الكتب
class BookReceiptItem(models.Model):
    receipt = models.ForeignKey(StockReceipt, on_delete=models.CASCADE, related_name='book_items', verbose_name=_("الإيصال"))
    book = models.ForeignKey(Book, on_delete=models.CASCADE, verbose_name=_("الكتاب"))
    quantity_received = models.IntegerField(validators=[MinValueValidator(1)], verbose_name=_("الكمية المستلمة"))
    quantity_damaged = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية التالفة"))
    unit_cost = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name=_("سعر الوحدة"))
    total_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_("إجمالي التكلفة"))
    
    class Meta:
        verbose_name = _("عنصر استلام كتاب")
        verbose_name_plural = _("عناصر استلام الكتب")
    
    def save(self, *args, **kwargs):
        self.total_cost = self.unit_cost * self.quantity_received
        is_new = self._state.adding
        super().save(*args, **kwargs)
        
        # تحديث مخزون الكتاب مرة واحدة عند إنشاء العنصر (الحذف يُعالج في إشارة post_delete)
        if is_new:
            adjust_item_stock(self.book, total=self.quantity_received, damaged=self.quantity_damaged)


# نموذج تفاصيل استلام الكراسات
class NotebookReceiptItem(models.Model):
    receipt = models.ForeignKey(StockReceipt, on_delete=models.CASCADE, related_name='notebook_items', verbose_name=_("الإيصال"))
    notebook = models.ForeignKey(Notebook, on_delete=models.CASCADE, verbose_name=_("الكراسة"))
    quantity_received = models.IntegerField(validators=[MinValueValidator(1)], verbose_name=_("الكمية المستلمة"))
    quantity_damaged = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية التالفة"))
    unit_cost = models.DecimalField(max_digits=6, decimal_places=2, default=0, verbose_name=_("سعر الوحدة"))
    total_cost = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name=_("إجمالي التكلفة"))
    
    class Meta:
        verbose_name = _("عنصر استلام كراسة")
        verbose_name_plural = _("عناصر استلام الكراسات")
    
    def save(self, *args, **kwargs):
        self.total_cost = self.unit_cost * self.quantity_received
        is_new = self._state.adding
        super().save(*args, **kwargs)
        
        # تحديث مخزون الكراسة مرة واحدة عند إنشاء العنصر (الحذف يُعالج في إشارة post_delete)
        if is_new:
            adjust_item_stock(self.notebook, total=self.quantity_received, damaged=self.quantity_damaged)


# نموذج تفاصيل استلام الأدوات المدرسية
class SupplyReceiptItem(models.Model):
    receipt = models.ForeignKey(StockReceipt, on_delete=models.CASCADE, related_name='supply_items', verbose_name=_("الإيصال"))
    supply = models.ForeignKey(SchoolSupply, on_delete=models.CASCADE, verbose_name=_("الأداة المدرسية"))
    quantity_received = models.IntegerField(validators=[MinValueValidator(1)], verbose_name=_("الكمية المستلمة"))
    quantity_damaged = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية التالفة"))
    unit_cost = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name=_("سعر الوحدة"))
    total_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_("إجمالي التكلفة"))
    
    class Meta:
        verbose_name = _("عنصر استلام أداة مدرسية")
        verbose_name_plural = _("عناصر استلام الأدوات المدرسية")
    
    def save(self, *args, **kwargs):
        self.total_cost = self.unit_cost * self.quantity_received
        is_new = self._state.adding
        super().save(*args, **kwargs)
        
        # تحديث مخزون الأداة المدرسية مرة واحدة عند إنشاء العنصر (الحذف يُعالج في إشارة post_delete)
        if is_new:
            adjust_item_stock(self.supply, total=self.quantity_received, damaged=self.quantity_damaged)


# نموذج توزيع المواد على الطلاب - إصلاح max_length
class StudentDistribution(models.Model):
    DISTRIBUTION_STATUS_CHOICES = (
        ('PENDING', _('في الانتظار')),
        ('PARTIAL', _('موزع جزئياً')),  # تقصير النص
        ('COMPLETED', _('مكتمل')),
        ('CANCELLED', _('ملغي')),
    )
    
    student = models.ForeignKey('students.Student', on_delete=models.CASCADE, verbose_name=_("الطالب"))
    distribution_date = models.DateField(default=timezone.now, verbose_name=_("تاريخ التوزيع"))
    distributed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name=_("موزع بواسطة"))
    
    # التحقق من دفع القسط الأول
    first_installment_verified = models.BooleanField(default=False, verbose_name=_("تم التحقق من دفع القسط الأول"))
    verification_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ التحقق"))
    verification_notes = models.TextField(blank=True, verbose_name=_("ملاحظات التحقق"))
    
    # إصلاح max_length إلى 25 ليتسع أطول قيمة
    status = models.CharField(max_length=25, choices=DISTRIBUTION_STATUS_CHOICES, default='PENDING', verbose_name=_("الحالة"))
    total_items = models.IntegerField(default=0, verbose_name=_("إجمالي العناصر"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإنشاء"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("تاريخ التحديث"))
    
    class Meta:
        verbose_name = _("توزيع الطالب")
        verbose_name_plural = _("توزيعات الطلاب")
        ordering = ['-distribution_date', '-created_at']
        unique_together = ['student', 'distribution_date']  # توزيع واحد لكل طالب في اليوم
    
    def __str__(self):
        return gettext("توزيع %(student)s - %(date)s") % {"student": self.student.name, "date": self.distribution_date}
    
    def can_distribute(self):
        """التحقق من إمكانية التوزيع"""
        return self.first_installment_verified and self.status != 'CANCELLED'


# نموذج تفاصيل توزيع الكتب
class BookDistributionItem(models.Model):
    distribution = models.ForeignKey(StudentDistribution, on_delete=models.CASCADE, related_name='book_items', verbose_name=_("التوزيع"))
    book = models.ForeignKey(Book, on_delete=models.CASCADE, verbose_name=_("الكتاب"))
    quantity_requested = models.IntegerField(default=1, validators=[MinValueValidator(1)], verbose_name=_("الكمية المطلوبة"))
    quantity_distributed = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية الموزعة"))
    is_distributed = models.BooleanField(default=False, verbose_name=_("تم التوزيع"))
    distribution_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ التوزيع"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    class Meta:
        verbose_name = _("توزيع كتاب")
        verbose_name_plural = _("توزيعات الكتب")
    
    def save(self, *args, **kwargs):
        _save_distribution_item(self, 'book', *args, **kwargs)


# نموذج تفاصيل توزيع الكراسات
class NotebookDistributionItem(models.Model):
    distribution = models.ForeignKey(StudentDistribution, on_delete=models.CASCADE, related_name='notebook_items', verbose_name=_("التوزيع"))
    notebook = models.ForeignKey(Notebook, on_delete=models.CASCADE, verbose_name=_("الكراسة"))
    quantity_requested = models.IntegerField(default=1, validators=[MinValueValidator(1)], verbose_name=_("الكمية المطلوبة"))
    quantity_distributed = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية الموزعة"))
    is_distributed = models.BooleanField(default=False, verbose_name=_("تم التوزيع"))
    distribution_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ التوزيع"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    class Meta:
        verbose_name = _("توزيع كراسة")
        verbose_name_plural = _("توزيعات الكراسات")
    
    def save(self, *args, **kwargs):
        _save_distribution_item(self, 'notebook', *args, **kwargs)


# نموذج تفاصيل توزيع الأدوات المدرسية
class SupplyDistributionItem(models.Model):
    distribution = models.ForeignKey(StudentDistribution, on_delete=models.CASCADE, related_name='supply_items', verbose_name=_("التوزيع"))
    supply = models.ForeignKey(SchoolSupply, on_delete=models.CASCADE, verbose_name=_("الأداة المدرسية"))
    quantity_requested = models.IntegerField(default=1, validators=[MinValueValidator(1)], verbose_name=_("الكمية المطلوبة"))
    quantity_distributed = models.IntegerField(default=0, validators=[MinValueValidator(0)], verbose_name=_("الكمية الموزعة"))
    is_distributed = models.BooleanField(default=False, verbose_name=_("تم التوزيع"))
    distribution_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ التوزيع"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    class Meta:
        verbose_name = _("توزيع أداة مدرسية")
        verbose_name_plural = _("توزيعات الأدوات المدرسية")
    
    def save(self, *args, **kwargs):
        _save_distribution_item(self, 'supply', *args, **kwargs)


# نموذج تسجيل النواقص
class StockShortage(models.Model):
    ITEM_TYPE_CHOICES = (
        ('BOOK', _('كتاب')),
        ('NOTEBOOK', _('كراسة')),
        ('SUPPLY', _('أداة مدرسية')),
    )
    
    SHORTAGE_STATUS_CHOICES = (
        ('REPORTED', _('مُبلغ عنه')),
        ('ACKNOWLEDGED', _('معترف به')),
        ('ORDERED', _('تم الطلب')),
        ('RESOLVED', _('تم الحل')),
    )
    
    item_type = models.CharField(max_length=10, choices=ITEM_TYPE_CHOICES, verbose_name=_("نوع العنصر"))
    item_name = models.CharField(max_length=200, verbose_name=_("اسم العنصر"))
    
    # مراجع للعناصر
    book = models.ForeignKey(Book, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("الكتاب"))
    notebook = models.ForeignKey(Notebook, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("الكراسة"))
    supply = models.ForeignKey(SchoolSupply, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("الأداة المدرسية"))
    
    current_stock = models.IntegerField(verbose_name=_("المخزون الحالي"))
    required_quantity = models.IntegerField(verbose_name=_("الكمية المطلوبة"))
    shortage_quantity = models.IntegerField(verbose_name=_("كمية النقص"))
    
    status = models.CharField(max_length=15, choices=SHORTAGE_STATUS_CHOICES, default='REPORTED', verbose_name=_("الحالة"))
    priority = models.CharField(max_length=10, choices=[('HIGH', _('عالي')), ('MEDIUM', _('متوسط')), ('LOW', _('منخفض'))], default='MEDIUM', verbose_name=_("الأولوية"))
    
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name=_("مُبلغ بواسطة"))
    reported_date = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ البلاغ"))
    
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    resolution_notes = models.TextField(blank=True, verbose_name=_("ملاحظات الحل"))
    resolved_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ الحل"))
    
    class Meta:
        verbose_name = _("نقص في المخزون")
        verbose_name_plural = _("النواقص في المخزون")
        ordering = ['-reported_date', 'priority']
    
    def __str__(self):
        return gettext("نقص في %(item)s - كمية: %(qty)s") % {"item": self.item_name, "qty": self.shortage_quantity}
    
    def save(self, *args, **kwargs):
        if self.status == 'RESOLVED' and not self.resolved_date:
            self.resolved_date = timezone.now()
        super().save(*args, **kwargs)


class ShortageReport(models.Model):
    """تقارير النقص في المخزون"""
    ITEM_TYPE_CHOICES = [
        ('BOOK', _('كتاب')),
        ('NOTEBOOK', _('كراسة')),
        ('SUPPLY', _('أداة مدرسية')),
    ]
    
    STATUS_CHOICES = [
        ('PENDING', _('في الانتظار')),
        ('IN_PROGRESS', _('قيد المعالجة')),
        ('RESOLVED', _('تم الحل')),
        ('CANCELLED', _('ملغي')),
    ]
    
    PRIORITY_CHOICES = [
        ('LOW', _('منخفض')),
        ('MEDIUM', _('متوسط')),
        ('HIGH', _('عالي')),
        ('URGENT', _('عاجل')),
    ]
    
    item_type = models.CharField(max_length=20, choices=ITEM_TYPE_CHOICES, verbose_name=_("نوع العنصر"))
    item_id = models.PositiveIntegerField(verbose_name=_("معرف العنصر"))
    item_name = models.CharField(max_length=255, verbose_name=_("اسم العنصر"))
    current_stock = models.PositiveIntegerField(default=0, verbose_name=_("المخزون الحالي"))
    requested_quantity = models.PositiveIntegerField(verbose_name=_("الكمية المطلوبة"))
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='MEDIUM', verbose_name=_("الأولوية"))
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', verbose_name=_("الحالة"))
    notes = models.TextField(blank=True, verbose_name=_("ملاحظات"))
    
    # استخدام settings.AUTH_USER_MODEL بدلاً من User مباشرة
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name=_("مُبلغ بواسطة"))
    report_date = models.DateTimeField(auto_now_add=True, verbose_name=_("تاريخ الإبلاغ"))
    resolved_date = models.DateTimeField(null=True, blank=True, verbose_name=_("تاريخ الحل"))
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, 
                                   related_name='resolved_shortages', verbose_name=_("حُل بواسطة"))
    
    class Meta:
        verbose_name = _("تقرير نقص")
        verbose_name_plural = _("تقارير النقص")
        ordering = ['-report_date']
        indexes = [
            models.Index(fields=['status', 'item_type']),
            models.Index(fields=['priority', 'report_date']),
        ]
    
    def __str__(self):
        return gettext("نقص %(type)s: %(item)s") % {"type": self.get_item_type_display(), "item": self.item_name}

    @property
    def shortage_quantity(self):
        """كمية النقص"""
        return max(0, self.requested_quantity - self.current_stock)
    
    @property
    def is_urgent(self):
        """هل التقرير عاجل"""
        return self.priority in ['HIGH', 'URGENT'] or self.current_stock == 0
    
    def mark_as_resolved(self, resolved_by, notes=None):
        """وضع علامة كمحلول"""
        self.status = 'RESOLVED'
        self.resolved_by = resolved_by
        self.resolved_date = timezone.now()
        if notes:
            self.notes = f"{self.notes}\n\nحُل في {timezone.now().strftime('%Y-%m-%d %H:%M')}: {notes}" if self.notes else f"حُل في {timezone.now().strftime('%Y-%m-%d %H:%M')}: {notes}"
        self.save()

# ============================================================================
# إرجاع المخزون عند حذف عناصر الاستلام أو التوزيع
# (يعمل أيضاً مع الحذف الجماعي QuerySet.delete() والحذف المتتالي)
# ============================================================================

from django.db.models.signals import post_delete
from django.dispatch import receiver


def _reverse_receipt_item(instance, item_field):
    item = getattr(instance, item_field, None)
    if item is not None and type(item).objects.filter(pk=item.pk).exists():
        adjust_item_stock(item, total=-instance.quantity_received, damaged=-instance.quantity_damaged)


def _reverse_distribution_item(instance, item_field):
    effect = _distributed_effect(instance.quantity_distributed, instance.is_distributed)
    item = getattr(instance, item_field, None)
    if effect and item is not None and type(item).objects.filter(pk=item.pk).exists():
        adjust_item_stock(item, distributed=-effect)


@receiver(post_delete, sender=BookReceiptItem)
def _book_receipt_item_deleted(sender, instance, **kwargs):
    _reverse_receipt_item(instance, 'book')


@receiver(post_delete, sender=NotebookReceiptItem)
def _notebook_receipt_item_deleted(sender, instance, **kwargs):
    _reverse_receipt_item(instance, 'notebook')


@receiver(post_delete, sender=SupplyReceiptItem)
def _supply_receipt_item_deleted(sender, instance, **kwargs):
    _reverse_receipt_item(instance, 'supply')


@receiver(post_delete, sender=BookDistributionItem)
def _book_distribution_item_deleted(sender, instance, **kwargs):
    _reverse_distribution_item(instance, 'book')


@receiver(post_delete, sender=NotebookDistributionItem)
def _notebook_distribution_item_deleted(sender, instance, **kwargs):
    _reverse_distribution_item(instance, 'notebook')


@receiver(post_delete, sender=SupplyDistributionItem)
def _supply_distribution_item_deleted(sender, instance, **kwargs):
    _reverse_distribution_item(instance, 'supply')

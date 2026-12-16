"""
Student import / export for the admin.

The spreadsheet format (column headers, yes/no words, choice labels) is Arabic because
the files are prepared by Arabic-speaking staff; only the admin UI messages are translated.
"""
import csv
import functools
import io
from datetime import datetime

import openpyxl
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.contrib.admin import helpers as admin_helpers
from django.http import HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import translation
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _g, gettext_lazy as _

from school_settings.models import AcademicYear as SettingsAcademicYear, GradeLevel

from .models import ArchiveStudent, Student

# ===================================
# أدوات مساعدة للاستيراد
# ===================================

def arabic_data(func):
    """Run an export in Arabic so files match the Arabic import format."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with translation.override('ar'):
            return func(*args, **kwargs)
    return wrapper



def get_text_value(data, *keys):
    for key in keys:
        value = data.get(key)
        if value is not None and str(value).strip() not in ['', 'None']:
            return str(value).strip()
    return ''


def get_bool_value(data, *keys):
    value = get_text_value(data, *keys).strip().lower()
    true_values = ['1', 'true', 'yes', 'y', 'نعم', 'صح', 'صحيح', 'موجود']
    false_values = ['0', 'false', 'no', 'n', 'لا', 'خطأ', 'غير موجود']

    if value in true_values:
        return True
    if value in false_values:
        return False
    return False


def get_choice_value(value, choices, default=''):
    value = str(value or '').strip()
    if not value:
        return default

    choices_dict = dict(choices)
    # Accept the Arabic file labels and the English admin labels.
    labels_to_values = {}
    for lang in ('ar', 'en'):
        with translation.override(lang):
            labels_to_values.update({str(label).strip(): key for key, label in choices})

    if value in choices_dict:
        return value
    if value in labels_to_values:
        return labels_to_values[value]
    return default


def parse_date_value(value):
    if not value:
        return None

    if hasattr(value, 'date'):
        try:
            return value.date()
        except Exception:
            pass

    value = str(value).strip()
    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d']:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def parse_decimal_value(value):
    try:
        if value in [None, '']:
            return 0
        return float(value)
    except (ValueError, TypeError):
        return 0


# ===================================
# إجراءات مخصصة
# ===================================

@arabic_data
def export_students_to_csv(modeladmin, request, queryset):
    """تصدير الطلاب المحددين إلى ملف CSV"""
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="students_export_{datetime.now().strftime("%Y%m%d_%H%M")}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(modeladmin.get_export_headers())

    for student in queryset:
        writer.writerow(modeladmin.student_to_export_row(student))

    return response


export_students_to_csv.short_description = _("Export selected students to CSV")


def archive_selected_students(modeladmin, request, queryset):
    """Move the selected students to the archive (after a confirmation page)."""
    # Deleting a student cascades to its tuition and payment records, and deleting a payment
    # record reverses its treasury income. Never let an archive silently undo collected money.
    with_payments = queryset.filter(tuition_payments__payment_records__isnull=False).distinct()
    if with_payments.exists():
        names = ', '.join(with_payments.values_list('name', flat=True)[:10])
        modeladmin.message_user(
            request,
            _g('Archiving was cancelled: %(count)s selected student(s) have recorded payments '
               '(%(names)s). Archiving would delete those payments and reverse the treasury income.')
            % {'count': with_payments.count(), 'names': names},
            messages.ERROR,
        )
        return None

    if request.POST.get('confirm_archive') != 'yes':
        context = {
            **modeladmin.admin_site.each_context(request),
            'title': _g('Archive students'),
            'opts': modeladmin.model._meta,
            'queryset': queryset,
            'count': queryset.count(),
            'action_checkbox_name': admin_helpers.ACTION_CHECKBOX_NAME,
            'default_reason': 'أرشفة من لوحة الإدارة',
        }
        return TemplateResponse(request, 'admin/students/student/archive_confirmation.html', context)

    reason = (request.POST.get('archive_reason') or '').strip() or 'أرشفة من لوحة الإدارة'
    archived_count = 0
    # Archived values are stored in Arabic, like the rest of the school records.
    with transaction.atomic(), translation.override('ar'):
        for student in queryset.select_related('academic_year', 'grade_level__education_level'):
            ArchiveStudent.objects.create(
                archive_name=student.name,
                archive_national_number=student.national_number or '',
                archive_passport_number=getattr(student, 'passport_number', '') or '',
                archive_student_type=student.get_student_type_display() if hasattr(student, 'get_student_type_display') else '',
                archive_nationality=getattr(student, 'nationality', '') or '',
                archive_religion=student.get_religion_display() if hasattr(student, 'get_religion_display') else '',
                archive_age=student.age or 0,
                archive_gender=student.gender,
                archive_date_of_birth=student.date_of_birth,

                archive_academic_year=str(student.academic_year) if student.academic_year else "غير محدد",
                archive_grade_level=student.grade_name if hasattr(student, 'grade_name') else "غير محدد",
                archive_education_level=student.education_level_name if hasattr(student, 'education_level_name') else "غير محدد",
                archive_enrollment_status=student.get_enrollment_status_display() if hasattr(student, 'get_enrollment_status_display') else '',
                archive_transferred_from_school=getattr(student, 'transferred_from_school', '') or '',
                archive_transferred_to_school=getattr(student, 'transferred_to_school', '') or '',

                archive_is_integration_student=getattr(student, 'is_integration_student', False),
                archive_disability_type=getattr(student, 'disability_type', '') or '',
                archive_subject_exemptions=student.get_subject_exemptions_display() if hasattr(student, 'get_subject_exemptions_display') else '',

                archive_total_payments=student.total_payments or 0,
                archive_total_fees=student.total_fees or 0,
                archive_total_owed=student.total_owed or 0,

                archive_parent_name=student.parent_name or '',
                archive_parent_phone=student.parent_phone or '',
                archive_father_job=getattr(student, 'father_job', '') or '',
                archive_educational_guardian=student.get_educational_guardian_display() if hasattr(student, 'get_educational_guardian_display') else '',
                archive_educational_guardian_name=getattr(student, 'educational_guardian_name', '') or '',
                archive_is_staff_child=getattr(student, 'is_staff_child', False),
                archive_staff_parent_name=getattr(student, 'staff_parent_name', '') or '',
                archive_staff_parent_job=getattr(student, 'staff_parent_job', '') or '',

                archived_reason=reason,
                archived_by=request.user if request.user.is_authenticated else None,
            )
            archived_count += 1
        queryset.delete()

    modeladmin.message_user(
        request,
        _g('%(count)s student(s) archived and removed from the active list.') % {'count': archived_count},
        messages.SUCCESS,
    )


archive_selected_students.short_description = _("Archive selected students")

# ===================================
# Mixin للاستيراد والتصدير
# ===================================


class StudentImportExportMixin:
    """Mixin لإضافة وظائف الاستيراد والتصدير للطلاب"""

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('export/', self.admin_site.admin_view(self.export_students), name='students_student_export'),
            path('import/', self.admin_site.admin_view(self.import_students_view), name='students_student_import'),
            path('import/process/', self.admin_site.admin_view(self.process_import), name='students_student_import_process'),
            path('export/template/', self.admin_site.admin_view(self.download_template), name='students_student_export_template'),
            path('export/reference/', self.admin_site.admin_view(self.download_reference_data), name='students_student_export_reference'),
        ]
        return custom_urls + urls

    def get_import_headers(self):
        return [
            'الاسم*',
            'نوع الطالب',
            'الرقم القومي',
            'رقم جواز السفر',
            'الجنسية',
            'الديانة',
            'العمر',
            'النوع',
            'تاريخ الميلاد',
            'رقم الهاتف',
            'العنوان',
            'العام الدراسي',
            'المرحلة التعليمية',
            'الصف الدراسي',
            'حالة القيد',
            'محول من مدرسة',
            'محول إلى مدرسة',
            'طالب دمج',
            'نوع الإعاقة',
            'إعفاء من العربي',
            'إعفاء من الإنجليزي',
            'إعفاء من الفرنسي',
            'إعفاءات أخرى',
            'من أبناء العاملين',
            'اسم الموظف',
            'وظيفة الموظف',
            'اسم ولي الأمر',
            'هاتف ولي الأمر',
            'بريد ولي الأمر',
            'وظيفة الأب',
            'صاحب الولاية التعليمية',
            'اسم صاحب الولاية التعليمية',
            'هاتف صاحب الولاية التعليمية',
            'إجمالي المصروفات',
            'إجمالي المدفوعات',
        ]

    def get_export_headers(self):
        return [
            'الاسم*',
            'نوع الطالب',
            'الرقم القومي',
            'رقم جواز السفر',
            'الجنسية',
            'الديانة',
            'العمر',
            'النوع',
            'تاريخ الميلاد',
            'رقم الهاتف',
            'العنوان',
            'العام الدراسي',
            'المرحلة التعليمية',
            'الصف الدراسي',
            'حالة القيد',
            'محول من مدرسة',
            'محول إلى مدرسة',
            'طالب دمج',
            'نوع الإعاقة',
            'إعفاء من العربي',
            'إعفاء من الإنجليزي',
            'إعفاء من الفرنسي',
            'إعفاءات أخرى',
            'من أبناء العاملين',
            'اسم الموظف',
            'وظيفة الموظف',
            'اسم ولي الأمر',
            'هاتف ولي الأمر',
            'بريد ولي الأمر',
            'وظيفة الأب',
            'صاحب الولاية التعليمية',
            'اسم صاحب الولاية التعليمية',
            'هاتف صاحب الولاية التعليمية',
            'إجمالي المصروفات',
            'إجمالي المدفوعات',
            'المستحقات',
            'تاريخ الإنشاء',
            'الحالة',
        ]

    def student_to_export_row(self, student):
        return [
            student.name,
            student.get_student_type_display() if hasattr(student, 'get_student_type_display') else '',
            student.national_number or '',
            getattr(student, 'passport_number', '') or '',
            getattr(student, 'nationality', '') or '',
            student.get_religion_display() if hasattr(student, 'get_religion_display') else '',
            student.age or '',
            student.gender if student.gender else '',
            student.date_of_birth.strftime('%Y-%m-%d') if student.date_of_birth else '',
            student.phone_number or '',
            student.address or '',
            student.academic_year.name if student.academic_year else '',
            student.grade_level.education_level.name if (student.grade_level and getattr(student.grade_level, 'education_level', None)) else '',
            student.grade_level.name if student.grade_level else '',
            student.get_enrollment_status_display() if hasattr(student, 'get_enrollment_status_display') else '',
            getattr(student, 'transferred_from_school', '') or '',
            getattr(student, 'transferred_to_school', '') or '',
            'نعم' if getattr(student, 'is_integration_student', False) else 'لا',
            getattr(student, 'disability_type', '') or '',
            'نعم' if getattr(student, 'exempt_from_arabic', False) else 'لا',
            'نعم' if getattr(student, 'exempt_from_english', False) else 'لا',
            'نعم' if getattr(student, 'exempt_from_french', False) else 'لا',
            getattr(student, 'other_subject_exemptions', '') or '',
            'نعم' if getattr(student, 'is_staff_child', False) else 'لا',
            getattr(student, 'staff_parent_name', '') or '',
            getattr(student, 'staff_parent_job', '') or '',
            student.parent_name or '',
            student.parent_phone or '',
            student.parent_email or '',
            getattr(student, 'father_job', '') or '',
            student.get_educational_guardian_display() if hasattr(student, 'get_educational_guardian_display') else '',
            getattr(student, 'educational_guardian_name', '') or '',
            getattr(student, 'educational_guardian_phone', '') or '',
            float(student.total_fees or 0),
            float(student.total_payments or 0),
            float(student.total_owed or 0),
            student.created_at.strftime('%Y-%m-%d %H:%M:%S') if student.created_at else '',
            'نشط' if student.is_active else 'غير نشط',
        ]

    @method_decorator(arabic_data)
    def export_students(self, request):
        export_format = request.GET.get('format', 'excel')
        grade_filter = request.GET.get('grade')

        queryset = Student.objects.filter(is_active=True).select_related(
            'academic_year',
            'grade_level__education_level'
        )

        if grade_filter:
            queryset = queryset.filter(grade_level_id=grade_filter)

        if export_format == 'csv':
            return self._export_csv(queryset)
        if export_format == 'excel':
            return self._export_excel(queryset)
        if export_format == 'json':
            return self._export_json(queryset)

        messages.error(request, _g('Unsupported export format.'))
        return redirect('admin:students_student_changelist')

    def _export_csv(self, queryset):
        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="students_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv"'
        response.write('\ufeff')

        writer = csv.writer(response)
        writer.writerow(self.get_export_headers())

        for student in queryset:
            writer.writerow(self.student_to_export_row(student))

        return response

    def _export_excel(self, queryset):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "بيانات الطلاب"
        ws.sheet_view.rightToLeft = True

        headers = self.get_export_headers()

        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = openpyxl.styles.Font(bold=True, color="FFFFFF")
            cell.fill = openpyxl.styles.PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            cell.alignment = openpyxl.styles.Alignment(horizontal="center", vertical="center", wrap_text=True)

        for row_num, student in enumerate(queryset, 2):
            row_values = self.student_to_export_row(student)
            for col, value in enumerate(row_values, 1):
                cell = ws.cell(row=row_num, column=col, value=value)
                if col in [34, 35, 36]:
                    cell.number_format = '#,##0.00'

        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = f'A1:{ws.cell(row=1, column=len(headers)).coordinate}'

        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except Exception:
                    pass
            ws.column_dimensions[column_letter].width = min(max_length + 2, 45)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="students_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx"'
        return response

    def _export_json(self, queryset):
        data = []
        for student in queryset:
            data.append({
                'name': student.name,
                'student_type': getattr(student, 'student_type', ''),
                'national_number': student.national_number,
                'passport_number': getattr(student, 'passport_number', ''),
                'nationality': getattr(student, 'nationality', ''),
                'religion': getattr(student, 'religion', ''),
                'age': student.age,
                'gender': student.gender,
                'date_of_birth': student.date_of_birth.isoformat() if student.date_of_birth else None,
                'phone_number': student.phone_number,
                'address': student.address,
                'academic_year': student.academic_year.name if student.academic_year else None,
                'education_level': student.grade_level.education_level.name if (student.grade_level and getattr(student.grade_level, 'education_level', None)) else None,
                'grade_level': student.grade_level.name if student.grade_level else None,
                'enrollment_status': getattr(student, 'enrollment_status', ''),
                'transferred_from_school': getattr(student, 'transferred_from_school', ''),
                'transferred_to_school': getattr(student, 'transferred_to_school', ''),
                'is_integration_student': getattr(student, 'is_integration_student', False),
                'disability_type': getattr(student, 'disability_type', ''),
                'subject_exemptions': student.get_subject_exemptions_display() if hasattr(student, 'get_subject_exemptions_display') else '',
                'is_staff_child': getattr(student, 'is_staff_child', False),
                'parent_name': student.parent_name,
                'parent_phone': student.parent_phone,
                'parent_email': student.parent_email,
                'father_job': getattr(student, 'father_job', ''),
                'total_fees': float(student.total_fees or 0),
                'total_payments': float(student.total_payments or 0),
                'total_owed': float(student.total_owed or 0),
                'created_at': student.created_at.isoformat() if student.created_at else None,
                'is_active': student.is_active,
            })

        response = JsonResponse({
            'students': data,
            'export_date': datetime.now().isoformat(),
            'total_count': len(data)
        }, json_dumps_params={'ensure_ascii': False, 'indent': 2})
        response['Content-Disposition'] = f'attachment; filename="students_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json"'
        return response

    @method_decorator(arabic_data)
    def download_template(self, request):
        from openpyxl.worksheet.datavalidation import DataValidation
        from openpyxl.workbook.defined_name import DefinedName
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()

        def sanitize_range_name(value):
            value = str(value or '').strip()
            if not value:
                return 'EMPTY'
            value = value.replace(' ', '_').replace('-', '_').replace('/', '_').replace('\\', '_')
            value = value.replace('(', '_').replace(')', '_').replace('.', '_').replace(',', '_')
            value = value.replace('،', '_').replace(':', '_')
            while '__' in value:
                value = value.replace('__', '_')
            if value and value[0].isdigit():
                value = f'LVL_{value}'
            return value

        header_fill = openpyxl.styles.PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = openpyxl.styles.Font(bold=True, color="FFFFFF")
        center_alignment = openpyxl.styles.Alignment(horizontal="center", vertical="center", wrap_text=True)

        academic_years = list(
            SettingsAcademicYear.objects.filter(is_active=True).order_by('-start_date', '-id')
        )

        grade_levels = list(
            GradeLevel.objects.filter(is_active=True)
            .select_related('education_level')
            .order_by('education_level__order', 'order', 'name')
        )

        education_levels = []
        education_level_map = {}
        seen_education_levels = set()

        for grade_level in grade_levels:
            education_name = grade_level.education_level.name if getattr(grade_level, 'education_level', None) else ''
            if not education_name:
                continue

            if education_name not in seen_education_levels:
                seen_education_levels.add(education_name)
                education_levels.append(education_name)

            education_level_map.setdefault(education_name, [])
            education_level_map[education_name].append(grade_level.name)

        ws = wb.active
        ws.title = "قالب الاستيراد"
        ws.sheet_view.rightToLeft = True

        headers = self.get_import_headers()

        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_alignment

        sample_rows = [
            [
                'أحمد محمد علي',
                'طالب عادي',
                '30012010012345',
                '',
                'مصري',
                'مسلم',
                '14',
                'M',
                '2010-01-01',
                '01234567890',
                'القاهرة',
                academic_years[0].name if academic_years else '',
                education_levels[0] if education_levels else '',
                education_level_map.get(education_levels[0], [''])[0] if education_levels else '',
                'مستجد',
                '',
                '',
                'لا',
                '',
                'لا',
                'لا',
                'لا',
                '',
                'لا',
                '',
                '',
                'محمد علي أحمد',
                '01098765432',
                'parent@email.com',
                'محاسب',
                'الأب',
                '',
                '',
                '15000',
                '5000',
            ]
        ]

        for row_num, row_data in enumerate(sample_rows, 2):
            for col, value in enumerate(row_data, 1):
                cell = ws.cell(row=row_num, column=col, value=value)
                cell.alignment = center_alignment

        instructions = [
            "تعليمات سريعة:",
            "1. استخدم نفس أسماء الأعمدة بدون تغيير.",
            "2. استخدم القوائم المنسدلة لاختيار العام الدراسي والمرحلة التعليمية والصف الدراسي.",
            "3. قائمة الصف الدراسي تعتمد على المرحلة التعليمية المختارة في نفس الصف.",
            "4. الاسم هو الحقل الإجباري الوحيد.",
            "5. الرقم القومي أو جواز السفر يجب ألا يكون مكرراً إذا تم إدخاله.",
            "6. النوع يقبل: M / F أو ذكر / أنثى.",
            "7. تاريخ الميلاد يفضل بصيغة YYYY-MM-DD.",
        ]

        start_row = len(sample_rows) + 4
        for index, instruction in enumerate(instructions):
            cell = ws.cell(row=start_row + index, column=1, value=instruction)
            if index == 0:
                cell.font = openpyxl.styles.Font(bold=True, color="D32F2F")
            else:
                cell.font = openpyxl.styles.Font(color="666666")

        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = f'A1:{ws.cell(row=1, column=len(headers)).coordinate}'

        ws_years = wb.create_sheet(title="الاعوام الدراسية")
        ws_years.sheet_view.rightToLeft = True

        for col, header in enumerate(['م', 'العام الدراسي', 'نشط؟'], 1):
            cell = ws_years.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_alignment

        for row_num, academic_year in enumerate(academic_years, 2):
            ws_years.cell(row=row_num, column=1, value=row_num - 1)
            ws_years.cell(row=row_num, column=2, value=getattr(academic_year, 'name', str(academic_year)))
            ws_years.cell(row=row_num, column=3, value='نعم' if getattr(academic_year, 'is_active', False) else 'لا')

        ws_years.freeze_panes = 'A2'
        ws_years.auto_filter.ref = f'A1:C{max(ws_years.max_row, 2)}'

        ws_grades = wb.create_sheet(title="المراحل والصفوف")
        ws_grades.sheet_view.rightToLeft = True

        for col, header in enumerate(['م', 'المرحلة التعليمية', 'اسم النطاق', 'الصف الدراسي', 'نشط؟'], 1):
            cell = ws_grades.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_alignment

        grade_row = 2
        for education_name, grades in education_level_map.items():
            range_name = sanitize_range_name(education_name)
            for grade_name in grades:
                ws_grades.cell(row=grade_row, column=1, value=grade_row - 1)
                ws_grades.cell(row=grade_row, column=2, value=education_name)
                ws_grades.cell(row=grade_row, column=3, value=range_name)
                ws_grades.cell(row=grade_row, column=4, value=grade_name)
                ws_grades.cell(row=grade_row, column=5, value='نعم')
                grade_row += 1

        ws_grades.freeze_panes = 'A2'
        ws_grades.auto_filter.ref = f'A1:E{max(ws_grades.max_row, 2)}'

        ws_choices = wb.create_sheet(title="قيم مسموح بها")
        ws_choices.sheet_view.rightToLeft = True

        for col, header in enumerate(['نوع البيان', 'القيمة المعروضة', 'القيمة الداخلية'], 1):
            cell = ws_choices.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_alignment

        row_num = 2

        for value, label in getattr(Student, 'STUDENT_TYPE_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='نوع الطالب')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'RELIGION_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='الديانة')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'ENROLLMENT_STATUS_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='حالة القيد')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'EDUCATIONAL_GUARDIAN_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='صاحب الولاية التعليمية')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        extra_values = [
            ('النوع', 'M', 'M'),
            ('النوع', 'F', 'F'),
            ('النوع', 'ذكر', 'M'),
            ('النوع', 'أنثى', 'F'),
            ('القيم المنطقية', 'نعم', 'True'),
            ('القيم المنطقية', 'لا', 'False'),
            ('القيم المنطقية', '1', 'True'),
            ('القيم المنطقية', '0', 'False'),
        ]

        for item_type, display_value, internal_value in extra_values:
            ws_choices.cell(row=row_num, column=1, value=item_type)
            ws_choices.cell(row=row_num, column=2, value=display_value)
            ws_choices.cell(row=row_num, column=3, value=internal_value)
            row_num += 1

        ws_choices.freeze_panes = 'A2'
        ws_choices.auto_filter.ref = f'A1:C{max(ws_choices.max_row, 2)}'

        ws_lists = wb.create_sheet(title="_lists")
        ws_lists.sheet_view.rightToLeft = True

        student_type_labels = [str(label) for value, label in getattr(Student, 'STUDENT_TYPE_CHOICES', [])]
        religion_labels = [str(label) for value, label in getattr(Student, 'RELIGION_CHOICES', [])]
        enrollment_labels = [str(label) for value, label in getattr(Student, 'ENROLLMENT_STATUS_CHOICES', [])]
        guardian_labels = [str(label) for value, label in getattr(Student, 'EDUCATIONAL_GUARDIAN_CHOICES', [])]
        gender_values = ['M', 'F', 'ذكر', 'أنثى']
        yes_no_values = ['نعم', 'لا', '1', '0']

        for idx, value in enumerate(student_type_labels, 1):
            ws_lists.cell(row=idx, column=1, value=value)
        for idx, value in enumerate(religion_labels, 1):
            ws_lists.cell(row=idx, column=2, value=value)
        for idx, value in enumerate(enrollment_labels, 1):
            ws_lists.cell(row=idx, column=3, value=value)
        for idx, value in enumerate(guardian_labels, 1):
            ws_lists.cell(row=idx, column=4, value=value)
        for idx, value in enumerate(gender_values, 1):
            ws_lists.cell(row=idx, column=5, value=value)
        for idx, value in enumerate(yes_no_values, 1):
            ws_lists.cell(row=idx, column=6, value=value)
        for idx, academic_year in enumerate(academic_years, 1):
            ws_lists.cell(row=idx, column=7, value=getattr(academic_year, 'name', str(academic_year)))
        for idx, value in enumerate(education_levels, 1):
            ws_lists.cell(row=idx, column=8, value=value)

        from openpyxl.workbook.defined_name import DefinedName
        max_grade_list_len = 1
        dependent_start_col = 9

        for offset, education_name in enumerate(education_levels):
            col_num = dependent_start_col + offset
            col_letter = get_column_letter(col_num)
            range_name = sanitize_range_name(education_name)

            ws_lists.cell(row=1, column=col_num, value=education_name)
            grade_names = education_level_map.get(education_name, [])
            max_grade_list_len = max(max_grade_list_len, len(grade_names))

            for grade_idx, grade_name in enumerate(grade_names, 2):
                ws_lists.cell(row=grade_idx, column=col_num, value=grade_name)

            end_row = max(len(grade_names) + 1, 2)
            wb.defined_names.add(
                DefinedName(
                    range_name,
                    attr_text=f"'_lists'!${col_letter}$2:${col_letter}${end_row}"
                )
            )

        wb.defined_names.add(DefinedName('student_type_choices', attr_text=f"'_lists'!$A$1:$A${max(len(student_type_labels), 1)}"))
        wb.defined_names.add(DefinedName('religion_choices', attr_text=f"'_lists'!$B$1:$B${max(len(religion_labels), 1)}"))
        wb.defined_names.add(DefinedName('enrollment_choices', attr_text=f"'_lists'!$C$1:$C${max(len(enrollment_labels), 1)}"))
        wb.defined_names.add(DefinedName('guardian_choices', attr_text=f"'_lists'!$D$1:$D${max(len(guardian_labels), 1)}"))
        wb.defined_names.add(DefinedName('gender_choices', attr_text=f"'_lists'!$E$1:$E${max(len(gender_values), 1)}"))
        wb.defined_names.add(DefinedName('boolean_choices', attr_text=f"'_lists'!$F$1:$F${max(len(yes_no_values), 1)}"))
        wb.defined_names.add(DefinedName('academic_year_choices', attr_text=f"'_lists'!$G$1:$G${max(len(academic_years), 1)}"))
        wb.defined_names.add(DefinedName('education_level_choices', attr_text=f"'_lists'!$H$1:$H${max(len(education_levels), 1)}"))

        ws_lists.sheet_state = 'hidden'

        max_rows = 5000

        dv_student_type = DataValidation(type="list", formula1="=student_type_choices", allow_blank=True)
        ws.add_data_validation(dv_student_type)
        dv_student_type.add(f'B2:B{max_rows}')

        dv_religion = DataValidation(type="list", formula1="=religion_choices", allow_blank=True)
        ws.add_data_validation(dv_religion)
        dv_religion.add(f'F2:F{max_rows}')

        dv_gender = DataValidation(type="list", formula1="=gender_choices", allow_blank=True)
        ws.add_data_validation(dv_gender)
        dv_gender.add(f'H2:H{max_rows}')

        dv_academic_year = DataValidation(type="list", formula1="=academic_year_choices", allow_blank=True)
        ws.add_data_validation(dv_academic_year)
        dv_academic_year.add(f'L2:L{max_rows}')

        dv_education_level = DataValidation(type="list", formula1="=education_level_choices", allow_blank=True)
        ws.add_data_validation(dv_education_level)
        dv_education_level.add(f'M2:M{max_rows}')

        for row in range(2, max_rows + 1):
            dv_grade_level = DataValidation(
                type="list",
                formula1=f'=INDIRECT(SUBSTITUTE($M{row}," ","_"))',
                allow_blank=True
            )
            ws.add_data_validation(dv_grade_level)
            dv_grade_level.add(f'N{row}')

        dv_enrollment = DataValidation(type="list", formula1="=enrollment_choices", allow_blank=True)
        ws.add_data_validation(dv_enrollment)
        dv_enrollment.add(f'O2:O{max_rows}')

        dv_boolean = DataValidation(type="list", formula1="=boolean_choices", allow_blank=True)
        ws.add_data_validation(dv_boolean)
        for col in ['R', 'T', 'U', 'V', 'X']:
            dv_boolean.add(f'{col}2:{col}{max_rows}')

        dv_guardian = DataValidation(type="list", formula1="=guardian_choices", allow_blank=True)
        ws.add_data_validation(dv_guardian)
        dv_guardian.add(f'AE2:AE{max_rows}')

        for sheet in wb.worksheets:
            for column in sheet.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        value_length = len(str(cell.value)) if cell.value else 0
                        if value_length > max_length:
                            max_length = value_length
                    except Exception:
                        pass
                sheet.column_dimensions[column_letter].width = min(max_length + 4, 40)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="student_import_template.xlsx"'
        return response

    @method_decorator(arabic_data)
    def download_reference_data(self, request):
        wb = openpyxl.Workbook()

        header_fill = openpyxl.styles.PatternFill(
            start_color="1F4E79",
            end_color="1F4E79",
            fill_type="solid"
        )
        header_font = openpyxl.styles.Font(bold=True, color="FFFFFF")
        center_alignment = openpyxl.styles.Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )

        def style_header(ws, headers):
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_alignment

        def autosize(ws, max_width=40):
            for column in ws.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        value_length = len(str(cell.value)) if cell.value else 0
                        if value_length > max_length:
                            max_length = value_length
                    except Exception:
                        pass
                ws.column_dimensions[column_letter].width = min(max_length + 4, max_width)

        ws_info = wb.active
        ws_info.title = "شرح الاستخدام"
        ws_info.sheet_view.rightToLeft = True

        info_rows = [
            ["ملف القيم المرجعية لاستيراد الطلاب"],
            ["هذا الملف يساعدك على معرفة القيم الصحيحة التي يجب استخدامها داخل ملف استيراد الطلاب."],
            ["استخدم نفس أسماء الأعوام الدراسية والمراحل التعليمية والصفوف كما هي مكتوبة هنا."],
            ["إذا كان اسم الصف موجوداً في أكثر من مرحلة، يجب كتابة المرحلة التعليمية أيضاً."],
            ["يمكنك تحميل القالب الذكي واختيار القيم من القوائم المنسدلة لتقليل الأخطاء."],
            ["الشيتات الموجودة في هذا الملف:"],
            ["1. الاعوام الدراسية: كل الأعوام الدراسية النشطة."],
            ["2. المراحل والصفوف: كل الصفوف الدراسية النشطة مع المرحلة التعليمية التابعة لها."],
            ["3. قيم مسموح بها: القيم المعتمدة لبعض الحقول مثل نوع الطالب والديانة وحالة القيد."],
        ]

        for row_num, row_data in enumerate(info_rows, 1):
            cell = ws_info.cell(row=row_num, column=1, value=row_data[0])
            if row_num == 1:
                cell.font = openpyxl.styles.Font(bold=True, size=14, color="1F1F1F")
            else:
                cell.font = openpyxl.styles.Font(size=12, color="444444")

        ws_info.column_dimensions["A"].width = 100

        ws_years = wb.create_sheet(title="الاعوام الدراسية")
        ws_years.sheet_view.rightToLeft = True
        style_header(ws_years, ['م', 'العام الدراسي', 'نشط؟'])

        academic_years = SettingsAcademicYear.objects.all().order_by('-start_date', '-id')
        for row_num, academic_year in enumerate(academic_years, 2):
            ws_years.cell(row=row_num, column=1, value=row_num - 1)
            ws_years.cell(row=row_num, column=2, value=getattr(academic_year, 'name', str(academic_year)))
            ws_years.cell(row=row_num, column=3, value='نعم' if getattr(academic_year, 'is_active', False) else 'لا')

        ws_years.freeze_panes = 'A2'
        ws_years.auto_filter.ref = f'A1:C{max(ws_years.max_row, 2)}'
        autosize(ws_years)

        ws_grades = wb.create_sheet(title="المراحل والصفوف")
        ws_grades.sheet_view.rightToLeft = True
        style_header(ws_grades, ['م', 'المرحلة التعليمية', 'الصف الدراسي', 'نشط؟'])

        grade_levels = GradeLevel.objects.select_related('education_level').all().order_by(
            'education_level__order',
            'order',
            'name'
        )

        for row_num, grade_level in enumerate(grade_levels, 2):
            ws_grades.cell(row=row_num, column=1, value=row_num - 1)
            ws_grades.cell(
                row=row_num,
                column=2,
                value=grade_level.education_level.name if getattr(grade_level, 'education_level', None) else ''
            )
            ws_grades.cell(row=row_num, column=3, value=grade_level.name)
            ws_grades.cell(
                row=row_num,
                column=4,
                value='نعم' if getattr(grade_level, 'is_active', False) else 'لا'
            )

        ws_grades.freeze_panes = 'A2'
        ws_grades.auto_filter.ref = f'A1:D{max(ws_grades.max_row, 2)}'
        autosize(ws_grades)

        ws_choices = wb.create_sheet(title="قيم مسموح بها")
        ws_choices.sheet_view.rightToLeft = True
        style_header(ws_choices, ['نوع البيان', 'القيمة المعروضة', 'القيمة الداخلية'])

        row_num = 2

        for value, label in getattr(Student, 'STUDENT_TYPE_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='نوع الطالب')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'RELIGION_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='الديانة')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'ENROLLMENT_STATUS_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='حالة القيد')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        for value, label in getattr(Student, 'EDUCATIONAL_GUARDIAN_CHOICES', []):
            ws_choices.cell(row=row_num, column=1, value='صاحب الولاية التعليمية')
            ws_choices.cell(row=row_num, column=2, value=str(label))
            ws_choices.cell(row=row_num, column=3, value=str(value))
            row_num += 1

        extra_values = [
            ('النوع', 'M', 'M'),
            ('النوع', 'F', 'F'),
            ('النوع', 'ذكر', 'M'),
            ('النوع', 'أنثى', 'F'),
            ('القيم المنطقية', 'نعم', 'True'),
            ('القيم المنطقية', 'لا', 'False'),
            ('القيم المنطقية', '1', 'True'),
            ('القيم المنطقية', '0', 'False'),
        ]

        for item_type, display_value, internal_value in extra_values:
            ws_choices.cell(row=row_num, column=1, value=item_type)
            ws_choices.cell(row=row_num, column=2, value=display_value)
            ws_choices.cell(row=row_num, column=3, value=internal_value)
            row_num += 1

        ws_choices.freeze_panes = 'A2'
        ws_choices.auto_filter.ref = f'A1:C{max(ws_choices.max_row, 2)}'
        autosize(ws_choices)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="student_import_reference_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx"'
        return response

    def import_students_view(self, request):
        grade_levels = GradeLevel.objects.filter(is_active=True).select_related('education_level').order_by(
            'education_level__order', 'order'
        )
        academic_years = SettingsAcademicYear.objects.filter(is_active=True).order_by('-start_date')

        context = {
            **self.admin_site.each_context(request),
            'title': _g('Import students'),
            'columns': self.get_import_headers(),
            'grade_levels': grade_levels,
            'academic_years': academic_years,
            'opts': Student._meta,
        }
        return render(request, 'admin/students/student/import_students.html', context)

    def process_import(self, request):
        if request.method != 'POST':
            return redirect('admin:students_student_import')

        file = request.FILES.get('import_file')
        if not file:
            messages.error(request, _g('Please choose a file to import.'))
            return redirect('admin:students_student_import')

        try:
            if file.name.endswith('.xlsx'):
                success_count, errors = self._process_excel_import(file, request)
            elif file.name.endswith('.csv'):
                success_count, errors = self._process_csv_import(file, request)
            else:
                messages.error(request, _g('Unsupported file type. Please upload an Excel (.xlsx) or CSV file.'))
                return redirect('admin:students_student_import')

            if success_count > 0:
                messages.success(request, _g('%(count)s student(s) imported successfully.') % {'count': success_count})

            if errors:
                error_msg = _g('%(count)s row(s) could not be imported:') % {'count': len(errors)} + '\n' + '\n'.join(errors[:8])
                if len(errors) > 8:
                    error_msg += '\n' + _g('… and %(count)s more.') % {'count': len(errors) - 8}
                messages.warning(request, error_msg)

        except Exception as e:
            messages.error(request, _g('The file could not be processed: %(error)s') % {'error': e})

        return redirect('admin:students_student_changelist')

    def _process_excel_import(self, file, request):
        wb = openpyxl.load_workbook(file)
        ws = wb.active
        success_count = 0
        errors = []
        headers = [cell.value for cell in ws[1]]

        with transaction.atomic():
            for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
                if not any(row):
                    continue

                try:
                    student_data = dict(zip(headers, row))
                    student = self._create_student_from_data(student_data, row_num)
                    if student:
                        success_count += 1
                except ValidationError as e:
                    errors.append(_g('Row %(row)s: %(error)s') % {'row': row_num, 'error': ', '.join(e.messages)})
                except Exception as e:
                    errors.append(_g('Row %(row)s: %(error)s') % {'row': row_num, 'error': e})

        return success_count, errors

    def _process_csv_import(self, file, request):
        success_count = 0
        errors = []
        file_content = file.read().decode('utf-8-sig')
        csv_reader = csv.DictReader(io.StringIO(file_content))

        with transaction.atomic():
            for row_num, row in enumerate(csv_reader, 2):
                try:
                    student = self._create_student_from_data(row, row_num)
                    if student:
                        success_count += 1
                except ValidationError as e:
                    errors.append(_g('Row %(row)s: %(error)s') % {'row': row_num, 'error': ', '.join(e.messages)})
                except Exception as e:
                    errors.append(_g('Row %(row)s: %(error)s') % {'row': row_num, 'error': e})

        return success_count, errors

    def _create_student_from_data(self, data, row_num):
        name = get_text_value(data, 'الاسم*', 'الاسم', 'name')
        if not name:
            raise ValidationError(_g('Student name is required.'))

        national_number = get_text_value(data, 'الرقم القومي*', 'الرقم القومي', 'national_number')
        passport_number = get_text_value(data, 'رقم جواز السفر', 'passport_number')

        if national_number and Student.objects.filter(national_number=national_number).exists():
            raise ValidationError(_g('National ID %(value)s already exists.') % {'value': national_number})

        if passport_number and Student.objects.filter(passport_number=passport_number).exists():
            raise ValidationError(_g('Passport number %(value)s already exists.') % {'value': passport_number})

        age = get_text_value(data, 'العمر', 'age')
        try:
            age = int(age) if age else None
        except (ValueError, TypeError):
            age = None

        gender_raw = get_text_value(data, 'النوع', 'النوع (M/F)', 'gender').strip()
        gender_map = {
            'M': 'M',
            'F': 'F',
            'ذكر': 'M',
            'أنثى': 'F',
            'male': 'M',
            'female': 'F',
        }
        gender = gender_map.get(gender_raw, gender_map.get(gender_raw.upper(), ''))

        date_of_birth = parse_date_value(get_text_value(data, 'تاريخ الميلاد', 'تاريخ الميلاد (YYYY-MM-DD)', 'date_of_birth'))

        academic_year = None
        year_name = get_text_value(data, 'العام الدراسي', 'academic_year')
        if year_name:
            academic_year = SettingsAcademicYear.objects.filter(name__iexact=year_name, is_active=True).first()
            if not academic_year:
                academic_year = SettingsAcademicYear.objects.filter(name__icontains=year_name, is_active=True).first()

        grade_level = None
        education_level_name = get_text_value(data, 'المرحلة التعليمية', 'education_level')
        grade_name = get_text_value(data, 'الصف الدراسي', 'grade_level')

        if grade_name and education_level_name:
            matches = GradeLevel.objects.select_related('education_level').filter(
                name__iexact=grade_name,
                education_level__name__iexact=education_level_name,
                is_active=True
            )
            grade_level = matches.first()
            if not grade_level:
                matches = GradeLevel.objects.select_related('education_level').filter(
                    name__icontains=grade_name,
                    education_level__name__icontains=education_level_name,
                    is_active=True
                )
                grade_level = matches.first()

            if not grade_level:
                raise ValidationError(
                    _g('Grade "%(grade)s" was not found in education level "%(level)s".') % {'grade': grade_name, 'level': education_level_name}
                )

        elif grade_name:
            matches = GradeLevel.objects.select_related('education_level').filter(
                name__iexact=grade_name,
                is_active=True
            )

            if matches.count() == 1:
                grade_level = matches.first()
            elif matches.count() > 1:
                raise ValidationError(
                    _g('Grade "%(grade)s" exists in more than one education level; please fill in the education level column.') % {'grade': grade_name}
                )
            else:
                matches = GradeLevel.objects.select_related('education_level').filter(
                    name__icontains=grade_name,
                    is_active=True
                )
                if matches.count() == 1:
                    grade_level = matches.first()
                elif matches.count() > 1:
                    raise ValidationError(
                        _g('Grade "%(grade)s" is ambiguous; please fill in the education level column.') % {'grade': grade_name}
                    )

        student_type = get_choice_value(
            get_text_value(data, 'نوع الطالب', 'student_type'),
            Student.STUDENT_TYPE_CHOICES,
            default='REGULAR'
        )

        religion = get_choice_value(
            get_text_value(data, 'الديانة', 'religion'),
            Student.RELIGION_CHOICES,
            default=''
        )

        enrollment_status = get_choice_value(
            get_text_value(data, 'حالة القيد', 'enrollment_status'),
            Student.ENROLLMENT_STATUS_CHOICES,
            default='NEW'
        )

        educational_guardian = get_choice_value(
            get_text_value(data, 'صاحب الولاية التعليمية', 'educational_guardian'),
            Student.EDUCATIONAL_GUARDIAN_CHOICES,
            default='FATHER'
        )

        student = Student.objects.create(
            name=name,
            student_type=student_type,
            national_number=national_number or None,
            passport_number=passport_number or None,
            nationality=get_text_value(data, 'الجنسية', 'nationality'),
            religion=religion,
            age=age,
            gender=gender,
            date_of_birth=date_of_birth,
            phone_number=get_text_value(data, 'رقم الهاتف', 'phone_number'),
            address=get_text_value(data, 'العنوان', 'address'),
            grade_level=grade_level,
            academic_year=academic_year,
            enrollment_status=enrollment_status,
            transferred_from_school=get_text_value(data, 'محول من مدرسة', 'transferred_from_school'),
            transferred_to_school=get_text_value(data, 'محول إلى مدرسة', 'transferred_to_school'),
            is_integration_student=get_bool_value(data, 'طالب دمج', 'is_integration_student'),
            disability_type=get_text_value(data, 'نوع الإعاقة', 'disability_type'),
            exempt_from_arabic=get_bool_value(data, 'إعفاء من العربي', 'exempt_from_arabic'),
            exempt_from_english=get_bool_value(data, 'إعفاء من الإنجليزي', 'exempt_from_english'),
            exempt_from_french=get_bool_value(data, 'إعفاء من الفرنسي', 'exempt_from_french'),
            other_subject_exemptions=get_text_value(data, 'إعفاءات أخرى', 'other_subject_exemptions'),
            is_staff_child=get_bool_value(data, 'من أبناء العاملين', 'is_staff_child'),
            staff_parent_name=get_text_value(data, 'اسم الموظف', 'staff_parent_name'),
            staff_parent_job=get_text_value(data, 'وظيفة الموظف', 'staff_parent_job'),
            parent_name=get_text_value(data, 'اسم ولي الأمر', 'parent_name'),
            parent_phone=get_text_value(data, 'هاتف ولي الأمر', 'parent_phone'),
            parent_email=get_text_value(data, 'بريد ولي الأمر', 'parent_email'),
            father_job=get_text_value(data, 'وظيفة الأب', 'father_job'),
            educational_guardian=educational_guardian,
            educational_guardian_name=get_text_value(data, 'اسم صاحب الولاية التعليمية', 'educational_guardian_name'),
            educational_guardian_phone=get_text_value(data, 'هاتف صاحب الولاية التعليمية', 'educational_guardian_phone'),
            total_fees=parse_decimal_value(get_text_value(data, 'إجمالي المصروفات', 'total_fees')),
            total_payments=parse_decimal_value(get_text_value(data, 'إجمالي المدفوعات', 'total_payments')),
            is_active=True,
        )

        return student

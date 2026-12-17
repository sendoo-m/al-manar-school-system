from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase

from core.tests.factories import make_academic_year, make_student
from students.models import (
    calculate_age_from_birth_date,
    extract_birth_date_from_national_id,
    extract_gender_from_national_id,
    validate_egyptian_national_id,
)

MALE_ID = '31501010100011'    # 2015-01-01، الرقم 13 فردي → ذكر
FEMALE_ID = '30812250100021'  # 2008-12-25، الرقم 13 زوجي → أنثى


class NationalIdHelpersTests(TestCase):
    def test_birth_date_extracted_for_both_centuries(self):
        self.assertEqual(extract_birth_date_from_national_id(MALE_ID), date(2015, 1, 1))
        self.assertEqual(extract_birth_date_from_national_id('29001150100012'), date(1990, 1, 15))

    def test_invalid_ids_return_none(self):
        self.assertIsNone(extract_birth_date_from_national_id('123'))
        self.assertIsNone(extract_birth_date_from_national_id('41501010100011'))  # قرن غير صالح
        self.assertIsNone(extract_birth_date_from_national_id('31513450100011'))  # شهر 13

    def test_gender(self):
        self.assertEqual(extract_gender_from_national_id(MALE_ID), 'M')
        self.assertEqual(extract_gender_from_national_id(FEMALE_ID), 'F')
        self.assertEqual(extract_gender_from_national_id('12'), '')

    def test_age(self):
        today = date.today()
        self.assertEqual(calculate_age_from_birth_date(date(today.year - 10, 1, 1)), 10)
        self.assertIsNone(calculate_age_from_birth_date(None))

    def test_validation(self):
        self.assertTrue(validate_egyptian_national_id(MALE_ID)[0])
        self.assertFalse(validate_egyptian_national_id('3150101010001A')[0])
        self.assertFalse(validate_egyptian_national_id('315010101')[0])


class StudentModelTests(TestCase):
    def test_save_extracts_birth_date_gender_and_age(self):
        student = make_student(national_number=MALE_ID)
        self.assertEqual(student.date_of_birth, date(2015, 1, 1))
        self.assertEqual(student.gender, 'M')
        self.assertEqual(student.age, calculate_age_from_birth_date(date(2015, 1, 1)))

    def test_female_student(self):
        student = make_student(national_number=FEMALE_ID)
        self.assertEqual(student.gender, 'F')
        self.assertEqual(student.date_of_birth, date(2008, 12, 25))

    def test_clean_rejects_invalid_national_id(self):
        student = make_student()
        student.national_number = '99999999999999'
        with self.assertRaises(ValidationError):
            student.clean()

    def test_current_academic_year_assigned_automatically(self):
        make_academic_year(is_current=False)
        current = make_academic_year(is_current=True)
        student = make_student()
        self.assertEqual(student.academic_year, current)

    def test_only_one_current_academic_year(self):
        first = make_academic_year(is_current=True)
        second = make_academic_year(is_current=True)
        first.refresh_from_db()
        self.assertFalse(first.is_current)
        self.assertTrue(second.is_current)

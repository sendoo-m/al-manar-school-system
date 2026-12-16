import json
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from books_inventory.models import (
    BookDistributionItem,
    BookReceiptItem,
    StockReceipt,
    StudentDistribution,
)
from core.tests.factories import make_book, make_student, make_superuser, make_supplier


def stock(book):
    book.refresh_from_db()
    return book.total_stock, book.distributed_count, book.damaged_count, book.available_stock


class StockModelTests(TestCase):
    """المخزون يتغير مرة واحدة فقط لكل حركة، ويرجع عند الحذف."""

    def setUp(self):
        self.user = make_superuser()
        self.book = make_book()
        self.supplier = make_supplier()
        self.student = make_student()

    def receive(self, qty, damaged=0):
        receipt = StockReceipt.objects.create(
            receipt_number=f'R{StockReceipt.objects.count() + 1}', supplier=self.supplier,
            receipt_type='BOOKS', received_by=self.user,
        )
        BookReceiptItem.objects.create(
            receipt=receipt, book=self.book, quantity_received=qty, quantity_damaged=damaged,
            unit_cost=Decimal('5'),
        )
        return receipt

    def distribute(self, qty):
        dist = StudentDistribution.objects.create(student=self.student, distributed_by=self.user)
        return BookDistributionItem.objects.create(
            distribution=dist, book=self.book, quantity_requested=qty,
            quantity_distributed=qty, is_distributed=True,
        )

    def test_receipt_adds_stock_once(self):
        receipt = self.receive(10, damaged=1)
        self.assertEqual(stock(self.book), (10, 0, 1, 9))
        item = receipt.book_items.get()
        item.save()  # إعادة الحفظ لا تضيف مرة أخرى
        self.assertEqual(stock(self.book), (10, 0, 1, 9))

    def test_distribution_deducts_once_and_resave_does_not_double(self):
        self.receive(10)
        item = self.distribute(3)
        self.assertEqual(stock(self.book), (10, 3, 0, 7))
        item.notes = 'تعديل'
        item.save()
        self.assertEqual(stock(self.book), (10, 3, 0, 7))

    def test_changing_distributed_quantity_applies_difference(self):
        self.receive(10)
        item = self.distribute(3)
        item.quantity_distributed = 5
        item.save()
        self.assertEqual(stock(self.book), (10, 5, 0, 5))

    def test_deleting_distribution_item_returns_stock(self):
        self.receive(10)
        item = self.distribute(4)
        item.delete()
        self.assertEqual(stock(self.book), (10, 0, 0, 10))

    def test_deleting_receipt_returns_stock(self):
        receipt = self.receive(10, damaged=2)
        receipt.delete()
        self.assertEqual(stock(self.book), (0, 0, 0, 0))


class StockViewTests(TestCase):
    def setUp(self):
        self.user = make_superuser(username='admin')
        self.client.force_login(self.user)
        self.book = make_book()
        self.supplier = make_supplier()
        self.student = make_student()

    def post_receipt(self, qty, damaged=0):
        return self.client.post(reverse('books_inventory:add_receipt'), {
            'receipt_type': 'BOOKS', 'supplier': self.supplier.pk, 'receipt_date': '2026-12-01',
            'item_count': '1', 'book_0': self.book.pk, 'quantity_0': str(qty),
            'damaged_0': str(damaged), 'unit_cost_0': '5',
        })

    def post_distribution(self, qty, date='2026-12-02'):
        return self.client.post(reverse('books_inventory:create_distribution'), {
            'student_id': self.student.pk,
            'selected_items': json.dumps({'books': [{'id': self.book.pk, 'quantity': qty}]}),
            'distribution_date': date, 'status': 'COMPLETED', 'mark_as_distributed': 'on',
        })

    def test_receipt_view_adds_stock_once(self):
        self.post_receipt(10, damaged=1)
        self.assertEqual(StockReceipt.objects.count(), 1)
        self.assertEqual(stock(self.book), (10, 0, 1, 9))

    def test_distribution_view_deducts_once(self):
        self.post_receipt(10)
        self.post_distribution(2)
        self.assertEqual(StudentDistribution.objects.filter(student=self.student).count(), 1)
        self.assertEqual(stock(self.book), (10, 2, 0, 8))

    def test_distribution_refused_when_stock_insufficient(self):
        self.post_receipt(3)
        self.post_distribution(5)
        self.assertFalse(StudentDistribution.objects.exists())
        self.assertEqual(stock(self.book), (3, 0, 0, 3))

    def test_delete_views_return_stock(self):
        self.post_receipt(10)
        self.post_distribution(2)
        item = BookDistributionItem.objects.get()
        self.client.post(reverse('books_inventory:delete_book_item', args=[item.pk]))
        self.assertEqual(stock(self.book), (10, 0, 0, 10))
        receipt = StockReceipt.objects.get()
        self.client.post(reverse('books_inventory:delete_receipt', args=[receipt.pk]))
        self.assertFalse(StockReceipt.objects.exists())
        self.assertEqual(stock(self.book), (0, 0, 0, 0))

    def test_inventory_pages_render(self):
        for name in ('books_list', 'receipts_list', 'distributions_list'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f'books_inventory:{name}')).status_code, 200)

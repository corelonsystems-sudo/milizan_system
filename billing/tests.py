from datetime import date
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase

from sales.models import Customer, Sale
from .models import Invoice, Payment, Receipt, TaxReport


class PostingTests(TestCase):
    def setUp(self):
        sale = Sale.objects.create(customer=Customer.objects.create(name='Buyer'), sale_date=date.today())
        self.invoice = Invoice.objects.create(sale=sale, invoice_date=date.today(), due_date=date.today(),
                                              subtotal=100, tax_amount=18, total_amount=118)

    def post(self, amount):
        return Payment.objects.create(invoice=self.invoice, amount=amount, payment_method='cash', payment_date=date.today())

    def test_balance_and_receipt(self):
        self.post(40)
        for invalid in (0, -1, 79):
            with self.assertRaises(ValidationError):
                self.post(invalid)
        self.post(78)
        self.invoice.refresh_from_db()
        self.assertEqual((self.invoice.balance_due, self.invoice.status, Receipt.objects.count()), (0, 'paid', 2))

    def test_receipt_failure_rolls_back_payment(self):
        with patch.object(Receipt.objects, 'get_or_create', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.post(25)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, 0)
        self.assertFalse(Payment.objects.exists())

    def test_estimated_result_excludes_vat(self):
        report = TaxReport(total_sales=118, taxable_amount=100, total_expenses=60, deductible_expenses=45)
        self.assertEqual((report.operating_result, report.profit_margin, report.taxable_income), (40, 40, 55))

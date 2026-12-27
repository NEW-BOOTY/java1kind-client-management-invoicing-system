# Copyright © Devin B. Royal. All Rights Reserved.
"""
JAVA1KIND™ Client Management & Invoicing System — Test Suite
Product ID: J1K-CMI-006

DISCLAIMER: Financial calculations in these tests use independent reference
values to verify correctness. This product is NOT certified accounting
or tax software.
"""

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from core.crm_engine import (
    Contact,
    Expense,
    InMemoryStore,
    Invoice,
    InvoiceLineItem,
    Project,
    ReportEngine,
    TimeEntry,
    generate_invoice_number,
)


class TestInvoiceCalculations(unittest.TestCase):
    """
    Financial calculation tests with independent reference values.
    All expected amounts are pre-calculated independently.
    """

    def _make_invoice(self, line_items):
        return Invoice(
            id="inv1", client_id="c1", invoice_number="INV-001",
            line_items=line_items,
        )

    def test_subtotal_no_tax(self):
        invoice = self._make_invoice([
            InvoiceLineItem(id="li1", description="Dev work", quantity="10", unit_price="150.00", tax_rate="0.00"),
            InvoiceLineItem(id="li2", description="Design", quantity="5", unit_price="100.00", tax_rate="0.00"),
        ])
        # Reference: 10*150 + 5*100 = 2000.00
        self.assertEqual(invoice.subtotal, Decimal("2000.00"))
        self.assertEqual(invoice.total_tax, Decimal("0.00"))
        self.assertEqual(invoice.total, Decimal("2000.00"))

    def test_subtotal_with_tax(self):
        invoice = self._make_invoice([
            InvoiceLineItem(id="li1", description="Consulting", quantity="8", unit_price="200.00", tax_rate="10.00"),
        ])
        # Reference: 8*200 = 1600.00 subtotal, 10% tax = 160.00, total = 1760.00
        self.assertEqual(invoice.subtotal, Decimal("1600.00"))
        self.assertEqual(invoice.total_tax, Decimal("160.00"))
        self.assertEqual(invoice.total, Decimal("1760.00"))

    def test_mixed_tax_rates(self):
        invoice = self._make_invoice([
            InvoiceLineItem(id="li1", description="Item 1", quantity="1", unit_price="100.00", tax_rate="10.00"),
            InvoiceLineItem(id="li2", description="Item 2", quantity="2", unit_price="50.00", tax_rate="5.00"),
        ])
        # Reference: item1: 100 + 10 = 110; item2: 100 + 5 = 105; total = 215
        self.assertEqual(invoice.total, Decimal("215.00"))

    def test_balance_due_with_partial_payment(self):
        invoice = self._make_invoice([
            InvoiceLineItem(id="li1", description="Work", quantity="1", unit_price="1000.00"),
        ])
        invoice.payments = [{"amount": "400.00", "date": "2026-01-01"}]
        # Reference: 1000.00 - 400.00 = 600.00
        self.assertEqual(invoice.balance_due, Decimal("600.00"))

    def test_fully_paid_invoice(self):
        invoice = self._make_invoice([
            InvoiceLineItem(id="li1", description="Work", quantity="1", unit_price="500.00"),
        ])
        invoice.payments = [{"amount": "500.00", "date": "2026-01-01"}]
        self.assertEqual(invoice.balance_due, Decimal("0.00"))
        self.assertEqual(invoice.amount_paid, Decimal("500.00"))

    def test_line_item_decimal_precision(self):
        # Test that rounding is correct for prices with more than 2 decimal places
        item = InvoiceLineItem(id="li1", description="Item", quantity="3", unit_price="33.333", tax_rate="0.00")
        # 3 * 33.333 = 99.999 → rounds to 100.00
        self.assertEqual(item.subtotal, Decimal("100.00"))

    def test_empty_invoice_has_zero_total(self):
        invoice = self._make_invoice([])
        self.assertEqual(invoice.total, Decimal("0.00"))
        self.assertEqual(invoice.balance_due, Decimal("0.00"))


class TestInvoiceNumberGeneration(unittest.TestCase):

    def test_first_invoice_number(self):
        num = generate_invoice_number("INV", [])
        self.assertEqual(num, "INV-001")

    def test_sequential_invoice_number(self):
        existing = ["INV-001", "INV-002", "INV-003"]
        num = generate_invoice_number("INV", existing)
        self.assertEqual(num, "INV-004")

    def test_custom_prefix(self):
        num = generate_invoice_number("ACME", [])
        self.assertEqual(num, "ACME-001")

    def test_handles_gaps_in_sequence(self):
        existing = ["INV-001", "INV-005", "INV-010"]
        num = generate_invoice_number("INV", existing)
        self.assertEqual(num, "INV-011")


class TestInMemoryStore(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = InMemoryStore(self.tmpdir)

    def test_save_and_retrieve_contact(self):
        contact = Contact(id="c1", name="Alice Smith", email="alice@example.com")
        self.store.save_contact(contact)
        retrieved = self.store.get_contact("c1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.name, "Alice Smith")
        self.assertEqual(retrieved.email, "alice@example.com")

    def test_delete_contact(self):
        contact = Contact(id="c2", name="Bob Jones")
        self.store.save_contact(contact)
        result = self.store.delete_contact("c2")
        self.assertTrue(result)
        self.assertIsNone(self.store.get_contact("c2"))

    def test_list_contacts(self):
        self.store.save_contact(Contact(id="c1", name="Alice"))
        self.store.save_contact(Contact(id="c2", name="Bob"))
        contacts = self.store.list_contacts()
        self.assertEqual(len(contacts), 2)

    def test_save_and_retrieve_invoice(self):
        invoice = Invoice(
            id="inv1", client_id="c1", invoice_number="INV-001",
            line_items=[InvoiceLineItem(id="li1", description="Work", quantity="1", unit_price="500.00")],
        )
        self.store.save_invoice(invoice)
        retrieved = self.store.get_invoice("inv1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(len(retrieved.line_items), 1)
        self.assertEqual(retrieved.total, Decimal("500.00"))

    def test_save_and_list_expenses(self):
        self.store.save_expense(Expense(id="e1", description="Software", amount="99.00", category="software"))
        self.store.save_expense(Expense(id="e2", description="Travel", amount="250.00", category="travel"))
        expenses = self.store.list_expenses()
        self.assertEqual(len(expenses), 2)

    def test_save_time_entries(self):
        entry = TimeEntry(id="t1", project_id="p1", description="Development", hours="4.5", date="2026-01-15")
        self.store.save_time_entry(entry)
        entries = self.store.list_time_entries("p1")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].hours, "4.5")

    def test_data_persists_across_store_instances(self):
        contact = Contact(id="c1", name="Persistent User")
        self.store.save_contact(contact)
        # Create new store pointing to same dir
        store2 = InMemoryStore(self.tmpdir)
        retrieved = store2.get_contact("c1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.name, "Persistent User")


class TestReportEngine(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = InMemoryStore(self.tmpdir)

    def test_revenue_summary_calculates_correctly(self):
        # Invoice 1: total 1000, paid 1000
        inv1 = Invoice(id="inv1", client_id="c1", invoice_number="INV-001", status="paid",
                       line_items=[InvoiceLineItem(id="li1", description="Work", quantity="1", unit_price="1000.00")],
                       payments=[{"amount": "1000.00"}])
        # Invoice 2: total 500, paid 200
        inv2 = Invoice(id="inv2", client_id="c1", invoice_number="INV-002", status="partial",
                       line_items=[InvoiceLineItem(id="li2", description="Design", quantity="1", unit_price="500.00")],
                       payments=[{"amount": "200.00"}])
        self.store.save_invoice(inv1)
        self.store.save_invoice(inv2)
        engine = ReportEngine(self.store)
        summary = engine.revenue_summary()
        # Reference: invoiced = 1500, paid = 1200, outstanding = 300
        self.assertEqual(Decimal(summary["total_invoiced"]), Decimal("1500.00"))
        self.assertEqual(Decimal(summary["total_paid"]), Decimal("1200.00"))
        self.assertEqual(Decimal(summary["total_outstanding"]), Decimal("300.00"))

    def test_expense_summary_groups_by_category(self):
        self.store.save_expense(Expense(id="e1", description="IDE", amount="150.00", category="software"))
        self.store.save_expense(Expense(id="e2", description="Plugin", amount="50.00", category="software"))
        self.store.save_expense(Expense(id="e3", description="Flight", amount="400.00", category="travel"))
        engine = ReportEngine(self.store)
        summary = engine.expense_summary()
        self.assertEqual(Decimal(summary["total_expenses"]), Decimal("600.00"))
        self.assertEqual(Decimal(summary["by_category"]["software"]), Decimal("200.00"))
        self.assertEqual(Decimal(summary["by_category"]["travel"]), Decimal("400.00"))

    def test_profitability_report(self):
        inv = Invoice(id="inv1", client_id="c1", invoice_number="INV-001", status="paid",
                      line_items=[InvoiceLineItem(id="li1", description="Work", quantity="1", unit_price="1000.00")],
                      payments=[{"amount": "1000.00"}])
        self.store.save_invoice(inv)
        self.store.save_expense(Expense(id="e1", description="Hosting", amount="100.00", category="ops"))
        engine = ReportEngine(self.store)
        report = engine.profitability_report()
        # Reference: revenue=1000, expenses=100, net=900, margin=90%
        self.assertEqual(Decimal(report["total_revenue"]), Decimal("1000.00"))
        self.assertEqual(Decimal(report["total_expenses"]), Decimal("100.00"))
        self.assertEqual(Decimal(report["net_profit"]), Decimal("900.00"))
        self.assertEqual(Decimal(report["profit_margin_pct"]), Decimal("90.00"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

# Copyright © Devin B. Royal. All Rights Reserved.

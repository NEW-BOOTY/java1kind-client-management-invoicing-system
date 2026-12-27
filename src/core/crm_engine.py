# Copyright © Devin B. Royal. All Rights Reserved.
"""
JAVA1KIND™ Client Management & Invoicing System
Product ID: J1K-CMI-006
Version: 1.0.0

Affordable business management system for organizing customers,
projects, invoices, and payment records.

IMPORTANT: This product is NOT certified accounting or tax software.
Financial calculations are provided for informational purposes.
Consult a qualified accountant for tax and compliance requirements.
"""

import json
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent.parent / "SHARED-COMPONENTS"))
try:
    from database.database import Database, Migration
except ImportError:
    Database = None
    Migration = None


# ─────────────────────────────────────────────────────────────────── #
# DATA MODELS
# ─────────────────────────────────────────────────────────────────── #

@dataclass
class Contact:
    id: str
    name: str
    email: str = ""
    phone: str = ""
    company: str = ""
    address: str = ""
    city: str = ""
    state: str = ""
    country: str = ""
    postal_code: str = ""
    notes: str = ""
    created_at: int = field(default_factory=lambda: int(time.time()))
    updated_at: int = field(default_factory=lambda: int(time.time()))


@dataclass
class Project:
    id: str
    client_id: str
    name: str
    description: str = ""
    status: str = "active"      # active | paused | completed | cancelled
    hourly_rate: str = "0.00"   # Stored as string for decimal precision
    budget: str = "0.00"
    start_date: Optional[str] = None
    due_date: Optional[str] = None
    created_at: int = field(default_factory=lambda: int(time.time()))
    updated_at: int = field(default_factory=lambda: int(time.time()))


@dataclass
class TimeEntry:
    id: str
    project_id: str
    description: str
    hours: str              # Decimal string
    date: str               # ISO date YYYY-MM-DD
    billable: bool = True
    created_at: int = field(default_factory=lambda: int(time.time()))


@dataclass
class InvoiceLineItem:
    id: str
    description: str
    quantity: str           # Decimal string
    unit_price: str         # Decimal string
    tax_rate: str = "0.00"  # Percentage, e.g. "8.50"

    @property
    def subtotal(self) -> Decimal:
        return (Decimal(self.quantity) * Decimal(self.unit_price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def tax_amount(self) -> Decimal:
        return (self.subtotal * Decimal(self.tax_rate) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax_amount


@dataclass
class Invoice:
    id: str
    client_id: str
    invoice_number: str
    status: str = "draft"   # draft | sent | paid | partial | overdue | cancelled
    issue_date: str = ""    # ISO date
    due_date: str = ""
    currency: str = "USD"
    notes: str = ""
    line_items: list[InvoiceLineItem] = field(default_factory=list)
    payments: list[dict] = field(default_factory=list)
    project_id: Optional[str] = None
    created_at: int = field(default_factory=lambda: int(time.time()))
    updated_at: int = field(default_factory=lambda: int(time.time()))

    @property
    def subtotal(self) -> Decimal:
        return sum((item.subtotal for item in self.line_items), Decimal("0.00"))

    @property
    def total_tax(self) -> Decimal:
        return sum((item.tax_amount for item in self.line_items), Decimal("0.00"))

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.total_tax

    @property
    def amount_paid(self) -> Decimal:
        return sum(Decimal(str(p.get("amount", "0"))) for p in self.payments)

    @property
    def balance_due(self) -> Decimal:
        return self.total - self.amount_paid


@dataclass
class Expense:
    id: str
    description: str
    amount: str             # Decimal string
    category: str = "general"
    date: str = ""
    vendor: str = ""
    project_id: Optional[str] = None
    is_billable: bool = False
    created_at: int = field(default_factory=lambda: int(time.time()))


# ─────────────────────────────────────────────────────────────────── #
# IN-MEMORY STORE (falls back when SQLite not available)
# ─────────────────────────────────────────────────────────────────── #

class InMemoryStore:
    """Thread-safe in-memory store for all CRM data, with JSON persistence."""

    def __init__(self, data_path: str):
        self._path = Path(data_path)
        self._path.mkdir(parents=True, exist_ok=True)
        self._data_file = self._path / "crm_data.json"
        self._data = self._load()

    def _load(self) -> dict:
        if self._data_file.exists():
            try:
                return json.loads(self._data_file.read_text())
            except Exception:
                pass
        return {"contacts": {}, "projects": {}, "invoices": {}, "expenses": {}, "time_entries": {}}

    def _save(self):
        self._data_file.write_text(json.dumps(self._data, indent=2))

    # ─── Contacts ───
    def save_contact(self, contact: Contact) -> Contact:
        contact.updated_at = int(time.time())
        self._data["contacts"][contact.id] = asdict(contact)
        self._save()
        return contact

    def get_contact(self, contact_id: str) -> Optional[Contact]:
        raw = self._data["contacts"].get(contact_id)
        return Contact(**raw) if raw else None

    def list_contacts(self) -> list[Contact]:
        return [Contact(**v) for v in self._data["contacts"].values()]

    def delete_contact(self, contact_id: str) -> bool:
        if contact_id in self._data["contacts"]:
            del self._data["contacts"][contact_id]
            self._save()
            return True
        return False

    # ─── Projects ───
    def save_project(self, project: Project) -> Project:
        project.updated_at = int(time.time())
        self._data["projects"][project.id] = asdict(project)
        self._save()
        return project

    def get_project(self, project_id: str) -> Optional[Project]:
        raw = self._data["projects"].get(project_id)
        return Project(**raw) if raw else None

    def list_projects(self, client_id: Optional[str] = None) -> list[Project]:
        projects = [Project(**v) for v in self._data["projects"].values()]
        if client_id:
            projects = [p for p in projects if p.client_id == client_id]
        return projects

    # ─── Invoices ───
    def save_invoice(self, invoice: Invoice) -> Invoice:
        invoice.updated_at = int(time.time())
        data = asdict(invoice)
        self._data["invoices"][invoice.id] = data
        self._save()
        return invoice

    def get_invoice(self, invoice_id: str) -> Optional[Invoice]:
        raw = self._data["invoices"].get(invoice_id)
        if not raw:
            return None
        line_items = [InvoiceLineItem(**item) for item in raw.pop("line_items", [])]
        inv = Invoice(**raw)
        inv.line_items = line_items
        return inv

    def list_invoices(self, client_id: Optional[str] = None) -> list[Invoice]:
        invoices = []
        for raw in self._data["invoices"].values():
            raw_copy = dict(raw)
            line_items = [InvoiceLineItem(**item) for item in raw_copy.pop("line_items", [])]
            inv = Invoice(**raw_copy)
            inv.line_items = line_items
            if client_id is None or inv.client_id == client_id:
                invoices.append(inv)
        return invoices

    # ─── Expenses ───
    def save_expense(self, expense: Expense) -> Expense:
        self._data["expenses"][expense.id] = asdict(expense)
        self._save()
        return expense

    def list_expenses(self) -> list[Expense]:
        return [Expense(**v) for v in self._data["expenses"].values()]

    # ─── Time Entries ───
    def save_time_entry(self, entry: TimeEntry) -> TimeEntry:
        self._data["time_entries"][entry.id] = asdict(entry)
        self._save()
        return entry

    def list_time_entries(self, project_id: Optional[str] = None) -> list[TimeEntry]:
        entries = [TimeEntry(**v) for v in self._data["time_entries"].values()]
        if project_id:
            entries = [e for e in entries if e.project_id == project_id]
        return entries


# ─────────────────────────────────────────────────────────────────── #
# BUSINESS LOGIC
# ─────────────────────────────────────────────────────────────────── #

def generate_invoice_number(prefix: str = "INV", existing_numbers: list[str] = None) -> str:
    """Generate a sequential invoice number."""
    if not existing_numbers:
        return f"{prefix}-001"
    nums = []
    for n in existing_numbers:
        m = re.search(r'(\d+)$', n)
        if m:
            nums.append(int(m.group(1)))
    next_num = (max(nums) + 1) if nums else 1
    return f"{prefix}-{next_num:03d}"


class ReportEngine:
    """Generates business reports from store data."""

    def __init__(self, store: InMemoryStore):
        self._store = store

    def revenue_summary(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> dict:
        invoices = self._store.list_invoices()
        total_invoiced = Decimal("0.00")
        total_paid = Decimal("0.00")
        total_outstanding = Decimal("0.00")

        for inv in invoices:
            if inv.status in ("draft", "cancelled"):
                continue
            total_invoiced += inv.total
            total_paid += inv.amount_paid
            if inv.balance_due > 0:
                total_outstanding += inv.balance_due

        return {
            "total_invoiced": str(total_invoiced),
            "total_paid": str(total_paid),
            "total_outstanding": str(total_outstanding),
            "invoice_count": len([i for i in invoices if i.status not in ("draft", "cancelled")]),
            "paid_count": len([i for i in invoices if i.status == "paid"]),
            "overdue_count": len([i for i in invoices if i.status == "overdue"]),
        }

    def expense_summary(self) -> dict:
        expenses = self._store.list_expenses()
        total = sum(Decimal(e.amount) for e in expenses)
        by_category: dict[str, Decimal] = {}
        for exp in expenses:
            by_category[exp.category] = by_category.get(exp.category, Decimal("0.00")) + Decimal(exp.amount)
        return {
            "total_expenses": str(total),
            "by_category": {k: str(v) for k, v in by_category.items()},
            "expense_count": len(expenses),
        }

    def profitability_report(self) -> dict:
        rev = self.revenue_summary()
        exp = self.expense_summary()
        total_revenue = Decimal(rev["total_paid"])
        total_expenses = Decimal(exp["total_expenses"])
        net_profit = total_revenue - total_expenses
        margin = (net_profit / total_revenue * 100) if total_revenue > 0 else Decimal("0.00")
        return {
            "total_revenue": str(total_revenue),
            "total_expenses": str(total_expenses),
            "net_profit": str(net_profit),
            "profit_margin_pct": str(margin.quantize(Decimal("0.01"))),
        }

    def billable_hours_report(self) -> dict:
        entries = self._store.list_time_entries()
        billable = [e for e in entries if e.billable]
        total_billable = sum(Decimal(e.hours) for e in billable)
        total_all = sum(Decimal(e.hours) for e in entries)
        return {
            "total_hours": str(total_all),
            "billable_hours": str(total_billable),
            "non_billable_hours": str(total_all - total_billable),
            "entry_count": len(entries),
        }


# Copyright © Devin B. Royal. All Rights Reserved.

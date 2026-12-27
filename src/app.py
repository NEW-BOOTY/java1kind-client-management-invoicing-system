# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""
JAVA1KIND™ Client Management & Invoicing System
Product ID: J1K-CMI-006
Flask Web Application — full rebuild with Decimal math, FK relationships,
all workflows, and PDF generation.
"""

import os
import sys
import secrets
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from flask import (Flask, Blueprint, render_template, request,
                   redirect, url_for, flash, jsonify, make_response, abort)
from flask_login import (LoginManager, UserMixin, login_required,
                         login_user, logout_user, current_user)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash

# Core engine helper actually used here: invoice/estimate numbering.
# (Reports are computed from the SQLite models below; the core
# InMemoryStore/ReportEngine are a separate library API, not wired in.)
try:
    from core.crm_engine import generate_invoice_number
    _HAS_ENGINE = True
except ImportError:
    _HAS_ENGINE = False

# ─── App & extensions ────────────────────────────────────────────────────────

DATA_DIR = os.environ.get("DATA_DIR", str(Path.home() / ".java1kind" / "cmi"))
Path(DATA_DIR).mkdir(parents=True, exist_ok=True)

app = Flask(__name__, template_folder="templates")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", f"sqlite:///{DATA_DIR}/app.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["WTF_CSRF_TIME_LIMIT"] = None
csrf = CSRFProtect(app)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "auth.login"

# ─── Money helper ─────────────────────────────────────────────────────────────

def _d(val) -> Decimal:
    """Convert any value to Decimal, rounded to 2dp with ROUND_HALF_UP."""
    if val is None:
        return Decimal("0.00")
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")

# ─── Models ───────────────────────────────────────────────────────────────────

class User(UserMixin, db.Model):
    __tablename__ = "cmi_users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(500), nullable=False)
    is_admin = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Client(db.Model):
    __tablename__ = "cmi_clients"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), default="")
    company = db.Column(db.String(200), default="")
    phone = db.Column(db.String(50), default="")
    address = db.Column(db.Text, default="")
    status = db.Column(db.String(50), default="active")
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey("cmi_users.id"), nullable=True)
    # Relationships
    projects = db.relationship("Project", backref="client", lazy="dynamic",
                                cascade="all, delete-orphan")
    invoices = db.relationship("Invoice", backref="client", lazy="dynamic",
                                cascade="all, delete-orphan")
    estimates = db.relationship("Estimate", backref="client", lazy="dynamic",
                                 cascade="all, delete-orphan")


class Service(db.Model):
    __tablename__ = "cmi_services"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="")
    unit_price = db.Column(db.Numeric(precision=12, scale=2), nullable=False, default=Decimal("0.00"))
    unit = db.Column(db.String(50), default="each")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Project(db.Model):
    __tablename__ = "cmi_projects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey("cmi_clients.id"), nullable=False)
    description = db.Column(db.Text, default="")
    status = db.Column(db.String(50), default="active")  # draft/active/completed
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Relationships
    estimates = db.relationship("Estimate", backref="project", lazy="dynamic")
    invoices = db.relationship("Invoice", backref="project", lazy="dynamic")


class Estimate(db.Model):
    __tablename__ = "cmi_estimates"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(50), unique=True, nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey("cmi_projects.id"), nullable=True)
    client_id = db.Column(db.Integer, db.ForeignKey("cmi_clients.id"), nullable=False)
    subtotal = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    tax_rate = db.Column(db.Numeric(precision=5, scale=2), default=Decimal("0.00"))
    total = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    status = db.Column(db.String(50), default="draft")  # draft/sent/accepted/rejected
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Relationships
    line_items = db.relationship("EstimateLineItem", backref="estimate", lazy="dynamic",
                                  cascade="all, delete-orphan")


class EstimateLineItem(db.Model):
    __tablename__ = "cmi_estimate_line_items"
    id = db.Column(db.Integer, primary_key=True)
    estimate_id = db.Column(db.Integer, db.ForeignKey("cmi_estimates.id"), nullable=False)
    description = db.Column(db.Text, nullable=False)
    quantity = db.Column(db.Numeric(precision=10, scale=2), default=Decimal("1.00"))
    unit_price = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    total = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))


class Invoice(db.Model):
    __tablename__ = "cmi_invoices"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(50), unique=True, nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey("cmi_clients.id"), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey("cmi_projects.id"), nullable=True)
    estimate_id = db.Column(db.Integer, db.ForeignKey("cmi_estimates.id"), nullable=True)
    subtotal = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    tax_rate = db.Column(db.Numeric(precision=5, scale=2), default=Decimal("0.00"))
    total = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    amount_paid = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    balance_due = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    status = db.Column(db.String(50), default="draft")  # draft/sent/partial/paid/overdue
    due_date = db.Column(db.Date, nullable=True)
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Relationships
    line_items = db.relationship("InvoiceLineItem", backref="invoice", lazy="dynamic",
                                  cascade="all, delete-orphan")
    payments = db.relationship("Payment", backref="invoice", lazy="dynamic",
                                cascade="all, delete-orphan")


class InvoiceLineItem(db.Model):
    __tablename__ = "cmi_invoice_line_items"
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("cmi_invoices.id"), nullable=False)
    description = db.Column(db.Text, nullable=False)
    quantity = db.Column(db.Numeric(precision=10, scale=2), default=Decimal("1.00"))
    unit_price = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))
    total = db.Column(db.Numeric(precision=12, scale=2), default=Decimal("0.00"))


class Payment(db.Model):
    __tablename__ = "cmi_payments"
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("cmi_invoices.id"), nullable=False)
    amount = db.Column(db.Numeric(precision=12, scale=2), nullable=False)
    method = db.Column(db.String(100), default="cash")
    reference = db.Column(db.String(200), default="")
    notes = db.Column(db.Text, default="")
    payment_date = db.Column(db.Date, nullable=False, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Expense(db.Model):
    __tablename__ = "cmi_expenses"
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.Text, nullable=False)
    amount = db.Column(db.Numeric(precision=12, scale=2), nullable=False)
    category = db.Column(db.String(100), default="general")
    vendor = db.Column(db.String(200), default="")
    expense_date = db.Column(db.Date, nullable=False, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ─── Invoice/Estimate recalculation helpers ───────────────────────────────────

def _recalc_invoice(inv: Invoice) -> None:
    """Recompute subtotal, tax, total, balance_due from line items."""
    subtotal = sum((_d(li.total) for li in inv.line_items), Decimal("0.00"))
    inv.subtotal = subtotal
    tax_amount = (_d(inv.tax_rate) * subtotal / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    inv.total = (subtotal + tax_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_paid = sum((_d(p.amount) for p in inv.payments), Decimal("0.00"))
    inv.amount_paid = total_paid
    # Balance never goes negative; overpayment is rejected at the route.
    inv.balance_due = max(Decimal("0.00"),
                          (_d(inv.total) - total_paid).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if _d(inv.total) > Decimal("0.00") and inv.balance_due == Decimal("0.00"):
        inv.status = "paid"
    elif inv.due_date and inv.due_date < date.today() and inv.balance_due > Decimal("0.00"):
        inv.status = "overdue"
    elif total_paid > Decimal("0.00"):
        inv.status = "partial"
    elif inv.status in ("paid", "partial", "overdue"):
        inv.status = "sent"


def _refresh_overdue() -> None:
    """Recompute status for unpaid invoices so overdue appears without edits."""
    changed = False
    for inv in Invoice.query.filter(Invoice.status != "paid").all():
        before = inv.status
        _recalc_invoice(inv)
        changed = changed or inv.status != before
    if changed:
        db.session.commit()


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("main.dashboard")


def _form_int(name):
    try:
        return int(request.form.get(name, ""))
    except (TypeError, ValueError):
        return None


def _parse_date(raw):
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def _recalc_estimate(est: Estimate) -> None:
    """Recompute subtotal, tax, total from line items."""
    subtotal = sum((_d(li.total) for li in est.line_items), Decimal("0.00"))
    est.subtotal = subtotal
    tax_amount = (_d(est.tax_rate) * subtotal / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    est.total = (subtotal + tax_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _next_invoice_number() -> str:
    existing = [inv.number for inv in Invoice.query.with_entities(Invoice.number).all()]
    if _HAS_ENGINE:
        return generate_invoice_number("INV", existing)
    if not existing:
        return "INV-001"
    import re as _re
    nums = [int(m.group(1)) for n in existing if (m := _re.search(r'(\d+)$', n))]
    return f"INV-{(max(nums) + 1):03d}" if nums else "INV-001"


def _next_estimate_number() -> str:
    existing = [e.number for e in Estimate.query.with_entities(Estimate.number).all()]
    if _HAS_ENGINE:
        return generate_invoice_number("EST", existing)
    if not existing:
        return "EST-001"
    import re as _re
    nums = [int(m.group(1)) for n in existing if (m := _re.search(r'(\d+)$', n))]
    return f"EST-{(max(nums) + 1):03d}" if nums else "EST-001"


# ─── Auth blueprint ───────────────────────────────────────────────────────────

auth = Blueprint("auth", __name__)


@auth.route("/setup", methods=["GET", "POST"])
def setup():
    if User.query.first():
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not name or not email:
            flash("Name and email are required.", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        else:
            u = User(name=name, email=email)
            u.set_password(password)
            db.session.add(u)
            db.session.commit()
            login_user(u)
            flash(f"Welcome, {name}! Your account has been created.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("setup.html")


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if not User.query.first():
        return redirect(url_for("auth.setup"))
    if request.method == "POST":
        u = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if u and u.check_password(request.form.get("password", "")):
            login_user(u)
            return redirect(_safe_next(request.args.get("next")))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@auth.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


# ─── Main blueprint ───────────────────────────────────────────────────────────

main = Blueprint("main", __name__)


# ── Dashboard ──

@main.route("/")
@login_required
def dashboard():
    _refresh_overdue()
    client_count = Client.query.count()
    invoice_count = Invoice.query.count()
    project_count = Project.query.count()
    estimate_count = Estimate.query.count()
    expense_total = db.session.query(
        db.func.sum(Expense.amount)
    ).scalar() or Decimal("0.00")
    outstanding = db.session.query(
        db.func.sum(Invoice.balance_due)
    ).filter(Invoice.status.in_(["draft", "sent", "partial", "overdue"])).scalar() or Decimal("0.00")
    paid_total = db.session.query(
        db.func.sum(Invoice.amount_paid)
    ).scalar() or Decimal("0.00")
    recent_invoices = Invoice.query.order_by(Invoice.created_at.desc()).limit(5).all()
    recent_clients = Client.query.order_by(Client.created_at.desc()).limit(5).all()
    return render_template(
        "dashboard.html",
        client_count=client_count,
        invoice_count=invoice_count,
        project_count=project_count,
        estimate_count=estimate_count,
        expense_total=_d(expense_total),
        outstanding=_d(outstanding),
        paid_total=_d(paid_total),
        recent_invoices=recent_invoices,
        recent_clients=recent_clients,
    )


# ── Clients ──

@main.route("/clients", methods=["GET", "POST"])
@login_required
def clients():
    if request.method == "POST":
        if not request.form.get("name", "").strip():
            flash("Client name is required.", "error")
            return redirect(url_for("main.clients"))
        c = Client(
            name=request.form.get("name", "").strip(),
            email=request.form.get("email", "").strip(),
            company=request.form.get("company", "").strip(),
            phone=request.form.get("phone", "").strip(),
            address=request.form.get("address", "").strip(),
            notes=request.form.get("notes", "").strip(),
            user_id=current_user.id,
        )
        db.session.add(c)
        db.session.commit()
        flash(f"Client '{c.name}' added.", "success")
        return redirect(url_for("main.clients"))
    all_clients = Client.query.order_by(Client.created_at.desc()).all()
    return render_template("clients.html", clients=all_clients)


@main.route("/clients/<int:client_id>")
@login_required
def client_detail(client_id):
    c = Client.query.get_or_404(client_id)
    projects = c.projects.order_by(Project.created_at.desc()).all()
    invoices = c.invoices.order_by(Invoice.created_at.desc()).all()
    estimates = c.estimates.order_by(Estimate.created_at.desc()).all()
    total_billed = sum(_d(inv.total) for inv in invoices)
    total_paid = sum(_d(inv.amount_paid) for inv in invoices)
    outstanding = total_billed - total_paid
    return render_template(
        "client_detail.html",
        client=c, projects=projects, invoices=invoices, estimates=estimates,
        total_billed=total_billed, total_paid=total_paid, outstanding=outstanding,
    )


@main.route("/clients/<int:client_id>/edit", methods=["POST"])
@login_required
def client_edit(client_id):
    c = Client.query.get_or_404(client_id)
    c.name = request.form.get("name", c.name).strip()
    c.email = request.form.get("email", c.email).strip()
    c.company = request.form.get("company", c.company).strip()
    c.phone = request.form.get("phone", c.phone).strip()
    c.address = request.form.get("address", c.address).strip()
    c.notes = request.form.get("notes", c.notes).strip()
    c.status = request.form.get("status", c.status)
    db.session.commit()
    flash("Client updated.", "success")
    return redirect(url_for("main.client_detail", client_id=client_id))


# ── Services ──

@main.route("/services", methods=["GET", "POST"])
@login_required
def services():
    if request.method == "POST":
        if not request.form.get("name", "").strip() or _d(request.form.get("unit_price", "0")) < 0:
            flash("Service needs a name and a price >= 0.", "error")
            return redirect(url_for("main.services"))
        svc = Service(
            name=request.form.get("name", "").strip(),
            description=request.form.get("description", "").strip(),
            unit_price=_d(request.form.get("unit_price", "0")),
            unit=request.form.get("unit", "each").strip(),
        )
        db.session.add(svc)
        db.session.commit()
        flash(f"Service '{svc.name}' added.", "success")
        return redirect(url_for("main.services"))
    all_services = Service.query.order_by(Service.created_at.desc()).all()
    return render_template("services.html", services=all_services)


# ── Projects ──

@main.route("/projects", methods=["GET", "POST"])
@login_required
def projects():
    if request.method == "POST":
        start_raw = request.form.get("start_date", "")
        end_raw = request.form.get("end_date", "")
        if not _form_int("client_id") or not db.session.get(Client, _form_int("client_id")):
            flash("Choose an existing client.", "error")
            return redirect(url_for("main.projects"))
        p = Project(
            name=request.form.get("name", "").strip(),
            client_id=_form_int("client_id"),
            description=request.form.get("description", "").strip(),
            status=request.form.get("status", "active"),
            start_date=_parse_date(start_raw),
            end_date=_parse_date(end_raw),
        )
        db.session.add(p)
        db.session.commit()
        flash(f"Project '{p.name}' created.", "success")
        return redirect(url_for("main.projects"))
    all_projects = Project.query.order_by(Project.created_at.desc()).all()
    all_clients = Client.query.order_by(Client.name).all()
    return render_template("projects.html", projects=all_projects, clients=all_clients)


@main.route("/projects/<int:project_id>")
@login_required
def project_detail(project_id):
    p = Project.query.get_or_404(project_id)
    invoices = p.invoices.order_by(Invoice.created_at.desc()).all()
    estimates = p.estimates.order_by(Estimate.created_at.desc()).all()
    return render_template("project_detail.html", project=p,
                           invoices=invoices, estimates=estimates)


# ── Estimates ──

@main.route("/estimates", methods=["GET", "POST"])
@login_required
def estimates():
    if request.method == "POST":
        if not _form_int("client_id") or not db.session.get(Client, _form_int("client_id")):
            flash("Choose an existing client.", "error")
            return redirect(url_for("main.estimates"))
        est = Estimate(
            number=_next_estimate_number(),
            client_id=_form_int("client_id"),
            project_id=_form_int("project_id"),
            tax_rate=_d(request.form.get("tax_rate", "0")),
            notes=request.form.get("notes", "").strip(),
            status="draft",
        )
        db.session.add(est)
        db.session.commit()
        flash(f"Estimate {est.number} created.", "success")
        return redirect(url_for("main.estimate_detail", estimate_id=est.id))
    all_estimates = Estimate.query.order_by(Estimate.created_at.desc()).all()
    all_clients = Client.query.order_by(Client.name).all()
    all_projects = Project.query.order_by(Project.name).all()
    return render_template("estimates.html", estimates=all_estimates,
                           clients=all_clients, projects=all_projects)


@main.route("/estimates/<int:estimate_id>")
@login_required
def estimate_detail(estimate_id):
    est = Estimate.query.get_or_404(estimate_id)
    line_items = est.line_items.all()
    return render_template("estimate_detail.html", estimate=est, line_items=line_items)


@main.route("/estimates/<int:estimate_id>/add-line", methods=["POST"])
@login_required
def estimate_add_line(estimate_id):
    est = Estimate.query.get_or_404(estimate_id)
    qty = _d(request.form.get("quantity", "1"))
    price = _d(request.form.get("unit_price", "0"))
    if qty <= 0 or price < 0 or not request.form.get("description", "").strip():
        flash("Line item needs a description, quantity > 0, and price >= 0.", "error")
        return redirect(request.referrer or url_for("main.dashboard"))
    total = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    li = EstimateLineItem(
        estimate_id=est.id,
        description=request.form.get("description", "").strip(),
        quantity=qty,
        unit_price=price,
        total=total,
    )
    db.session.add(li)
    db.session.flush()
    _recalc_estimate(est)
    db.session.commit()
    flash("Line item added.", "success")
    return redirect(url_for("main.estimate_detail", estimate_id=estimate_id))


@main.route("/estimates/<int:estimate_id>/convert", methods=["POST"])
@login_required
def estimate_convert(estimate_id):
    """Convert an accepted estimate to a draft invoice."""
    est = Estimate.query.get_or_404(estimate_id)
    inv = Invoice(
        number=_next_invoice_number(),
        client_id=est.client_id,
        project_id=est.project_id,
        estimate_id=est.id,
        tax_rate=est.tax_rate,
        notes=est.notes,
        status="draft",
    )
    db.session.add(inv)
    db.session.flush()
    for eli in est.line_items:
        ili = InvoiceLineItem(
            invoice_id=inv.id,
            description=eli.description,
            quantity=eli.quantity,
            unit_price=eli.unit_price,
            total=eli.total,
        )
        db.session.add(ili)
    db.session.flush()
    _recalc_invoice(inv)
    est.status = "accepted"
    db.session.commit()
    flash(f"Estimate {est.number} converted to Invoice {inv.number}.", "success")
    return redirect(url_for("main.invoice_detail", invoice_id=inv.id))


# ── Invoices ──

@main.route("/invoices", methods=["GET", "POST"])
@login_required
def invoices():
    if request.method == "POST":
        due_raw = request.form.get("due_date", "")
        if not _form_int("client_id") or not db.session.get(Client, _form_int("client_id")):
            flash("Choose an existing client.", "error")
            return redirect(url_for("main.invoices"))
        inv = Invoice(
            number=_next_invoice_number(),
            client_id=_form_int("client_id"),
            project_id=_form_int("project_id"),
            tax_rate=_d(request.form.get("tax_rate", "0")),
            notes=request.form.get("notes", "").strip(),
            due_date=_parse_date(due_raw),
            status="draft",
        )
        db.session.add(inv)
        db.session.commit()
        flash(f"Invoice {inv.number} created.", "success")
        return redirect(url_for("main.invoice_detail", invoice_id=inv.id))
    _refresh_overdue()
    all_invoices = Invoice.query.order_by(Invoice.created_at.desc()).all()
    all_clients = Client.query.order_by(Client.name).all()
    all_projects = Project.query.order_by(Project.name).all()
    return render_template("invoices.html", invoices=all_invoices,
                           clients=all_clients, projects=all_projects)


@main.route("/invoices/<int:invoice_id>")
@login_required
def invoice_detail(invoice_id):
    inv = Invoice.query.get_or_404(invoice_id)
    line_items = inv.line_items.all()
    payments = inv.payments.order_by(Payment.payment_date.desc()).all()
    return render_template("invoice_detail.html", invoice=inv,
                           line_items=line_items, payments=payments)


@main.route("/invoices/<int:invoice_id>/add-line", methods=["POST"])
@login_required
def invoice_add_line(invoice_id):
    inv = Invoice.query.get_or_404(invoice_id)
    qty = _d(request.form.get("quantity", "1"))
    price = _d(request.form.get("unit_price", "0"))
    if qty <= 0 or price < 0 or not request.form.get("description", "").strip():
        flash("Line item needs a description, quantity > 0, and price >= 0.", "error")
        return redirect(request.referrer or url_for("main.dashboard"))
    total = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    li = InvoiceLineItem(
        invoice_id=inv.id,
        description=request.form.get("description", "").strip(),
        quantity=qty,
        unit_price=price,
        total=total,
    )
    db.session.add(li)
    db.session.flush()
    _recalc_invoice(inv)
    db.session.commit()
    flash("Line item added.", "success")
    return redirect(url_for("main.invoice_detail", invoice_id=invoice_id))


@main.route("/invoices/<int:invoice_id>/payment", methods=["POST"])
@login_required
def invoice_payment(invoice_id):
    inv = Invoice.query.get_or_404(invoice_id)
    _recalc_invoice(inv)
    amount = _d(request.form.get("amount", "0"))
    if amount <= 0:
        flash("Payment amount must be greater than zero.", "error")
        return redirect(url_for("main.invoice_detail", invoice_id=invoice_id))
    if amount > _d(inv.balance_due):
        flash(f"Payment exceeds balance due (${_d(inv.balance_due)}); overpayment not recorded.", "error")
        return redirect(url_for("main.invoice_detail", invoice_id=invoice_id))
    pay_date_raw = request.form.get("payment_date", "")
    pay = Payment(
        invoice_id=inv.id,
        amount=amount,
        method=request.form.get("method", "cash").strip(),
        reference=request.form.get("reference", "").strip(),
        notes=request.form.get("notes", "").strip(),
        payment_date=_parse_date(pay_date_raw) or date.today(),
    )
    db.session.add(pay)
    db.session.flush()
    _recalc_invoice(inv)
    db.session.commit()
    flash(f"Payment of ${_d(pay.amount)} recorded.", "success")
    return redirect(url_for("main.invoice_detail", invoice_id=invoice_id))


@main.route("/invoices/<int:invoice_id>/pdf")
@login_required
def invoice_pdf(invoice_id):
    inv = Invoice.query.get_or_404(invoice_id)
    line_items = inv.line_items.all()
    payments = inv.payments.all()
    # Try reportlab first; fall back to HTML
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                        Table, TableStyle)
        from reportlab.lib import colors
        import io
        from xml.sax.saxutils import escape as _xml_escape
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter,
                                 rightMargin=0.75*inch, leftMargin=0.75*inch,
                                 topMargin=0.75*inch, bottomMargin=0.75*inch)
        styles = getSampleStyleSheet()
        story = []
        story.append(Paragraph("JAVA1KIND™ — Invoice", styles["Title"]))
        story.append(Spacer(1, 0.2*inch))
        story.append(Paragraph(f"<b>Invoice #:</b> {inv.number}", styles["Normal"]))
        story.append(Paragraph(f"<b>Client:</b> {_xml_escape(inv.client.name if inv.client else '')}", styles["Normal"]))
        story.append(Paragraph(f"<b>Status:</b> {inv.status.upper()}", styles["Normal"]))
        if inv.due_date:
            story.append(Paragraph(f"<b>Due:</b> {inv.due_date}", styles["Normal"]))
        story.append(Spacer(1, 0.2*inch))
        # Line items table
        data = [["Description", "Qty", "Unit Price", "Total"]]
        for li in line_items:
            data.append([_xml_escape(li.description or ""), str(_d(li.quantity)),
                         f"${_d(li.unit_price)}", f"${_d(li.total)}"])
        data.append(["", "", "Subtotal", f"${_d(inv.subtotal)}"])
        if _d(inv.tax_rate) > Decimal("0"):
            data.append(["", "", f"Tax ({_d(inv.tax_rate)}%)",
                         f"${(_d(inv.subtotal)*_d(inv.tax_rate)/Decimal('100')).quantize(Decimal('0.01'))}"])
        data.append(["", "", "TOTAL", f"${_d(inv.total)}"])
        data.append(["", "", "Paid", f"${_d(inv.amount_paid)}"])
        data.append(["", "", "Balance Due", f"${_d(inv.balance_due)}"])
        t = Table(data, colWidths=[3.5*inch, 0.75*inch, 1.25*inch, 1.25*inch])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("FONTNAME", (0, -3), (-1, -1), "Helvetica-Bold"),
        ]))
        story.append(t)
        if inv.notes:
            story.append(Spacer(1, 0.2*inch))
            story.append(Paragraph(f"<b>Notes:</b> {_xml_escape(inv.notes)}", styles["Normal"]))
        story.append(Spacer(1, 0.3*inch))
        story.append(Paragraph("Copyright © 2026 Devin B. Royal. All Rights Reserved.",
                                ParagraphStyle("footer", parent=styles["Normal"],
                                               fontSize=8, textColor=colors.grey)))
        doc.build(story)
        buf.seek(0)
        resp = make_response(buf.read())
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f'inline; filename="invoice-{inv.number}.pdf"'
        return resp
    except ImportError:
        pass
    # HTML fallback
    html = render_template("invoice_print.html", invoice=inv,
                           line_items=line_items, payments=payments)
    resp = make_response(html)
    resp.headers["Content-Type"] = "text/html"
    return resp


# ── Expenses ──

@main.route("/expenses", methods=["GET", "POST"])
@login_required
def expenses():
    if request.method == "POST":
        exp_date_raw = request.form.get("expense_date", "")
        if _d(request.form.get("amount", "0")) <= 0 or not request.form.get("description", "").strip():
            flash("Expense needs a description and an amount greater than zero.", "error")
            return redirect(url_for("main.expenses"))
        e = Expense(
            description=request.form.get("description", "").strip(),
            amount=_d(request.form.get("amount", "0")),
            category=request.form.get("category", "general").strip(),
            vendor=request.form.get("vendor", "").strip(),
            expense_date=_parse_date(exp_date_raw) or date.today(),
        )
        db.session.add(e)
        db.session.commit()
        flash("Expense recorded.", "success")
        return redirect(url_for("main.expenses"))
    all_expenses = Expense.query.order_by(Expense.expense_date.desc()).all()
    total = sum(_d(e.amount) for e in all_expenses)
    return render_template("expenses.html", expenses=all_expenses, total=total)


# ── Reports ──

@main.route("/reports")
@login_required
def reports():
    _refresh_overdue()
    # Revenue metrics
    total_invoiced = db.session.query(db.func.sum(Invoice.total)).scalar() or Decimal("0.00")
    total_paid = db.session.query(db.func.sum(Invoice.amount_paid)).scalar() or Decimal("0.00")
    total_outstanding = db.session.query(db.func.sum(Invoice.balance_due)).filter(
        Invoice.status.in_(["sent", "partial", "overdue"])
    ).scalar() or Decimal("0.00")
    total_expenses = db.session.query(db.func.sum(Expense.amount)).scalar() or Decimal("0.00")
    net_profit = _d(total_paid) - _d(total_expenses)
    # By client
    client_totals = db.session.query(
        Client.name,
        db.func.sum(Invoice.total).label("total_invoiced"),
        db.func.sum(Invoice.amount_paid).label("total_paid"),
    ).join(Invoice, Invoice.client_id == Client.id).group_by(Client.id).all()
    # Invoice status breakdown
    status_counts = db.session.query(
        Invoice.status, db.func.count(Invoice.id)
    ).group_by(Invoice.status).all()
    # Expense by category
    expense_by_cat = db.session.query(
        Expense.category, db.func.sum(Expense.amount)
    ).group_by(Expense.category).all()
    return render_template(
        "reports.html",
        total_invoiced=_d(total_invoiced),
        total_paid=_d(total_paid),
        total_outstanding=_d(total_outstanding),
        total_expenses=_d(total_expenses),
        net_profit=net_profit,
        client_totals=client_totals,
        status_counts=status_counts,
        expense_by_cat=expense_by_cat,
    )


# ── API ──

@main.route("/api/stats")
@login_required
def api_stats():
    _refresh_overdue()
    return jsonify({
        "status": "ok",
        "clients": Client.query.count(),
        "invoices": Invoice.query.count(),
        "projects": Project.query.count(),
        "estimates": Estimate.query.count(),
        "expenses": Expense.query.count(),
        "outstanding": str(_d(db.session.query(db.func.sum(Invoice.balance_due)).scalar())),
    })


# ─── App init ────────────────────────────────────────────────────────────────

app.register_blueprint(auth)
app.register_blueprint(main)


@app.before_request
def first_run_check():
    allowed = ["auth.setup", "auth.login", "static"]
    if request.endpoint and not any(request.endpoint.startswith(e) for e in allowed):
        if not User.query.first():
            return redirect(url_for("auth.setup"))


with app.app_context():
    db.create_all()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", os.environ.get("FLASK_PORT", 5006)))
    host = os.environ.get("HOST", "127.0.0.1")
    print("JAVA1KIND™ Client Management & Invoicing System — J1K-CMI-006")
    print("Copyright © 2026 Devin B. Royal. All Rights Reserved.")
    print(f"Running at http://{host}:{port}")
    app.run(host=host, port=port, debug=os.environ.get("DEBUG", "").lower() == "true")

# Copyright © 2026 Devin B. Royal. All Rights Reserved.

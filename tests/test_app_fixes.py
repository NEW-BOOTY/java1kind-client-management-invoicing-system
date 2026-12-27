# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""App-level regression tests: CSRF, overpayment clamp, overdue, safe next."""
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="cmi-test-")
os.environ["DATA_DIR"] = _tmp
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret"
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import app as appmod  # noqa: E402

appmod.app.config["TESTING"] = True
client = appmod.app.test_client()


def _token(path="/setup"):
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, f"no csrf token on {path}"
    return m.group(1)


def _setup_admin():
    if appmod.User.query.first() is None:
        r = client.post("/setup", data={
            "csrf_token": _token(), "name": "Admin",
            "email": "Admin@Example.com", "password": "password123",
            "confirm_password": "password123"})
        assert r.status_code in (302, 303), r.status_code


def test_csrf_required_and_setup_login_safe_next():
    with appmod.app.app_context():
        # POST without a CSRF token is rejected.
        r = client.post("/setup", data={"name": "X", "email": "x@example.com",
                                        "password": "password123",
                                        "confirm_password": "password123"})
        assert r.status_code == 400
        _setup_admin()
        client.get("/logout")
        r = client.post("/login?next=https://evil.example/phish", data={
            "csrf_token": _token("/login"), "email": "admin@example.com",
            "password": "password123"})
        assert r.status_code in (302, 303)
        assert "evil.example" not in r.headers["Location"]


def test_overpayment_rejected_balance_never_negative_and_overdue():
    with appmod.app.app_context():
        _setup_admin()
        client.post("/clients", data={"csrf_token": _token("/clients"),
                                      "name": "Acme <b>& Co"})
        past = (date.today() - timedelta(days=1)).isoformat()
        r = client.post("/invoices", data={"csrf_token": _token("/invoices"),
                                           "client_id": "1", "due_date": past,
                                           "tax_rate": "0"})
        inv_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
        client.post(f"/invoices/{inv_id}/add-line", data={
            "csrf_token": _token(f"/invoices/{inv_id}"),
            "description": "Work <script>", "quantity": "2", "unit_price": "50"})
        inv = appmod.db.session.get(appmod.Invoice, inv_id)
        assert str(inv.total) == "100.00" and inv.status == "overdue"
        # Overpayment is rejected and balance stays put.
        client.post(f"/invoices/{inv_id}/payment", data={
            "csrf_token": _token(f"/invoices/{inv_id}"), "amount": "150"})
        appmod.db.session.expire_all()
        inv = appmod.db.session.get(appmod.Invoice, inv_id)
        assert str(inv.balance_due) == "100.00" and str(inv.amount_paid) == "0.00"
        # Partial then full payment.
        client.post(f"/invoices/{inv_id}/payment", data={
            "csrf_token": _token(f"/invoices/{inv_id}"), "amount": "40"})
        appmod.db.session.expire_all()
        inv = appmod.db.session.get(appmod.Invoice, inv_id)
        assert str(inv.balance_due) == "60.00" and inv.status == "overdue"
        client.post(f"/invoices/{inv_id}/payment", data={
            "csrf_token": _token(f"/invoices/{inv_id}"), "amount": "60"})
        appmod.db.session.expire_all()
        inv = appmod.db.session.get(appmod.Invoice, inv_id)
        assert str(inv.balance_due) == "0.00" and inv.status == "paid"
        # PDF route returns a real PDF (reportlab in requirements) and
        # XML-special characters in names/descriptions do not break it.
        r = client.get(f"/invoices/{inv_id}/pdf")
        assert r.status_code == 200
        assert r.data.startswith(b"%PDF")


def test_empty_invoice_is_not_paid():
    with appmod.app.app_context():
        _setup_admin()
        inv = appmod.Invoice(number="INV-EMPTY-TEST", client_id=1, status="draft")
        appmod.db.session.add(inv)
        appmod.db.session.flush()
        appmod._recalc_invoice(inv)
        assert inv.status == "draft"
        appmod.db.session.rollback()

# Copyright © 2026 Devin B. Royal. All Rights Reserved.

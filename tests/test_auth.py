import io
from datetime import date

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app import accounts
from app.config import Settings
from app.main import create_app
from app.models import AuditLog, Client, FinancialYear, InvoiceStatus, User
from app.services.gstin import make_gstin
from app.services.validation import run_validation
from tests.helpers import BUYER_29, PASSWORD, add_invoice, intra_state, make_user, sign_in

OTHER_BUYER = make_gstin("27", "ABCPE9999F")


def test_passwords_are_salted_and_checked():
    first, second = accounts.hash_password(PASSWORD), accounts.hash_password(PASSWORD)
    assert first != second and PASSWORD not in first
    assert accounts.verify_password(PASSWORD, first) and not accounts.verify_password("wrong", first)
    assert not accounts.verify_password(PASSWORD, "not-a-hash")


def test_password_rules():
    assert accounts.password_problem("short1A")
    assert accounts.password_problem("onlyletters")
    assert accounts.password_problem("Longenough") is None
    assert accounts.password_problem("long enough 1") is None


def test_unknown_and_inactive_users_fail_like_a_wrong_password():
    user = User(id=1, username="a", full_name="A", password_hash=accounts.hash_password(PASSWORD), is_active=False)
    assert not accounts.check_login(None, PASSWORD)
    assert not accounts.check_login(user, PASSWORD)
    user.is_active = True
    assert accounts.check_login(user, PASSWORD)


def test_session_tokens_expire_and_cannot_be_forged_or_survive_a_password_change():
    secret = b"k" * 32
    user = User(id=7, username="a", full_name="A", password_hash=accounts.hash_password(PASSWORD), is_active=True)
    token = accounts.make_token(secret, user, hours=1, now=1000)
    assert accounts.token_valid(secret, token, user, now=1500)
    assert not accounts.token_valid(secret, token, user, now=1000 + 3601)
    assert not accounts.token_valid(b"x" * 32, token, user, now=1500)
    uid, expires, signature = token.split(".")
    assert not accounts.token_valid(secret, f"7.{int(expires) + 99999}.{signature}", user, now=1500)
    other = User(id=8, username="b", full_name="B", password_hash=user.password_hash)
    assert not accounts.token_valid(secret, token, other, now=1500)
    user.password_hash = accounts.hash_password("Another-pass-2")
    assert not accounts.token_valid(secret, token, user, now=1500)
    user.is_active = False
    assert not accounts.token_valid(secret, token, user, now=1500)
    assert not accounts.token_valid(secret, "garbage", user) and not accounts.token_valid(secret, None, user)


def test_the_throttle_blocks_after_five_failures_and_forgets_after_the_window():
    throttle = accounts.LoginThrottle(attempts=5, window=300)
    for i in range(5):
        assert not throttle.blocked("k", now=100 + i)
        throttle.failed("k", now=100 + i)
    assert throttle.blocked("k", now=200) and not throttle.blocked("other", now=200)
    assert not throttle.blocked("k", now=100 + 400)
    throttle.failed("k", now=500)
    throttle.succeeded("k")
    assert not throttle.blocked("k", now=501)


def test_the_signing_key_is_generated_once(tmp_path):
    first = accounts.load_secret("", tmp_path)
    assert len(first) == 64 and accounts.load_secret("", tmp_path) == first
    assert accounts.load_secret("configured", tmp_path) == b"configured"


@pytest.fixture
def firm(tmp_path):
    """Two clients with one invoice each, an administrator, and a staff member who can see only the first."""
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", upload_dir=tmp_path / "uploads",
                        sarvam_api_key="", extractor="local", ocr_engine="tesseract", _env_file=None)
    app = create_app(settings)
    with TestClient(app) as admin_http:
        with app.state.sessions() as s:
            a = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
            b = Client(name="Other Traders", gstin=OTHER_BUYER, state_code="27")
            s.add_all([a, b])
            s.flush()
            ids = {}
            for client, number in ((a, "A/1"), (b, "B/1")):
                fy = FinancialYear(client_id=client.id, label="2026-27", start_date=date(2026, 4, 1),
                                   end_date=date(2027, 3, 31))
                s.add(fy)
                s.flush()
                invoice = add_invoice(s, client, intra_state(invoice_number=number, buyer_gstin=client.gstin),
                                      fy, name=f"{number[0]}.pdf")
                run_validation(s, invoice)
                invoice.status = InvoiceStatus.APPROVED
                ids[client.name] = (client.id, invoice.id, invoice.document_id)
            make_user(s, "boss", "admin")
            make_user(s, "asha", "staff", clients=[a])
            s.commit()
        staff_http = TestClient(app)
        assert sign_in(admin_http, "boss").status_code == 303
        assert sign_in(staff_http, "asha").status_code == 303
        yield app, admin_http, staff_http, ids["Kaveri Hardware"], ids["Other Traders"]
        staff_http.close()


def test_pages_need_a_login_but_health_and_styles_do_not(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", upload_dir=tmp_path / "u",
                        sarvam_api_key="", extractor="local", ocr_engine="tesseract", _env_file=None)
    with TestClient(create_app(settings)) as http:
        for path in ("/", "/dashboard", "/invoices/1", "/admin/users", "/clients/1/export/invoices.csv"):
            resp = http.get(path, follow_redirects=False)
            assert resp.status_code == 303 and resp.headers["location"].startswith("/login"), path
        assert http.post("/clients", data={"name": "x", "gstin": "y"}, follow_redirects=False).status_code == 303
        assert http.get("/health").status_code == 200
        assert http.get("/static/app.css").status_code == 200
        assert "Sign in" in http.get("/login").text
        assert http.get("/?client_id=3", follow_redirects=False).headers["location"] == "/login?next=/%3Fclient_id%3D3" \
            or "next=" in http.get("/?client_id=3", follow_redirects=False).headers["location"]


def test_login_wrong_password_unknown_user_and_lockout(firm):
    app, _, _, _, _ = firm
    with TestClient(app) as http:
        wrong = http.post("/login", data={"username": "asha", "password": "nope"})
        ghost = http.post("/login", data={"username": "nobody", "password": "nope"})
        assert wrong.status_code == ghost.status_code == 401
        assert "username or password is wrong" in wrong.text and "username or password is wrong" in ghost.text
        assert http.get("/", follow_redirects=False).status_code == 303
        for _ in range(4):
            http.post("/login", data={"username": "asha", "password": "nope"})
        locked = http.post("/login", data={"username": "asha", "password": PASSWORD})
        assert locked.status_code == 401 and "Too many failed attempts" in locked.text
    with app.state.sessions() as s:
        failed = s.scalars(select(AuditLog).where(AuditLog.action == "login_failed")).all()
    assert len(failed) >= 5


def test_login_sets_a_protected_cookie_and_only_follows_local_next_links(firm):
    app, _, _, _, _ = firm
    with TestClient(app) as http:
        ok = http.post("/login", data={"username": "boss", "password": PASSWORD, "next": "/dashboard"},
                       follow_redirects=False)
        assert ok.headers["location"] == "/dashboard"
        cookie = ok.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie
    for target in ("https://evil.example", "//evil.example", "\\\\evil"):
        with TestClient(app) as http:
            resp = http.post("/login", data={"username": "boss", "password": PASSWORD, "next": target},
                             follow_redirects=False)
            assert resp.headers["location"] == "/"


def test_logout_and_cross_site_posts(firm):
    app, admin, _, mine, _ = firm
    assert admin.post("/invoices/%d/reopen" % mine[1], headers={"Origin": "https://evil.example"}).status_code == 403
    assert admin.post("/invoices/%d/reopen" % mine[1], headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert admin.post("/logout", follow_redirects=False).headers["location"] == "/login"
    assert admin.get("/", follow_redirects=False).status_code == 303


def test_staff_see_only_their_clients(firm):
    _, admin, staff, (a_id, a_inv, a_doc), (b_id, b_inv, b_doc) = firm
    home = staff.get("/")
    assert "Kaveri Hardware" in home.text and "Other Traders" not in home.text
    assert "Other Traders" in admin.get("/").text
    assert staff.get(f"/?client_id={b_id}").status_code == 404
    assert staff.get(f"/clients/{b_id}/register").status_code == 404
    for path in (f"/invoices/{b_inv}", f"/documents/{b_doc}/file", f"/documents/{b_doc}/pages/1.png",
                 f"/clients/{b_id}/export/invoices.csv", f"/clients/{b_id}/export/tally.xml",
                 f"/clients/{b_id}/export/register.csv"):
        assert staff.get(path).status_code == 404, path
    assert admin.get(f"/invoices/{b_inv}").status_code == 200
    assert staff.get(f"/invoices/{a_inv}").status_code == 200


def test_staff_cannot_change_another_clients_invoice_or_upload_to_it(firm):
    app, _, staff, _, (b_id, b_inv, _) = firm
    for action in ("approve", "reject", "reopen"):
        assert staff.post(f"/invoices/{b_inv}/{action}").status_code == 404
    assert staff.post(f"/invoices/{b_inv}/edit", data={"total": "1"}).status_code == 404
    pdf = b"%PDF-1.4\n"
    assert staff.post(f"/clients/{b_id}/upload", files={"files": ("x.pdf", pdf, "application/pdf")}).status_code == 404
    with app.state.sessions() as s:
        assert s.get(__import__("app.models", fromlist=["Invoice"]).Invoice, b_inv).status == InvoiceStatus.APPROVED
        assert not s.scalars(select(AuditLog).where(AuditLog.action.in_(["approve", "reject", "reopen", "edit_field"]))).all()


def test_the_dashboard_counts_only_the_visible_clients(firm):
    _, admin, staff, _, _ = firm
    assert "Other Traders" not in staff.get("/dashboard").text and "Other Traders" in admin.get("/dashboard").text
    assert "<b>1</b>" in staff.get("/dashboard").text and "<b>2</b>" not in staff.get("/dashboard").text
    assert "<b>2</b>" in admin.get("/dashboard").text


def test_only_administrators_manage_clients_users_and_the_audit_log(firm):
    _, admin, staff, _, _ = firm
    assert staff.post("/clients", data={"name": "New", "gstin": OTHER_BUYER}).status_code == 403
    for path in ("/admin/users", "/admin/audit"):
        assert staff.get(path).status_code == 403 and admin.get(path).status_code == 200
    assert staff.post("/admin/users", data={"username": "x", "full_name": "X", "password": "Abcdefg1"}).status_code == 403
    assert "Add a client" not in staff.get("/").text and "Add a client" in admin.get("/").text


def test_an_administrator_adds_people_and_controls_their_access(firm):
    app, admin, _, (a_id, _, _), (b_id, b_inv, _) = firm
    made = admin.post("/admin/users", data={"username": "ravi", "full_name": "Ravi K", "password": "Abcdefg1",
                                            "role": "staff", "client_ids": [str(b_id)]}, follow_redirects=True)
    assert "Created ravi" in made.text
    with TestClient(app) as ravi:
        assert sign_in(ravi, "ravi", "Abcdefg1").status_code == 303
        assert ravi.get(f"/invoices/{b_inv}").status_code == 200
        assert ravi.get(f"/?client_id={a_id}").status_code == 404
        with app.state.sessions() as s:
            ravi_id = s.scalar(select(User.id).where(User.username == "ravi"))
        admin.post(f"/admin/users/{ravi_id}/clients", data={"client_ids": [str(a_id)]})
        assert ravi.get(f"/invoices/{b_inv}").status_code == 404
        admin.post(f"/admin/users/{ravi_id}/active")
        assert ravi.get("/", follow_redirects=False).status_code == 303
    assert "is taken" in admin.post("/admin/users", data={"username": "RAVI", "full_name": "R", "password": "Abcdefg1"},
                                    follow_redirects=True).text
    assert "at least 8" in admin.post("/admin/users", data={"username": "z", "full_name": "Z", "password": "x"},
                                      follow_redirects=True).text
    with app.state.sessions() as s:
        actions = {a.action for a in s.scalars(select(AuditLog))}
    assert {"user_create", "user_access", "user_active"} <= actions


def test_an_administrator_cannot_deactivate_themselves(firm):
    app, admin, _, _, _ = firm
    with app.state.sessions() as s:
        boss = s.scalar(select(User.id).where(User.username == "boss"))
    assert "cannot deactivate your own" in admin.post(f"/admin/users/{boss}/active", follow_redirects=True).text


def test_changing_the_password_signs_the_user_out_everywhere(firm):
    app, _, staff, _, _ = firm
    bad = staff.post("/account/password", data={"current": "wrong", "new": "Newpass-9", "again": "Newpass-9"},
                     follow_redirects=True)
    assert "current password is wrong" in bad.text
    done = staff.post("/account/password", data={"current": PASSWORD, "new": "Newpass-9", "again": "Newpass-9"},
                      follow_redirects=False)
    assert done.headers["location"].startswith("/login")
    assert TestClient(app).get("/", follow_redirects=False).status_code == 303
    with TestClient(app) as again:
        assert sign_in(again, "asha", "Newpass-9").status_code == 303
        assert sign_in(again, "asha", PASSWORD).status_code == 401


def test_actions_are_logged_against_the_person_who_did_them(firm):
    app, admin, staff, (_, a_inv, _), _ = firm
    staff.post(f"/invoices/{a_inv}/reopen")
    admin.post(f"/invoices/{a_inv}/edit", data={"has_form": "1", "invoice_number": "A/1-fixed"})
    with app.state.sessions() as s:
        users = {u.username: u.id for u in s.scalars(select(User))}
        entries = {(e.action, e.user_id) for e in s.scalars(select(AuditLog).where(AuditLog.entity_id == a_inv))}
    assert ("reopen", users["asha"]) in entries and ("edit_field", users["boss"]) in entries
    page = admin.get(f"/invoices/{a_inv}").text
    assert "Asha" in page and "Boss" in page
    audit = admin.get("/admin/audit?action=edit_field").text
    assert "A/1-fixed" in audit and "Boss" in audit


def test_audit_page_filters_by_client_and_action_and_pages(firm):
    _, admin, _, (a_id, a_inv, _), (b_id, b_inv, _) = firm
    admin.post(f"/invoices/{a_inv}/reopen")
    admin.post(f"/invoices/{b_inv}/reopen")
    mine = admin.get(f"/admin/audit?client_id={a_id}&action=reopen").text
    assert f'href="/invoices/{a_inv}"' in mine and f'href="/invoices/{b_inv}"' not in mine
    assert f'href="/invoices/{b_inv}"' in admin.get(f"/admin/audit?client_id={b_id}").text
    assert "Nothing matches" in admin.get("/admin/audit?action=export").text
    assert admin.get("/admin/audit?page_no=0").status_code == 200
    assert admin.get("/admin/audit?page_no=99").status_code == 200


def pdf_bytes(pages=1, password=None):
    doc = pymupdf.open()
    for n in range(pages):
        doc.new_page().insert_text((72, 72), f"Invoice page {n}")
    kwargs = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password} if password else {}
    return doc.tobytes(**kwargs)


def png_bytes(width, height):
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def strict(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", upload_dir=tmp_path / "uploads",
                        sarvam_api_key="", extractor="local", ocr_engine="tesseract", max_pdf_pages=2,
                        max_image_pixels=1_000_000, _env_file=None)
    app = create_app(settings)
    with TestClient(app) as http:
        with app.state.sessions() as s:
            client = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
            s.add(client)
            s.commit()
            make_user(s)
            client_id = client.id
        sign_in(http)
        yield http, client_id


@pytest.mark.parametrize("name, data, message", [
    ("empty.pdf", b"", "is empty"),
    ("notes.pdf", b"hello world", "is not a PDF, JPEG, PNG, TIFF or WebP"),
    ("page.html", b"<html><script>alert(1)</script></html>", "is not a PDF, JPEG, PNG, TIFF or WebP"),
    ("renamed.pdf", b"MZ\x90\x00 this is an executable", "is not a PDF, JPEG, PNG, TIFF or WebP"),
    ("broken.pdf", b"%PDF-1.4\nnot really a pdf", "is not a readable PDF"),
    ("broken.png", b"\x89PNG\r\n\x1a\n" + b"junk" * 20, "is not a readable image"),
])
def test_bad_files_are_refused_with_a_reason(strict, name, data, message):
    http, client_id = strict
    resp = http.post(f"/clients/{client_id}/upload", files={"files": (name, data, "application/octet-stream")})
    assert message in resp.text and name in resp.text


def test_too_many_pages_locked_pdfs_and_huge_images_are_refused(strict):
    http, client_id = strict
    cases = [("long.pdf", pdf_bytes(3), "has 3 pages; the limit is 2"),
             ("locked.pdf", pdf_bytes(1, password="secret"), "is password protected"),
             ("huge.png", png_bytes(1500, 1500), "pixels; the limit is 1 million pixels")]
    for name, data, message in cases:
        resp = http.post(f"/clients/{client_id}/upload", files={"files": (name, data, "application/octet-stream")})
        assert message in resp.text, name


def test_the_file_type_comes_from_the_bytes_not_the_name(strict):
    http, client_id = strict
    resp = http.post(f"/clients/{client_id}/upload", files={"files": ("invoice.png", pdf_bytes(1), "image/png")})
    assert "is not a" not in resp.text and "limit" not in resp.text


def test_responses_carry_security_headers(firm):
    _, admin, _, _, _ = firm
    headers = admin.get("/").headers
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "SAMEORIGIN"
    assert headers["cache-control"] == "no-store"

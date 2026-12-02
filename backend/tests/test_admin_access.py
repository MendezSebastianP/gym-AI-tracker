from sqlalchemy.orm import sessionmaker

from app.auth import create_access_token, get_password_hash
from app.models.user import User
from tests.conftest import register_and_login


def _promote_user(db_engine, email: str) -> None:
    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    with Session() as db:
        user = db.query(User).filter(User.email == email).first()
        assert user is not None
        user.is_admin = True
        db.commit()


def test_non_admin_is_blocked_from_admin_routes(client):
    headers = register_and_login(client)

    assert client.get("/api/admin/users", headers=headers).status_code == 403
    assert client.get("/api/admin/ai/report", headers=headers).status_code == 403
    assert client.post(
        "/api/admin/exercises",
        json={"name": "Forbidden Exercise"},
        headers=headers,
    ).status_code == 403


def test_admin_can_access_admin_routes(client, db_engine):
    email = "admin@example.com"
    headers = register_and_login(client, email=email)
    _promote_user(db_engine, email)

    users_resp = client.get("/api/admin/users", headers=headers)
    assert users_resp.status_code == 200
    assert any(user["email"] == email for user in users_resp.json())

    report_resp = client.get("/api/admin/ai/report", headers=headers)
    assert report_resp.status_code == 200


def test_admin_email_allowlist_promotes_user_on_auth_me(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "owner@example.com")
    headers = register_and_login(client, email="owner@example.com")

    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 200
    assert response.json()["is_admin"] is True


# ── Regression: admin allowlist must not be claimable with a case variant ──

def test_case_variant_of_admin_email_cannot_register(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "owner@example.com")
    register_and_login(client, email="owner@example.com")

    for variant in ("Owner@example.com", "OWNER@EXAMPLE.COM", " owner@Example.com"):
        r = client.post("/api/auth/register", json={"email": variant, "password": "password123"})
        assert r.status_code == 400, variant
        assert "already registered" in r.json()["detail"].lower()


def test_case_variant_account_is_not_promoted_to_admin(client, db_engine, monkeypatch):
    """A legacy row whose stored email only matches the allowlist case-insensitively
    must not become admin (promotion requires an exact match on the stored email)."""
    monkeypatch.setenv("ADMIN_EMAILS", "owner@example.com")
    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    with Session() as db:
        db.add(User(email="Owner@example.com", password_hash=get_password_hash("x"), currency=10))
        db.commit()
    token = create_access_token(data={"sub": "Owner@example.com"})
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["is_admin"] is False
    assert client.get("/api/admin/users", headers=headers).status_code == 403


def test_register_stores_normalized_email_and_login_is_case_insensitive(client, db_engine):
    r = client.post("/api/auth/register", json={"email": "Mixed.Case@Example.com", "password": "password123"})
    assert r.status_code == 200

    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    with Session() as db:
        emails = [u.email for u in db.query(User).all()]
    assert emails == ["mixed.case@example.com"]

    for login_email in ("mixed.case@example.com", "MIXED.CASE@EXAMPLE.COM", " Mixed.Case@example.com "):
        r = client.post("/api/auth/login", json={"email": login_email, "password": "password123"})
        assert r.status_code == 200, login_email

"""Who is signed in, and which clients they may see."""

from urllib.parse import quote, urlparse

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import COOKIE, token_user_id, token_valid
from app.models import Client, User, UserClient, UserRole

PUBLIC_PATHS = {"/login", "/health"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class LoginRequired(Exception):
    def __init__(self, next_url: str = "/"):
        self.next_url = next_url


def authenticate(request: Request) -> None:
    """Runs before every route: sets request.state.user, or sends the visitor to the login page."""
    cross_site = request.headers.get("sec-fetch-site") == "cross-site"
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and (
            cross_site or (origin and urlparse(origin).netloc != request.headers.get("host"))):
        raise HTTPException(403, "Cross-site form posts are not accepted.")
    request.state.user = None
    if request.url.path in PUBLIC_PATHS:
        return

    token = request.cookies.get(COOKIE)
    user_id = token_user_id(token)
    user = None
    if user_id is not None:
        with request.app.state.sessions() as session:
            user = session.get(User, user_id)
    if user is None or not token_valid(request.app.state.secret, token, user):
        target = request.url.path + ("?" + request.url.query if request.url.query else "")
        raise LoginRequired(target if request.method == "GET" else "/")
    request.state.user = user


def login_redirect_url(next_url: str) -> str:
    return "/login" + (f"?next={quote(next_url, safe='/')}" if next_url not in ("", "/") else "")


def safe_next(target: str | None) -> str:
    """Only paths on this site; never an address that sends the user elsewhere after login."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


def is_admin(user: User) -> bool:
    return user.role == UserRole.ADMIN


def client_ids_for(session: Session, user: User) -> list[int] | None:
    """Ids of the clients the user may see; None means every client (administrators)."""
    if is_admin(user):
        return None
    return list(session.scalars(select(UserClient.client_id).where(UserClient.user_id == user.id)))


def visible_clients(session: Session, user: User) -> list[Client]:
    query = select(Client).order_by(Client.name)
    ids = client_ids_for(session, user)
    if ids is not None:
        query = query.where(Client.id.in_(ids))
    return list(session.scalars(query))


def client_for(session: Session, user: User, client_id: int) -> Client:
    """The client, or 404: a client the user may not see looks the same as one that does not exist."""
    client = session.get(Client, client_id)
    if client is None or (not is_admin(user) and client_id not in (client_ids_for(session, user) or [])):
        raise HTTPException(404, "Client not found")
    return client

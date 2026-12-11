"""Login, logout, the user's own account, and the administrator pages (users, client access, audit log)."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import is_admin, safe_next
from app.accounts import COOKIE, MIN_PASSWORD, LoginThrottle, check_login, hash_password, make_token, password_problem, \
    verify_password
from app.models import AuditLog, Client, User, UserClient, UserRole

PAGE_SIZE = 100


def _log(session: Session, action: str, user: User | None, target: User | None = None, note: str | None = None,
         field: str | None = None) -> None:
    session.add(AuditLog(user_id=user.id if user else None, action=action, entity_type="user",
                         entity_id=(target or user).id if (target or user) else None, field=field, new_value=note))


def add_admin_routes(app, templates, SessionDep, rail_context) -> None:
    app.state.throttle = LoginThrottle()

    def need_admin(request: Request) -> User:
        user = request.state.user
        if not is_admin(user):
            raise HTTPException(403, "Only an administrator can open this page.")
        return user

    def page(request: Request, session: Session, template: str, **context):
        return templates.TemplateResponse(
            request, template, {**rail_context(session, request.state.user, None), **context})

    def back(path: str, **message: str) -> RedirectResponse:
        return RedirectResponse(path + ("?" + urlencode(message) if message else ""), status_code=303)

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, next: str = "/", notice: str | None = None):
        return templates.TemplateResponse(request, "login.html", {"next": safe_next(next), "notice": notice})

    @app.post("/login")
    def login(request: Request, session: SessionDep, username: Annotated[str, Form()], password: Annotated[str, Form()],
              next: Annotated[str, Form()] = "/"):
        name = username.strip().lower()
        key = f"{request.client.host if request.client else '-'}|{name}"
        throttle: LoginThrottle = request.app.state.throttle

        def refuse(message: str) -> HTMLResponse:
            return templates.TemplateResponse(request, "login.html", {"next": safe_next(next), "error": message,
                                                                     "username": username}, status_code=401)

        if throttle.blocked(key):
            return refuse("Too many failed attempts. Wait a few minutes and try again.")
        user = session.scalar(select(User).where(func.lower(User.username) == name))
        if not check_login(user, password):
            throttle.failed(key)
            session.add(AuditLog(action="login_failed", entity_type="user", entity_id=user.id if user else None,
                                 new_value=name[:64]))
            session.commit()
            return refuse("The username or password is wrong.")
        throttle.succeeded(key)
        _log(session, "login", user)
        session.commit()
        settings = request.app.state.settings
        response = RedirectResponse(safe_next(next), status_code=303)
        response.set_cookie(COOKIE, make_token(request.app.state.secret, user, settings.session_hours),
                            max_age=settings.session_hours * 3600, httponly=True, samesite="lax",
                            secure=settings.cookie_secure)
        return response

    @app.post("/logout")
    def logout(request: Request, session: SessionDep):
        _log(session, "logout", request.state.user)
        session.commit()
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE)
        return response

    @app.get("/account", response_class=HTMLResponse)
    def account(request: Request, session: SessionDep, error: str | None = None, notice: str | None = None):
        return page(request, session, "account.html", error=error, notice=notice)

    @app.post("/account/password")
    def change_password(request: Request, session: SessionDep, current: Annotated[str, Form()],
                        new: Annotated[str, Form()], again: Annotated[str, Form()]):
        user = session.get(User, request.state.user.id)
        if not verify_password(current, user.password_hash):
            return back("/account", error="The current password is wrong.")
        if new != again:
            return back("/account", error="The two new passwords differ.")
        if problem := password_problem(new):
            return back("/account", error=problem)
        user.password_hash = hash_password(new)
        _log(session, "password_change", user)
        session.commit()
        response = back("/login", notice="Password changed. Sign in with the new one.")
        response.delete_cookie(COOKIE)
        return response

    @app.get("/admin/users", response_class=HTMLResponse)
    def users(request: Request, session: SessionDep, error: str | None = None, notice: str | None = None):
        need_admin(request)
        people = session.scalars(select(User).order_by(User.username)).all()
        access: dict[int, set[int]] = {}
        for link in session.scalars(select(UserClient)):
            access.setdefault(link.user_id, set()).add(link.client_id)
        clients = session.scalars(select(Client).order_by(Client.name)).all()
        return page(request, session, "users.html", people=people, access=access, all_clients=clients,
                    error=error, notice=notice, min_password=MIN_PASSWORD)

    def set_access(session: Session, user: User, client_ids: list[str]) -> None:
        wanted = {int(c) for c in client_ids if c.isdigit()}
        wanted &= set(session.scalars(select(Client.id)))
        session.query(UserClient).filter(UserClient.user_id == user.id).delete()
        session.add_all(UserClient(user_id=user.id, client_id=c) for c in wanted)

    @app.post("/admin/users")
    async def create_user(request: Request, session: SessionDep):
        admin = need_admin(request)
        form = await request.form()
        username = str(form.get("username", "")).strip().lower()
        full_name = str(form.get("full_name", "")).strip()
        password = str(form.get("password", ""))
        role = UserRole.ADMIN if form.get("role") == "admin" else UserRole.STAFF
        if not username or not full_name:
            return back("/admin/users", error="Enter a username and a full name.")
        if not username.replace(".", "").replace("_", "").replace("-", "").isalnum() or len(username) > 64:
            return back("/admin/users", error="Usernames use letters, digits, dot, dash and underscore.")
        if problem := password_problem(password):
            return back("/admin/users", error=problem)
        if session.scalar(select(User).where(func.lower(User.username) == username)):
            return back("/admin/users", error=f"The username {username} is taken.")
        user = User(username=username, full_name=full_name[:120], password_hash=hash_password(password), role=role)
        session.add(user)
        session.flush()
        set_access(session, user, form.getlist("client_ids"))
        _log(session, "user_create", admin, user, f"{role} {username}")
        session.commit()
        return back("/admin/users", notice=f"Created {username}.")

    def target(session: Session, user_id: int) -> User:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        return user

    @app.post("/admin/users/{user_id}/clients")
    async def update_access(request: Request, session: SessionDep, user_id: int):
        admin = need_admin(request)
        user = target(session, user_id)
        form = await request.form()
        set_access(session, user, form.getlist("client_ids"))
        _log(session, "user_access", admin, user, "client access changed")
        session.commit()
        return back("/admin/users", notice=f"Saved the clients {user.username} can see.")

    @app.post("/admin/users/{user_id}/active")
    def toggle_active(request: Request, session: SessionDep, user_id: int):
        admin = need_admin(request)
        user = target(session, user_id)
        if user.id == admin.id:
            return back("/admin/users", error="You cannot deactivate your own account.")
        user.is_active = not user.is_active
        _log(session, "user_active", admin, user, "active" if user.is_active else "deactivated")
        session.commit()
        return back("/admin/users", notice=f"{user.username} is now {'active' if user.is_active else 'deactivated'}.")

    @app.post("/admin/users/{user_id}/password")
    def reset_password(request: Request, session: SessionDep, user_id: int, password: Annotated[str, Form()]):
        admin = need_admin(request)
        user = target(session, user_id)
        if problem := password_problem(password):
            return back("/admin/users", error=problem)
        user.password_hash = hash_password(password)
        _log(session, "password_reset", admin, user)
        session.commit()
        return back("/admin/users", notice=f"New password set for {user.username}.")

    @app.get("/admin/audit", response_class=HTMLResponse)
    def audit(request: Request, session: SessionDep, client_id: int | None = None, action: str = "", page_no: int = 1):
        need_admin(request)
        query = select(AuditLog)
        if client_id:
            query = query.where(AuditLog.client_id == client_id)
        if action:
            query = query.where(AuditLog.action == action)
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        page_no = max(1, page_no)
        entries = session.scalars(query.order_by(AuditLog.at.desc(), AuditLog.id.desc())
                                  .limit(PAGE_SIZE).offset((page_no - 1) * PAGE_SIZE)).all()
        names = {u.id: u.full_name for u in session.scalars(select(User))}
        client_names = {c.id: c.name for c in session.scalars(select(Client))}
        actions = list(session.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action)))
        return page(request, session, "audit.html", entries=entries, names=names, client_names=client_names,
                    actions=actions, action=action, client_filter=client_id, page_no=page_no, total=total,
                    page_size=PAGE_SIZE, all_clients=list(client_names.items()))

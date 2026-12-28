from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime, time
from decimal import Decimal, ROUND_HALF_UP
import os
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlsplit

import uvicorn
from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload
from starlette.middleware.sessions import SessionMiddleware

from bugalter.auth import csrf_token, current_user, hash_password, session_secret, valid_csrf, verify_password
from bugalter.audit import document_snapshot, is_admin, record
from bugalter.db import SessionLocal, get_session, init_db
from bugalter.i18n import LOCALES, account_name, item_name, org_name, reload_locales, t
from bugalter.models import Account, AuditLog, CashFlowArticle, Counterparty, Document, DocumentLine, Employee, FuelReceipt, LedgerEntry, Nomenclature, Organization, PayrollAccrual, User, Warehouse
from bugalter.money import format_money, format_qty, parse_money, split_vat
from bugalter.posting import PostingError, QTY_SCALE, account_balance, account_turnover, next_number, post, recalc_document, unpost
from bugalter.seed import seed_if_empty
from bugalter.stock import recent_moves, stock_map, stock_report
from bugalter.migration import migrate_legacy_sqlite
from bugalter.xlsx import workbook
from bugalter.docx import document as make_docx

HERE = Path(__file__).parent
DOC_TYPES = ("sale", "purchase", "invoice", "cash_in", "cash_out", "bank_in", "bank_out", "expense", "other_expense", "salary", "salary_payment")
LINE_TYPES = {"sale", "purchase", "invoice"}
ACCOUNTING_ROLES = {"admin", "chief", "accountant"}
PAYROLL_DOC_TYPES = {"salary", "salary_payment"}
EXPENSE_ACCOUNT_CODES = {"9410", "9430"}
_login_failures: dict[str, list[float]] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    reload_locales()
    init_db()
    migrate_legacy_sqlite()
    with SessionLocal() as session:
        seed_if_empty(session)
    yield


app = FastAPI(title="Soloist Project", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret(),
    same_site="strict",
    https_only=os.environ.get("BUGALTER_HTTPS", "0") == "1",
    max_age=8 * 60 * 60,
)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=str(HERE / "templates"))
templates.env.globals.update(
    t=t,
    money=format_money,
    qty=format_qty,
    account_name=account_name,
    item_name=item_name,
    org_name=org_name,
    locales=LOCALES,
)


def locale_of(user: User | None, request: Request) -> str:
    loc = (user.locale if user else None) or request.session.get("locale") or "ru"
    return loc if loc in LOCALES else "ru"


def render(request: Request, name: str, session: Session, user: User | None, **ctx):
    loc = locale_of(user, request)
    org = session.scalar(select(Organization).limit(1))
    return templates.TemplateResponse(
        request,
        name,
        {
            "request": request,
            "user": user,
            "loc": loc,
            "org": org,
            "flash": request.session.pop("flash", None),
            "error": request.session.pop("error", None),
            "csrf_token": csrf_token(request),
            "doc_types": DOC_TYPES,
            **ctx,
        },
    )


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    if request.method == "POST":
        try:
            form = await request.form()
            submitted = form.get("csrf_token") or request.headers.get("x-csrf-token")
        except Exception:
            submitted = request.headers.get("x-csrf-token")
        if not valid_csrf(request, str(submitted) if submitted else None):
            return PlainTextResponse("CSRF validation failed", status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if os.environ.get("BUGALTER_HTTPS", "0") == "1":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def login_redirect() -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)


def require_user(request: Request, session: Session) -> User | None:
    return current_user(request, session)


def require_admin(request: Request, session: Session) -> User | None:
    user = require_user(request, session)
    return user if is_admin(user) else None


def require_accounting(request: Request, session: Session) -> User | None:
    """Access for sensitive HR/payroll registers."""
    user = require_user(request, session)
    return user if user and user.role in ACCOUNTING_ROLES else None


def can_post(user: User, doc_type: str) -> bool:
    return user.role in ACCOUNTING_ROLES


def can_view_document(user: User, doc: Document) -> bool:
    return doc.doc_type not in PAYROLL_DOC_TYPES or user.role in ACCOUNTING_ROLES


def flash_error(request: Request, user: User | None, exc: Exception) -> None:
    loc = locale_of(user, request)
    if isinstance(exc, PostingError):
        request.session["error"] = t(loc, exc.key, **exc.kwargs)
    else:
        request.session["error"] = t(loc, str(exc))


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, session: Session = Depends(get_session)):
    user = current_user(request, session)
    if user:
        return RedirectResponse("/", status_code=303)
    return render(request, "login.html", session, None)


@app.post("/login")
def login(
    request: Request,
    username: str = Form(),
    password: str = Form(),
    session: Session = Depends(get_session),
):
    client_ip = request.client.host if request.client else "unknown"
    now = monotonic()
    recent = [stamp for stamp in _login_failures.get(client_ip, []) if now - stamp < 600]
    if len(recent) >= 8:
        request.session["error"] = "auth.rate_limited"
        return RedirectResponse("/login", status_code=303)
    user = session.scalar(select(User).where(User.username == username.strip()))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        recent.append(now)
        _login_failures[client_ip] = recent
        request.session["error"] = "auth.error"
        return RedirectResponse("/login", status_code=303)
    _login_failures.pop(client_ip, None)
    request.session["user_id"] = user.id
    request.session["locale"] = user.locale
    record(session, request, user, "login", "user", user.id, new_value={"username": user.username})
    session.commit()
    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/locale/{code}")
def set_locale(code: str, request: Request, session: Session = Depends(get_session)):
    if code not in LOCALES:
        return RedirectResponse(request.headers.get("referer") or "/", status_code=303)
    request.session["locale"] = code
    user = current_user(request, session)
    if user:
        user.locale = code
        session.commit()
    referer = urlsplit(request.headers.get("referer") or "")
    target = referer.path or "/"
    if referer.netloc and referer.netloc != request.url.netloc:
        target = "/"
    if referer.query:
        target += "?" + referer.query
    return RedirectResponse(target, status_code=303)


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    docs = session.scalars(select(Document).options(joinedload(Document.counterparty)).order_by(Document.id.desc()).limit(12)).unique().all()
    cards = {
        "cash": account_balance(session, "1010"),
        "bank": account_balance(session, "1030"),
        "receivable": account_balance(session, "4010"),
        "payable": account_balance(session, "6010"),
        "revenue": account_balance(session, "9010"),
    }
    revenue_account = session.scalar(select(Account).where(Account.code == "9010"))
    income_total = account_turnover(session, revenue_account.id)[1] if revenue_account else 0
    expense_total = 0
    for code in ("9110", "9410", "9430"):
        expense_account = session.scalar(select(Account).where(Account.code == code))
        if expense_account:
            expense_total += account_turnover(session, expense_account.id)[0]
    cards.update({"income_total": income_total, "expense_total": expense_total, "result": income_total - expense_total})
    return render(request, "dashboard.html", session, user, docs=docs, cards=cards)


@app.get("/accounts", response_class=HTMLResponse)
def accounts_page(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    accounts = session.scalars(select(Account).order_by(Account.code)).all()
    return render(request, "accounts.html", session, user, accounts=accounts)


@app.get("/accounts/{code}", response_class=HTMLResponse)
def account_card(code: str, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    acc = session.scalar(select(Account).where(Account.code == code))
    if not acc:
        return RedirectResponse("/accounts", status_code=303)
    entries = session.scalars(
        select(LedgerEntry)
        .options(joinedload(LedgerEntry.document), joinedload(LedgerEntry.debit), joinedload(LedgerEntry.credit))
        .where(or_(LedgerEntry.debit_id == acc.id, LedgerEntry.credit_id == acc.id))
        .order_by(LedgerEntry.id)
    ).unique().all()
    dt, ct = account_turnover(session, acc.id)
    return render(request, "account_card.html", session, user, account=acc, entries=entries, debit=dt, credit=ct)


@app.get("/counterparties", response_class=HTMLResponse)
def counterparties_page(request: Request, q: str = "", session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    query = q.strip()
    stmt = select(Counterparty)
    if query:
        pattern = f"%{query}%"
        stmt = stmt.where(or_(Counterparty.name.ilike(pattern), Counterparty.inn.ilike(pattern)))
    rows = session.scalars(stmt.order_by(Counterparty.name)).all()
    return render(request, "counterparties.html", session, user, rows=rows, search=query)


@app.post("/counterparties")
def create_counterparty(
    request: Request,
    name: str = Form(),
    inn: str = Form(""),
    kind: str = Form("both"),
    phone: str = Form(""),
    session: Session = Depends(get_session),
):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    normalized_inn = re.sub(r"\D", "", inn)
    if normalized_inn and len(normalized_inn) not in {9, 14}:
        request.session["error"] = "error.inn_format"
        return RedirectResponse("/counterparties", status_code=303)
    counterparty = Counterparty(name=name.strip(), inn=normalized_inn, kind=kind, phone=phone.strip())
    session.add(counterparty)
    session.flush()
    record(session, request, user, "create", "counterparty", counterparty.id,
           new_value={"name": counterparty.name, "inn": counterparty.inn, "kind": counterparty.kind})
    session.commit()
    request.session["flash"] = "flash.created"
    return RedirectResponse("/counterparties", status_code=303)


@app.get("/goods", response_class=HTMLResponse)
def goods_page(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    rows = session.scalars(select(Nomenclature).order_by(Nomenclature.sku)).all()
    return render(request, "goods.html", session, user, rows=rows, stock=stock_map(session))


@app.post("/goods")
def create_good(
    request: Request,
    sku: str = Form(""),
    name_ru: str = Form(),
    name_uz: str = Form(""),
    name_uz_cyrl: str = Form(""),
    unit: str = Form("шт"),
    price: str = Form("0"),
    session: Session = Depends(get_session),
):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    ru = name_ru.strip()
    item = Nomenclature(
            sku=sku.strip(),
            name_ru=ru,
            name_uz=name_uz.strip() or ru,
            name_uz_cyrl=name_uz_cyrl.strip() or ru,
            unit=unit.strip() or "шт",
            sale_price_tiyin=parse_money(price),
        )
    session.add(item)
    session.flush()
    record(session, request, user, "create", "nomenclature", item.id,
           new_value={"name_ru": item.name_ru, "sku": item.sku, "unit": item.unit})
    session.commit()
    request.session["flash"] = "flash.created"
    return RedirectResponse("/goods", status_code=303)


@app.post("/api/nomenclature")
def quick_create_good(
    request: Request,
    name_ru: str = Form(),
    name_uz: str = Form(""),
    name_uz_cyrl: str = Form(""),
    sku: str = Form(""),
    unit: str = Form("шт"),
    price: str = Form("0"),
    session: Session = Depends(get_session),
):
    """Create a product without leaving an open document form."""
    user = require_user(request, session)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    name = name_ru.strip()
    if not name:
        return JSONResponse({"error": "name_required"}, status_code=400)
    item = Nomenclature(sku=sku.strip(), name_ru=name, name_uz=name_uz.strip() or name,
                        name_uz_cyrl=name_uz_cyrl.strip() or name, unit=unit.strip() or "шт",
                        sale_price_tiyin=parse_money(price))
    session.add(item)
    session.flush()
    record(session, request, user, "create", "nomenclature", item.id, new_value={"name_ru": item.name_ru, "sku": item.sku})
    session.commit()
    return JSONResponse({"id": item.id, "name": item.name_ru, "price": f"{item.sale_price_tiyin / 100:.2f}", "unit": item.unit})


@app.post("/api/cash-flow-articles")
def quick_create_article(
    request: Request,
    name_ru: str = Form(),
    name_uz: str = Form(""),
    name_uz_cyrl: str = Form(""),
    code: str = Form(""),
    account_code: str = Form("9410"),
    session: Session = Depends(get_session),
):
    """Create an expense article inline and return it for the current form."""
    user = require_accounting(request, session)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    name = name_ru.strip()
    if not name:
        return JSONResponse({"error": "name_required"}, status_code=400)
    normalized_account = account_code.strip() or "9410"
    if normalized_account not in EXPENSE_ACCOUNT_CODES:
        return JSONResponse({"error": "invalid_expense_account"}, status_code=400)
    normalized = (code.strip().upper().replace(" ", "_") or "EXPENSE")
    base = normalized
    suffix = 2
    while session.scalar(select(CashFlowArticle).where(CashFlowArticle.code == normalized)):
        normalized = f"{base}_{suffix}"
        suffix += 1
    article = CashFlowArticle(code=normalized, name_ru=name, name_uz=name_uz.strip() or name,
                              name_uz_cyrl=name_uz_cyrl.strip() or name,
                              account_code=normalized_account)
    session.add(article)
    session.flush()
    record(session, request, user, "create", "cash_flow_article", article.id, new_value={"code": article.code, "name_ru": article.name_ru})
    session.commit()
    return JSONResponse({"id": article.id, "code": article.code, "name": article.name_ru})


@app.get("/fuel", response_class=HTMLResponse)
def fuel_page(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    receipts = session.scalars(
        select(FuelReceipt)
        .options(joinedload(FuelReceipt.document), joinedload(FuelReceipt.created_by))
        .order_by(FuelReceipt.receipt_date.desc(), FuelReceipt.id.desc())
        .limit(200)
    ).unique().all()
    return render(request, "fuel.html", session, user, receipts=receipts, today=date.today().isoformat())


@app.post("/fuel")
def create_fuel_receipt(
    request: Request,
    receipt_date: str = Form(),
    vehicle: str = Form(),
    station: str = Form(""),
    receipt_number: str = Form(""),
    fuel_type: str = Form("АИ-92"),
    liters: str = Form(),
    price: str = Form(),
    odometer: str = Form(""),
    note: str = Form(""),
    session: Session = Depends(get_session),
):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    try:
        day = datetime.strptime(receipt_date, "%Y-%m-%d").date()
        liters_dec = Decimal(liters.replace(",", ".").strip()).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        price_dec = Decimal(price.replace(",", ".").strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (ValueError, ArithmeticError):
        request.session["error"] = "error.fuel_numbers"
        return RedirectResponse("/fuel", status_code=303)
    if not vehicle.strip() or liters_dec <= 0 or price_dec < 0:
        request.session["error"] = "error.fuel_required"
        return RedirectResponse("/fuel", status_code=303)
    total_dec = (liters_dec * price_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_tiyin = int(total_dec * 100)
    article = session.scalar(select(CashFlowArticle).where(CashFlowArticle.code == "FUEL", CashFlowArticle.is_active.is_(True)))
    if not article:
        request.session["error"] = "error.no_fuel_article"
        return RedirectResponse("/fuel", status_code=303)
    details = f"Бензин {fuel_type.strip() or 'топливо'}: {liters_dec} л × {price_dec} сум"
    if station.strip():
        details += f", АЗС: {station.strip()}"
    if receipt_number.strip():
        details += f", чек №{receipt_number.strip()}"
    if note.strip():
        details += f". {note.strip()}"
    doc = Document(doc_type="other_expense", number=next_number(session, "other_expense"), doc_date=day,
                   amount_tiyin=total_tiyin, article_id=article.id, comment=details, created_by_id=user.id)
    session.add(doc)
    session.flush()
    try:
        post(session, doc, user=user)
        receipt = FuelReceipt(document_id=doc.id, receipt_date=day, vehicle=vehicle.strip(), station=station.strip(),
                              receipt_number=receipt_number.strip(), fuel_type=fuel_type.strip() or "АИ-92",
                              liters_milli=int(liters_dec * 1000), price_tiyin=int(price_dec * 100),
                              total_tiyin=total_tiyin, odometer=int(odometer) if odometer.strip() else None,
                              note=note.strip(), created_by_id=user.id)
        session.add(receipt)
        session.flush()
        record(session, request, user, "create", "fuel_receipt", receipt.id,
               new_value={"vehicle": receipt.vehicle, "liters": str(liters_dec), "total_tiyin": total_tiyin, "document_id": doc.id})
        record(session, request, user, "post", "document", doc.id, new_value=document_snapshot(doc))
        session.commit()
        request.session["flash"] = "flash.fuel_created"
    except (PostingError, ValueError) as exc:
        session.rollback()
        flash_error(request, user, exc)
    return RedirectResponse("/fuel", status_code=303)


@app.get("/employees", response_class=HTMLResponse)
def employees_page(request: Request, session: Session = Depends(get_session)):
    user = require_accounting(request, session)
    if not user:
        return login_redirect()
    employees = session.scalars(select(Employee).order_by(Employee.status.desc(), Employee.full_name)).all()
    return render(request, "employees.html", session, user, employees=employees)


@app.post("/employees")
def create_employee(
    request: Request,
    full_name: str = Form(),
    position: str = Form(""),
    phone: str = Form(""),
    pinfl: str = Form(""),
    hire_date: str = Form(""),
    salary: str = Form("0"),
    session: Session = Depends(get_session),
):
    user = require_accounting(request, session)
    if not user:
        return login_redirect()
    name = full_name.strip()
    if not name:
        request.session["error"] = "error.employee_name"
        return RedirectResponse("/employees", status_code=303)
    try:
        hired = datetime.strptime(hire_date, "%Y-%m-%d").date() if hire_date else None
        salary_tiyin = parse_money(salary)
    except (TypeError, ValueError):
        request.session["error"] = "error.employee_numbers"
        return RedirectResponse("/employees", status_code=303)
    if salary_tiyin < 0:
        request.session["error"] = "error.employee_numbers"
        return RedirectResponse("/employees", status_code=303)
    employee = Employee(full_name=name, position=position.strip(), phone=phone.strip(), pinfl=pinfl.strip(), hire_date=hired, salary_tiyin=salary_tiyin)
    session.add(employee)
    session.flush()
    record(session, request, user, "create", "employee", employee.id, new_value={"full_name": name, "position": position.strip()})
    session.commit()
    request.session["flash"] = "flash.created"
    return RedirectResponse("/employees", status_code=303)


@app.get("/payroll", response_class=HTMLResponse)
def payroll_page(request: Request, session: Session = Depends(get_session)):
    user = require_accounting(request, session)
    if not user:
        return login_redirect()
    accruals = session.scalars(select(PayrollAccrual).options(joinedload(PayrollAccrual.employee), joinedload(PayrollAccrual.document)).order_by(PayrollAccrual.period.desc(), PayrollAccrual.id.desc()).limit(100)).unique().all()
    employees = session.scalars(select(Employee).where(Employee.status == "active").order_by(Employee.full_name)).all()
    return render(request, "payroll.html", session, user, employees=employees, accruals=accruals, today=date.today().isoformat())


@app.post("/payroll/accrue")
def accrue_payroll(
    request: Request,
    employee_id: int = Form(),
    period: str = Form(),
    bonus: str = Form("0"),
    deduction: str = Form("0"),
    session: Session = Depends(get_session),
):
    user = require_accounting(request, session)
    if not user:
        return login_redirect()
    employee = session.get(Employee, employee_id)
    if not employee or employee.status != "active":
        request.session["error"] = "error.no_employee"
        return RedirectResponse("/payroll", status_code=303)
    try:
        period_date = datetime.strptime(period, "%Y-%m").date().replace(day=1)
        bonus_tiyin = parse_money(bonus)
        deduction_tiyin = parse_money(deduction)
    except (TypeError, ValueError):
        request.session["error"] = "error.payroll_numbers"
        return RedirectResponse("/payroll", status_code=303)
    if session.scalar(select(PayrollAccrual).where(PayrollAccrual.employee_id == employee.id, PayrollAccrual.period == period_date)):
        request.session["error"] = "error.payroll_exists"
        return RedirectResponse("/payroll", status_code=303)
    if bonus_tiyin < 0 or deduction_tiyin < 0 or employee.salary_tiyin < 0:
        request.session["error"] = "error.payroll_numbers"
        return RedirectResponse("/payroll", status_code=303)
    net_tiyin = employee.salary_tiyin + bonus_tiyin - deduction_tiyin
    if net_tiyin <= 0:
        request.session["error"] = "error.payroll_amount"
        return RedirectResponse("/payroll", status_code=303)
    doc = Document(doc_type="salary", number=next_number(session, "salary"), doc_date=period_date, amount_tiyin=net_tiyin, employee_id=employee.id, created_by_id=user.id, comment=f"Начисление заработной платы за {period} сотруднику {employee.full_name}")
    session.add(doc)
    session.flush()
    try:
        post(session, doc, user=user)
        accrual = PayrollAccrual(employee_id=employee.id, period=period_date, base_tiyin=employee.salary_tiyin, bonus_tiyin=bonus_tiyin, deduction_tiyin=deduction_tiyin, net_tiyin=net_tiyin, document_id=doc.id, created_by_id=user.id)
        session.add(accrual)
        record(session, request, user, "create", "payroll", doc.id, new_value={"employee_id": employee.id, "period": period, "net_tiyin": net_tiyin})
        session.commit()
        request.session["flash"] = "flash.payroll_posted"
    except (PostingError, ValueError) as exc:
        session.rollback()
        flash_error(request, user, exc)
    return RedirectResponse("/payroll", status_code=303)


def _daily_data(day: date, session: Session):
    docs = session.scalars(
        select(Document)
        .options(joinedload(Document.counterparty), joinedload(Document.employee), joinedload(Document.posted_by))
        .where(Document.doc_date == day)
        .order_by(Document.id)
    ).unique().all()
    start = datetime.combine(day, time.min)
    end = datetime.combine(day, time.max)
    logs = session.scalars(
        select(AuditLog).options(joinedload(AuditLog.user)).where(AuditLog.created_at >= start, AuditLog.created_at <= end).order_by(AuditLog.id)
    ).unique().all()
    total = sum(d.amount_tiyin for d in docs if d.status == "posted")
    return docs, logs, total


def _requested_day(raw: str | None) -> date:
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date() if raw else date.today()
    except ValueError:
        return date.today()


@app.get("/reports/day", response_class=HTMLResponse)
def daily_report(request: Request, day: str | None = None, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    selected = _requested_day(day)
    docs, logs, total = _daily_data(selected, session)
    return render(request, "daily.html", session, user, docs=docs, logs=logs, total=total, selected_date=selected.isoformat())


def _daily_export_rows(selected: date, session: Session) -> list[list[object]]:
    docs, logs, _ = _daily_data(selected, session)
    rows: list[list[object]] = [["Документы", "Дата", "Тип", "Номер", "Статус", "Контрагент / сотрудник", "Сумма UZS", "Комментарий", "Провёл"]]
    for doc in docs:
        owner = doc.counterparty.name if doc.counterparty else (doc.employee.full_name if doc.employee else "")
        rows.append(["Документ", doc.doc_date.isoformat(), doc.doc_type, doc.number, doc.status, owner, doc.amount_tiyin / 100, doc.comment, doc.posted_by.full_name if doc.posted_by else ""])
    rows.append([])
    rows.append(["Аудит", "Время", "Действие", "Объект", "Пользователь", "IP", "User-Agent"])
    for log in logs:
        rows.append(["Аудит", log.created_at.strftime("%H:%M:%S"), log.action, f"{log.entity_type} #{log.entity_id or ''}", log.user.full_name if log.user else "", log.ip_address, log.user_agent])
    return rows


@app.get("/reports/day.xlsx")
def daily_xlsx(request: Request, day: str | None = None, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    selected = _requested_day(day)
    return _xlsx_response(f"bugalter-day-{selected.isoformat()}.xlsx", _daily_export_rows(selected, session), "Daily archive")


@app.get("/reports/day.docx")
def daily_docx(request: Request, day: str | None = None, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    selected = _requested_day(day)
    docs, logs, total = _daily_data(selected, session)
    rows: list[list[object]] = [["Дата", "Номер", "Тип", "Статус", "Сумма", "Комментарий"]]
    for doc in docs:
        rows.append([doc.doc_date.isoformat(), doc.number, doc.doc_type, doc.status, format_money(doc.amount_tiyin, locale_of(user, request)), doc.comment])
    rows.append([])
    rows.append(["Время", "Действие", "Объект", "Пользователь", "IP"])
    for log in logs:
        rows.append([log.created_at.strftime("%H:%M:%S"), log.action, f"{log.entity_type} #{log.entity_id or ''}", log.user.full_name if log.user else "", log.ip_address])
    content = make_docx(f"Soloist Project — дневной архив за {selected.isoformat()}", [f"Проведено документов: {sum(1 for d in docs if d.status == 'posted')}", f"Сумма проведённых документов: {format_money(total, locale_of(user, request))}"], rows)
    return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": f'attachment; filename="bugalter-day-{selected.isoformat()}.docx"'})


@app.get("/documents", response_class=HTMLResponse)
def journal(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    docs = session.scalars(select(Document).options(joinedload(Document.counterparty)).order_by(Document.doc_date.desc(), Document.id.desc())).unique().all()
    return render(request, "journal.html", session, user, docs=docs)


def _form_catalog(session: Session):
    default_party = session.scalar(select(Counterparty).where(Counterparty.name == "Zamonaviy Tashkent"))
    return {
        "parties": session.scalars(select(Counterparty).order_by(Counterparty.name)).all(),
        "default_counterparty_id": default_party.id if default_party else None,
        "goods": session.scalars(select(Nomenclature).order_by(Nomenclature.name_ru)).all(),
        "warehouses": session.scalars(select(Warehouse)).all(),
        "articles": session.scalars(select(CashFlowArticle).where(CashFlowArticle.is_active.is_(True)).order_by(CashFlowArticle.code)).all(),
        "employees": session.scalars(select(Employee).where(Employee.status == "active").order_by(Employee.full_name)).all(),
    }


@app.get("/documents/new/{doc_type}", response_class=HTMLResponse)
def new_document(doc_type: str, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    if doc_type not in DOC_TYPES:
        return RedirectResponse("/documents", status_code=303)
    today = date.today().isoformat()
    return render(
        request,
        "document_form.html",
        session,
        user,
        doc=None,
        doc_type=doc_type,
        today=today,
        has_lines=doc_type in LINE_TYPES,
        **_form_catalog(session),
    )


def _parse_qty(raw: str) -> int:
    from decimal import Decimal, ROUND_HALF_UP
    text = (raw or "0").replace(",", ".").strip() or "0"
    return int((Decimal(text) * QTY_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _apply_lines(doc: Document, item_ids: list[str], qtys: list[str], prices: list[str], vats: list[str]) -> None:
    from decimal import Decimal, ROUND_HALF_UP
    doc.lines.clear()
    for item_id, qty, price, vat in zip(item_ids, qtys, prices, vats):
        if not item_id and not price:
            continue
        nid = int(item_id) if item_id else None
        line = DocumentLine(
            nomenclature_id=nid,
            qty=_parse_qty(qty),
            price_tiyin=parse_money(price),
            vat_bp=int((Decimal(vat or "12") * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
        )
        doc.lines.append(line)
    recalc_document(doc)


def _bind_header(doc: Document, doc_date: str, counterparty_id: str, warehouse_id: str, comment: str, amount: str, article_id: str, employee_id: str) -> None:
    doc.doc_date = datetime.strptime(doc_date, "%Y-%m-%d").date()
    doc.counterparty_id = int(counterparty_id) if counterparty_id else None
    doc.warehouse_id = int(warehouse_id) if warehouse_id else None
    doc.comment = comment.strip()
    doc.article_id = int(article_id) if article_id else None
    doc.employee_id = int(employee_id) if employee_id else None
    if doc.doc_type not in LINE_TYPES:
        doc.amount_tiyin = parse_money(amount)


@app.post("/documents/new/{doc_type}")
async def create_document(doc_type: str, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    if doc_type not in DOC_TYPES:
        return RedirectResponse("/documents", status_code=303)
    form = await request.form()
    action = str(form.get("action") or "save")
    if action == "post" and not can_post(user, doc_type):
        request.session["error"] = "error.post_role"
        return RedirectResponse("/documents", status_code=303)
    doc = Document(doc_type=doc_type, number=next_number(session, doc_type), status="draft")
    doc.created_by_id = user.id
    _bind_header(
        doc,
        str(form.get("doc_date")),
        str(form.get("counterparty_id") or ""),
        str(form.get("warehouse_id") or ""),
        str(form.get("comment") or ""),
        str(form.get("amount") or "0"),
        str(form.get("article_id") or ""),
        str(form.get("employee_id") or ""),
    )
    if doc_type in LINE_TYPES:
        _apply_lines(
            doc,
            form.getlist("item_id"),
            form.getlist("qty"),
            form.getlist("price"),
            form.getlist("vat"),
        )
    session.add(doc)
    session.commit()
    record(session, request, user, "create", "document", doc.id, new_value=document_snapshot(doc))
    if action == "post":
        try:
            post(session, doc, user=user)
            record(session, request, user, "post", "document", doc.id, new_value=document_snapshot(doc))
            session.commit()
            request.session["flash"] = "flash.posted"
        except (PostingError, ValueError) as exc:
            session.rollback()
            flash_error(request, user, exc)
            return RedirectResponse(f"/documents/{doc.id}", status_code=303)
    else:
        request.session["flash"] = "flash.saved"
    return RedirectResponse(f"/documents/{doc.id}", status_code=303)


@app.get("/documents/{doc_id}", response_class=HTMLResponse)
def view_document(doc_id: int, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    doc = session.scalar(
        select(Document)
        .options(
            joinedload(Document.lines).joinedload(DocumentLine.nomenclature),
            joinedload(Document.entries).joinedload(LedgerEntry.debit),
            joinedload(Document.entries).joinedload(LedgerEntry.credit),
            joinedload(Document.counterparty),
            joinedload(Document.warehouse),
        )
        .where(Document.id == doc_id)
    )
    if not doc:
        return RedirectResponse("/documents", status_code=303)
    if not can_view_document(user, doc):
        request.session["error"] = "error.payroll_access"
        return RedirectResponse("/documents", status_code=303)
    return render(
        request,
        "document_form.html",
        session,
        user,
        doc=doc,
        doc_type=doc.doc_type,
        today=doc.doc_date.isoformat(),
        has_lines=doc.doc_type in LINE_TYPES,
        **_form_catalog(session),
    )


@app.post("/documents/{doc_id}")
async def save_document(doc_id: int, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    doc = session.get(Document, doc_id)
    if not doc:
        return RedirectResponse("/documents", status_code=303)
    if doc.created_by_id != user.id and user.role not in ACCOUNTING_ROLES:
        request.session["error"] = "error.document_access"
        return RedirectResponse(f"/documents/{doc.id}", status_code=303)
    form = await request.form()
    action = str(form.get("action") or "save")
    if action == "post" and not can_post(user, doc.doc_type):
        request.session["error"] = "error.post_role"
        return RedirectResponse(f"/documents/{doc.id}", status_code=303)
    if action == "unpost":
        if not is_admin(user):
            request.session["error"] = "error.admin_only"
            return RedirectResponse(f"/documents/{doc.id}", status_code=303)
        old = document_snapshot(doc)
        unpost(session, doc)
        record(session, request, user, "unpost", "document", doc.id, old_value=old, new_value=document_snapshot(doc))
        session.commit()
        request.session["flash"] = "flash.unposted"
        return RedirectResponse(f"/documents/{doc.id}", status_code=303)
    if doc.status == "posted":
        request.session["error"] = "error.posted_locked"
        return RedirectResponse(f"/documents/{doc.id}", status_code=303)
    old = document_snapshot(doc)
    _bind_header(
        doc,
        str(form.get("doc_date")),
        str(form.get("counterparty_id") or ""),
        str(form.get("warehouse_id") or ""),
        str(form.get("comment") or ""),
        str(form.get("amount") or "0"),
        str(form.get("article_id") or ""),
        str(form.get("employee_id") or ""),
    )
    if doc.doc_type in LINE_TYPES:
        _apply_lines(
            doc,
            form.getlist("item_id"),
            form.getlist("qty"),
            form.getlist("price"),
            form.getlist("vat"),
        )
    session.commit()
    record(session, request, user, "update", "document", doc.id, old_value=old, new_value=document_snapshot(doc))
    if action == "post":
        try:
            post(session, doc, user=user)
            record(session, request, user, "post", "document", doc.id, new_value=document_snapshot(doc))
            session.commit()
            request.session["flash"] = "flash.posted"
        except (PostingError, ValueError) as exc:
            session.rollback()
            flash_error(request, user, exc)
    else:
        request.session["flash"] = "flash.saved"
    return RedirectResponse(f"/documents/{doc.id}", status_code=303)


@app.get("/reports/osv", response_class=HTMLResponse)
def osv(
    request: Request,
    date_from: str | None = None,
    date_to: str | None = None,
    session: Session = Depends(get_session),
):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    d_from = datetime.strptime(date_from, "%Y-%m-%d").date() if date_from else date(date.today().year, 1, 1)
    d_to = datetime.strptime(date_to, "%Y-%m-%d").date() if date_to else date.today()
    accounts = session.scalars(select(Account).order_by(Account.code)).all()
    rows = []
    tot_dt = tot_ct = 0
    for acc in accounts:
        dt, ct = account_turnover(session, acc.id, d_from, d_to)
        if dt == 0 and ct == 0:
            continue
        if acc.kind in {"asset", "expense"}:
            saldo_dt, saldo_ct = max(dt - ct, 0), max(ct - dt, 0)
        else:
            saldo_ct, saldo_dt = max(ct - dt, 0), max(dt - ct, 0)
        tot_dt += dt
        tot_ct += ct
        rows.append({"account": acc, "dt": dt, "ct": ct, "saldo_dt": saldo_dt, "saldo_ct": saldo_ct})
    return render(
        request,
        "osv.html",
        session,
        user,
        rows=rows,
        date_from=d_from.isoformat(),
        date_to=d_to.isoformat(),
        tot_dt=tot_dt,
        tot_ct=tot_ct,
    )


@app.get("/reports/stock", response_class=HTMLResponse)
def stock_page(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    return render(
        request,
        "stock.html",
        session,
        user,
        rows=stock_report(session),
        moves=recent_moves(session),
    )


@app.get("/documents/{doc_id}/print", response_class=HTMLResponse)
def print_document(doc_id: int, request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    doc = session.scalar(
        select(Document)
        .options(
            joinedload(Document.lines).joinedload(DocumentLine.nomenclature),
            joinedload(Document.counterparty),
            joinedload(Document.warehouse),
        )
        .where(Document.id == doc_id)
    )
    if not doc:
        return RedirectResponse("/documents", status_code=303)
    if not can_view_document(user, doc):
        request.session["error"] = "error.payroll_access"
        return RedirectResponse("/documents", status_code=303)
    loc = locale_of(user, request)
    net_total = vat_total = 0
    line_rows = []
    for line in doc.lines:
        net, vat = split_vat(line.amount_tiyin, line.vat_bp)
        net_total += net
        vat_total += vat
        line_rows.append({"line": line, "net": net, "vat": vat})
    if not line_rows:
        net_total, vat_total = doc.amount_tiyin, 0
    return render(
        request,
        "print.html",
        session,
        user,
        doc=doc,
        line_rows=line_rows,
        net_total=net_total,
        vat_total=vat_total,
        loc=loc,
    )


@app.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    date_from: str | None = None,
    date_to: str | None = None,
    user_id: int | None = None,
    status: str | None = None,
    doc_type: str | None = None,
    amount_from: str | None = None,
    amount_to: str | None = None,
    session: Session = Depends(get_session),
):
    user = require_admin(request, session)
    if not user:
        return login_redirect()
    try:
        d_from = datetime.strptime(date_from, "%Y-%m-%d").date() if date_from else date(date.today().year, 1, 1)
        d_to = datetime.strptime(date_to, "%Y-%m-%d").date() if date_to else date.today()
        amount_from_tiyin = parse_money(amount_from) if amount_from else None
        amount_to_tiyin = parse_money(amount_to) if amount_to else None
    except (TypeError, ValueError):
        request.session["error"] = "error.audit_filter"
        return RedirectResponse("/audit", status_code=303)
    expense_filters = [
        Document.doc_type.in_(["cash_out", "bank_out", "expense", "other_expense"]),
        Document.doc_date >= d_from,
        Document.doc_date <= d_to,
    ]
    if status in {"draft", "posted"}:
        expense_filters.append(Document.status == status)
    if doc_type in {"cash_out", "bank_out", "expense", "other_expense"}:
        expense_filters.append(Document.doc_type == doc_type)
    if user_id:
        expense_filters.append(Document.created_by_id == user_id)
    if amount_from_tiyin is not None:
        expense_filters.append(Document.amount_tiyin >= amount_from_tiyin)
    if amount_to_tiyin is not None:
        expense_filters.append(Document.amount_tiyin <= amount_to_tiyin)
    expenses = session.scalars(
        select(Document)
        .options(joinedload(Document.created_by), joinedload(Document.posted_by), joinedload(Document.article))
        .where(*expense_filters)
        .order_by(Document.doc_date.desc(), Document.id.desc())
    ).unique().all()
    logs = session.scalars(select(AuditLog).options(joinedload(AuditLog.user)).order_by(AuditLog.id.desc()).limit(200)).unique().all()
    users = session.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)).all()
    posted_total = sum(row.amount_tiyin for row in expenses if row.status == "posted")
    draft_total = sum(row.amount_tiyin for row in expenses if row.status == "draft")
    return render(
        request,
        "audit.html",
        session,
        user,
        expenses=expenses,
        logs=logs,
        users=users,
        selected_user=user_id,
        selected_status=status or "",
        selected_doc_type=doc_type or "",
        amount_from=amount_from or "",
        amount_to=amount_to or "",
        posted_total=posted_total,
        draft_total=draft_total,
        date_from=d_from.isoformat(),
        date_to=d_to.isoformat(),
    )


@app.get("/users", response_class=HTMLResponse)
def users_page(request: Request, session: Session = Depends(get_session)):
    user = require_admin(request, session)
    if not user:
        return login_redirect()
    users = session.scalars(select(User).order_by(User.full_name, User.username)).all()
    return render(request, "users.html", session, user, users=users)


@app.post("/users")
def create_user(
    request: Request,
    full_name: str = Form(),
    username: str = Form(),
    password: str = Form(),
    role: str = Form("operator"),
    session: Session = Depends(get_session),
):
    user = require_admin(request, session)
    if not user:
        return login_redirect()
    username = username.strip()
    full_name = full_name.strip()
    import re
    strong_password = len(password) >= 12 and all(re.search(pattern, password) for pattern in (r"[A-ZА-Я]", r"[a-zа-я]", r"\d", r"[^A-Za-zА-Яа-я0-9]"))
    if role not in {"admin", "accountant", "operator"} or not strong_password or not full_name or not username:
        request.session["error"] = "error.user_invalid"
        return RedirectResponse("/users", status_code=303)
    if session.scalar(select(User).where(User.username == username)):
        request.session["error"] = "error.user_exists"
        return RedirectResponse("/users", status_code=303)
    created = User(username=username, password_hash=hash_password(password), full_name=full_name, role=role, locale=locale_of(user, request))
    session.add(created)
    session.flush()
    record(session, request, user, "create", "user", created.id, new_value={"username": username, "role": role})
    session.commit()
    request.session["flash"] = "flash.created"
    return RedirectResponse("/users", status_code=303)


def _xlsx_response(filename: str, rows: list[list[object]], sheet: str) -> Response:
    return Response(
        content=workbook(rows, sheet),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/reports/stock.xlsx")
def stock_xlsx(request: Request, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    rows = [["Склад", "Артикул", "Товар", "Ед.", "Количество", "Себестоимость", "Средняя цена"]]
    for row in stock_report(session):
        rows.append([row["warehouse"].name, row["item"].sku, item_name(row["item"], locale_of(user, request)), row["item"].unit, row["qty"] / QTY_SCALE, row["cost"] / 100, row["avg"] / 100])
    return _xlsx_response("bugalter-stock.xlsx", rows, "Stock")


@app.get("/reports/osv.xlsx")
def osv_xlsx(request: Request, date_from: str | None = None, date_to: str | None = None, session: Session = Depends(get_session)):
    user = require_user(request, session)
    if not user:
        return login_redirect()
    d_from = datetime.strptime(date_from, "%Y-%m-%d").date() if date_from else date(date.today().year, 1, 1)
    d_to = datetime.strptime(date_to, "%Y-%m-%d").date() if date_to else date.today()
    rows = [["Код", "Счёт", "Оборот Дт", "Оборот Кт", "Сальдо Дт", "Сальдо Кт"]]
    for acc in session.scalars(select(Account).order_by(Account.code)).all():
        dt, ct = account_turnover(session, acc.id, d_from, d_to)
        if not dt and not ct:
            continue
        if acc.kind in {"asset", "expense"}:
            sd, sc = max(dt - ct, 0), max(ct - dt, 0)
        else:
            sc, sd = max(ct - dt, 0), max(dt - ct, 0)
        rows.append([acc.code, account_name(acc, locale_of(user, request)), dt / 100, ct / 100, sd / 100, sc / 100])
    return _xlsx_response("bugalter-osv.xlsx", rows, "OSV")


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, session: Session = Depends(get_session)):
    user = require_admin(request, session)
    if not user:
        return login_redirect()
    return render(request, "settings.html", session, user)


@app.post("/settings")
def save_settings(
    request: Request,
    name_ru: str = Form(),
    name_uz: str = Form(""),
    name_uz_cyrl: str = Form(""),
    inn: str = Form(""),
    address: str = Form(""),
    vat_payer: str | None = Form(None),
    session: Session = Depends(get_session),
):
    user = require_admin(request, session)
    if not user:
        return login_redirect()
    org = session.scalar(select(Organization).limit(1))
    old = {"name_ru": org.name_ru, "name_uz": org.name_uz, "name_uz_cyrl": org.name_uz_cyrl, "inn": org.inn, "address": org.address, "vat_payer": org.vat_payer}
    org.name_ru = name_ru.strip()
    org.name_uz = name_uz.strip() or name_ru.strip()
    org.name_uz_cyrl = name_uz_cyrl.strip() or name_ru.strip()
    org.inn = inn.strip()
    org.address = address.strip()
    org.vat_payer = bool(vat_payer)
    record(session, request, user, "update", "organization", org.id, old_value=old,
           new_value={"name_ru": org.name_ru, "name_uz": org.name_uz, "name_uz_cyrl": org.name_uz_cyrl, "inn": org.inn, "address": org.address, "vat_payer": org.vat_payer})
    session.commit()
    request.session["flash"] = "flash.saved"
    return RedirectResponse("/settings", status_code=303)


def run() -> None:
    uvicorn.run("bugalter.main:app", host="127.0.0.1", port=8000, reload=False)

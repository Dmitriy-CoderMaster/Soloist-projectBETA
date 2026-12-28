from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bugalter.models import Account, Document, DocumentLine, LedgerEntry, Nomenclature, StockMovement, User
from bugalter.money import format_qty, split_vat
from bugalter.stock import stock_balance

PREFIX = {
    "sale": "РЕАЛ",
    "purchase": "ПОСТ",
    "invoice": "СФ",
    "cash_in": "ПКО",
    "cash_out": "РКО",
    "bank_in": "БНК+",
    "bank_out": "БНК-",
    "expense": "РАСХ",
    "other_expense": "ПР-РАСХ",
    "salary": "ЗП-НАЧ",
    "salary_payment": "ЗП-ВЫП",
}
EXPENSE_ACCOUNT_CODES = {"9410", "9430"}

QTY_SCALE = 1000


class PostingError(ValueError):
    def __init__(self, key: str, **kwargs: object):
        super().__init__(key)
        self.key = key
        self.kwargs = kwargs


def next_number(session: Session, doc_type: str) -> str:
    prefix = PREFIX[doc_type]
    count = session.scalar(select(func.count()).select_from(Document).where(Document.doc_type == doc_type)) or 0
    return f"{prefix}-{count + 1:06d}"


def by_code(session: Session, code: str) -> Account:
    acc = session.scalar(select(Account).where(Account.code == code))
    if acc is None:
        raise PostingError("error.no_account", code=code)
    return acc


def line_amount(qty_milli: int, price_tiyin: int) -> int:
    raw = Decimal(qty_milli) * Decimal(price_tiyin) / Decimal(QTY_SCALE)
    return int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def recalc_document(doc: Document) -> None:
    if doc.doc_type in {"sale", "purchase", "invoice"}:
        total = 0
        for line in doc.lines:
            line.amount_tiyin = line_amount(line.qty, line.price_tiyin)
            total += line.amount_tiyin
        doc.amount_tiyin = total


def unpost(session: Session, doc: Document) -> None:
    for entry in list(doc.entries):
        session.delete(entry)
    for move in list(doc.stock_moves):
        session.delete(move)
    doc.status = "draft"
    doc.posted_by_id = None
    doc.posted_at = None


def post(session: Session, doc: Document, user: User | None = None) -> None:
    unpost(session, doc)
    session.flush()
    recalc_document(doc)
    if doc.amount_tiyin <= 0:
        raise PostingError("error.no_amount")
    if doc.doc_type in {"cash_out", "bank_out", "expense", "other_expense", "salary", "salary_payment"}:
        if len((doc.comment or "").strip()) < 10:
            raise PostingError("error.expense_comment")
    for line in doc.lines:
        if line.vat_bp < 0 or line.vat_bp > 10000:
            raise PostingError("error.vat_invalid")
    if doc.doc_type in {"salary", "salary_payment"} and not doc.employee_id:
        raise PostingError("error.no_employee")
    if doc.doc_type in {"sale", "purchase", "invoice", "cash_in", "cash_out", "bank_in", "bank_out"}:
        if not doc.counterparty_id:
            raise PostingError("error.no_party")

    def add(dt: str, ct: str, amount: int, memo: str) -> None:
        if amount <= 0:
            return
        session.add(
            LedgerEntry(
                document=doc,
                debit_id=by_code(session, dt).id,
                credit_id=by_code(session, ct).id,
                amount_tiyin=amount,
                counterparty_id=doc.counterparty_id,
                memo=memo,
            )
        )

    def move_stock(line: DocumentLine, qty: int, cost: int) -> None:
        session.add(
            StockMovement(
                document=doc,
                warehouse_id=doc.warehouse_id,
                nomenclature_id=line.nomenclature_id,
                qty=qty,
                cost_tiyin=cost,
            )
        )

    if doc.doc_type == "sale":
        if not doc.warehouse_id:
            raise PostingError("error.no_warehouse")
        net_total = vat_total = cogs_total = 0
        for line in doc.lines:
            if not line.nomenclature_id or line.qty <= 0:
                raise PostingError("error.no_item")
            have_qty, have_cost = stock_balance(session, doc.warehouse_id, line.nomenclature_id)
            if have_qty < line.qty:
                item = line.nomenclature or session.get(Nomenclature, line.nomenclature_id)
                name = item.name_ru if item else str(line.nomenclature_id)
                raise PostingError(
                    "error.no_stock",
                    item=name,
                    need=format_qty(line.qty),
                    have=format_qty(have_qty),
                )
            net, vat = split_vat(line.amount_tiyin, line.vat_bp)
            net_total += net
            vat_total += vat
            unit_cost = Decimal(have_cost) / Decimal(have_qty)
            cost = int((unit_cost * Decimal(line.qty)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            cogs_total += cost
            move_stock(line, -line.qty, -cost)
        add("4010", "9010", net_total, "Выручка")
        add("4010", "6410", vat_total, "НДС")
        add("9110", "1510", cogs_total, "Себестоимость")
    elif doc.doc_type == "purchase":
        if not doc.warehouse_id:
            raise PostingError("error.no_warehouse")
        net_total = vat_total = 0
        for line in doc.lines:
            if not line.nomenclature_id or line.qty <= 0:
                raise PostingError("error.no_item")
            net, vat = split_vat(line.amount_tiyin, line.vat_bp)
            net_total += net
            vat_total += vat
            move_stock(line, line.qty, net)
        add("1510", "6010", net_total, "Товары")
        add("4410", "6010", vat_total, "НДС к зачёту")
    elif doc.doc_type == "invoice":
        net_total = vat_total = 0
        for line in doc.lines:
            if not line.nomenclature_id or line.qty <= 0 or line.price_tiyin < 0:
                raise PostingError("error.no_item")
            net, vat = split_vat(line.amount_tiyin, line.vat_bp)
            net_total += net
            vat_total += vat
        add("4010", "9010", net_total, "Счёт-фактура: реализация")
        add("4010", "6410", vat_total, "Счёт-фактура: НДС")
    elif doc.doc_type == "cash_in":
        add("1010", "4010", doc.amount_tiyin, "Оплата от покупателя")
    elif doc.doc_type == "cash_out":
        add("6010", "1010", doc.amount_tiyin, "Оплата поставщику")
    elif doc.doc_type == "bank_in":
        add("1030", "4010", doc.amount_tiyin, "Оплата на р/с")
    elif doc.doc_type == "bank_out":
        add("6010", "1030", doc.amount_tiyin, "Оплата с р/с")
    elif doc.doc_type in {"expense", "other_expense"}:
        if not doc.article_id:
            raise PostingError("error.no_article")
        article = doc.article
        account_code = article.account_code if article else ""
        if account_code not in EXPENSE_ACCOUNT_CODES:
            raise PostingError("error.invalid_expense_account")
        add(account_code, "1010", doc.amount_tiyin, doc.comment)
    elif doc.doc_type == "salary":
        add("9430", "6710", doc.amount_tiyin, doc.comment)
    elif doc.doc_type == "salary_payment":
        add("6710", "1010", doc.amount_tiyin, doc.comment)
    else:
        raise PostingError("error.unknown_doc", code=doc.doc_type)

    doc.status = "posted"
    doc.posted_by_id = user.id if user else doc.posted_by_id
    from datetime import datetime
    doc.posted_at = datetime.utcnow()


def account_turnover(session: Session, account_id: int, date_from=None, date_to=None) -> tuple[int, int]:
    filters = [Document.status == "posted"]
    if date_from:
        filters.append(Document.doc_date >= date_from)
    if date_to:
        filters.append(Document.doc_date <= date_to)
    entries = session.scalars(select(LedgerEntry).join(Document).where(*filters)).all()
    debit = sum(e.amount_tiyin for e in entries if e.debit_id == account_id)
    credit = sum(e.amount_tiyin for e in entries if e.credit_id == account_id)
    return debit, credit


def account_balance(session: Session, code: str) -> int:
    acc = by_code(session, code)
    dt, ct = account_turnover(session, acc.id)
    if acc.kind in {"asset", "expense"}:
        return dt - ct
    return ct - dt

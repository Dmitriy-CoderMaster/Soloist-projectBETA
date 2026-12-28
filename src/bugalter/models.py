from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120), default="Админ")
    role: Mapped[str] = mapped_column(String(40), default="chief")
    locale: Mapped[str] = mapped_column(String(16), default="ru")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("vat_bp >= 0 AND vat_bp <= 10000", name="ck_organization_vat_range"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_uz: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str] = mapped_column(String(200))
    name_uz_cyrl: Mapped[str] = mapped_column(String(200))
    inn: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    vat_payer: Mapped[bool] = mapped_column(Boolean, default=True)
    vat_bp: Mapped[int] = mapped_column(Integer, default=1200)


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name_uz: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str] = mapped_column(String(200))
    name_uz_cyrl: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # asset, liability, equity, income, expense
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Counterparty(Base):
    __tablename__ = "counterparties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    inn: Mapped[str] = mapped_column(String(20), default="")
    kind: Mapped[str] = mapped_column(String(20), default="both")  # customer, supplier, both
    phone: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(String(300), default="")


class Nomenclature(Base):
    __tablename__ = "nomenclature"
    __table_args__ = (CheckConstraint("vat_bp >= 0 AND vat_bp <= 10000", name="ck_nomenclature_vat_range"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), default="")
    name_uz: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str] = mapped_column(String(200))
    name_uz_cyrl: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(16), default="шт")
    sale_price_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    vat_bp: Mapped[int] = mapped_column(Integer, default=1200)
    category: Mapped[str] = mapped_column(String(80), default="general")
    synonyms: Mapped[str] = mapped_column(Text, default="")


class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))


class ConstructionObject(Base):
    __tablename__ = "construction_objects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(300), default="")
    contract_number: Mapped[str] = mapped_column(String(80), default="")
    customer: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    planned_cost_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    created_by: Mapped[User | None] = relationship()


class EstimateLine(Base):
    __tablename__ = "estimate_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey("construction_objects.id"))
    nomenclature_id: Mapped[int | None] = mapped_column(ForeignKey("nomenclature.id"))
    title: Mapped[str] = mapped_column(String(200))
    planned_qty_milli: Mapped[int] = mapped_column(Integer, default=0)
    planned_cost_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    actual_cost_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    unit: Mapped[str] = mapped_column(String(16), default="шт")

    object: Mapped[ConstructionObject] = relationship()
    nomenclature: Mapped[Nomenclature | None] = relationship()


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (CheckConstraint("salary_tiyin >= 0", name="ck_employee_salary_nonnegative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(180))
    pinfl: Mapped[str] = mapped_column(String(20), default="")
    position: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    hire_date: Mapped[date | None] = mapped_column(Date)
    salary_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    note: Mapped[str] = mapped_column(String(300), default="")
    brigade: Mapped[str] = mapped_column(String(120), default="")
    construction_object_id: Mapped[int | None] = mapped_column(ForeignKey("construction_objects.id"))
    passport_series: Mapped[str] = mapped_column(String(20), default="")
    passport_issued_by: Mapped[str] = mapped_column(String(200), default="")
    passport_issued_date: Mapped[date | None] = mapped_column(Date)
    birth_date: Mapped[date | None] = mapped_column(Date)
    registration_address: Mapped[str] = mapped_column(String(300), default="")
    card_number: Mapped[str] = mapped_column(String(32), default="")
    pay_scheme: Mapped[str] = mapped_column(String(20), default="salary")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PayrollAccrual(Base):
    __tablename__ = "payroll_accruals"
    __table_args__ = (
        UniqueConstraint("employee_id", "period", name="uq_payroll_employee_period"),
        CheckConstraint("base_tiyin >= 0 AND bonus_tiyin >= 0 AND deduction_tiyin >= 0 AND net_tiyin >= 0", name="ck_payroll_amounts_nonnegative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    period: Mapped[date] = mapped_column(Date)
    base_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    bonus_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    deduction_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    net_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    status: Mapped[str] = mapped_column(String(16), default="posted")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    employee: Mapped[Employee] = relationship()
    document: Mapped[Document | None] = relationship()
    created_by: Mapped[User | None] = relationship()


class CashFlowArticle(Base):
    __tablename__ = "cash_flow_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name_ru: Mapped[str] = mapped_column(String(160))
    name_uz: Mapped[str] = mapped_column(String(160))
    name_uz_cyrl: Mapped[str] = mapped_column(String(160))
    account_code: Mapped[str] = mapped_column(String(16), default="9410")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class FuelReceipt(Base):
    """Detailed fuel receipt linked to its accounting expense document."""
    __tablename__ = "fuel_receipts"
    __table_args__ = (UniqueConstraint("document_id", name="uq_fuel_receipt_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    receipt_date: Mapped[date] = mapped_column(Date)
    vehicle: Mapped[str] = mapped_column(String(120))
    station: Mapped[str] = mapped_column(String(160), default="")
    receipt_number: Mapped[str] = mapped_column(String(80), default="")
    fuel_type: Mapped[str] = mapped_column(String(40), default="АИ-92")
    liters_milli: Mapped[int] = mapped_column(Integer, default=0)
    price_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    total_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    odometer: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    document: Mapped[Document] = relationship()
    created_by: Mapped[User | None] = relationship()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("doc_type", "number", name="uq_doc_type_number"),
        CheckConstraint("status = 'draft' OR length(trim(comment)) >= 10 OR doc_type NOT IN ('cash_out', 'bank_out', 'expense', 'other_expense', 'salary', 'salary_payment')", name="ck_expense_comment"),
        CheckConstraint("amount_tiyin >= 0", name="ck_document_amount_nonnegative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(20))
    number: Mapped[str] = mapped_column(String(40))
    doc_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id"))
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id"))
    comment: Mapped[str] = mapped_column(Text, default="")
    amount_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("cash_flow_articles.id"))
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    construction_object_id: Mapped[int | None] = mapped_column(ForeignKey("construction_objects.id"))
    work_stage: Mapped[str] = mapped_column(String(80), default="")

    counterparty: Mapped[Counterparty | None] = relationship()
    warehouse: Mapped[Warehouse | None] = relationship()
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    posted_by: Mapped[User | None] = relationship(foreign_keys=[posted_by_id])
    article: Mapped[CashFlowArticle | None] = relationship()
    employee: Mapped[Employee | None] = relationship()
    construction_object: Mapped[ConstructionObject | None] = relationship()
    lines: Mapped[list[DocumentLine]] = relationship(back_populates="document", cascade="all, delete-orphan")
    entries: Mapped[list[LedgerEntry]] = relationship(back_populates="document", cascade="all, delete-orphan")
    stock_moves: Mapped[list[StockMovement]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentLine(Base):
    __tablename__ = "document_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    nomenclature_id: Mapped[int | None] = mapped_column(ForeignKey("nomenclature.id"))
    qty: Mapped[int] = mapped_column(Integer, default=1)  # * 1000 (3 decimals)
    price_tiyin: Mapped[int] = mapped_column(Integer, default=0)
    vat_bp: Mapped[int] = mapped_column(Integer, default=1200)
    amount_tiyin: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (
        CheckConstraint("qty > 0", name="ck_document_line_qty_positive"),
        CheckConstraint("price_tiyin >= 0", name="ck_document_line_price_nonnegative"),
        CheckConstraint("vat_bp >= 0 AND vat_bp <= 10000", name="ck_document_line_vat_range"),
    )

    document: Mapped[Document] = relationship(back_populates="lines")
    nomenclature: Mapped[Nomenclature | None] = relationship()


class MaterialIssue(Base):
    __tablename__ = "material_issues"
    __table_args__ = (UniqueConstraint("document_id", name="uq_material_issue_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    object_id: Mapped[int] = mapped_column(ForeignKey("construction_objects.id"))
    stage: Mapped[str] = mapped_column(String(80))
    responsible: Mapped[str] = mapped_column(String(160), default="")
    note: Mapped[str] = mapped_column(String(300), default="")

    document: Mapped[Document] = relationship()
    object: Mapped[ConstructionObject] = relationship()


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    debit_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    credit_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    amount_tiyin: Mapped[int] = mapped_column(Integer)
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id"))
    memo: Mapped[str] = mapped_column(String(300), default="")

    document: Mapped[Document] = relationship(back_populates="entries")
    debit: Mapped[Account] = relationship(foreign_keys=[debit_id])
    credit: Mapped[Account] = relationship(foreign_keys=[credit_id])


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(30))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User | None] = relationship()


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    nomenclature_id: Mapped[int] = mapped_column(ForeignKey("nomenclature.id"))
    qty: Mapped[int] = mapped_column(Integer)  # * 1000, +in / -out
    cost_tiyin: Mapped[int] = mapped_column(Integer, default=0)  # total cost, signed

    document: Mapped[Document] = relationship(back_populates="stock_moves")
    warehouse: Mapped[Warehouse] = relationship()
    nomenclature: Mapped[Nomenclature] = relationship()

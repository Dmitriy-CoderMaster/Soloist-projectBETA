from __future__ import annotations

from sqlalchemy import inspect, text

from bugalter.db import engine


def migrate_legacy_sqlite() -> None:
    """Small idempotent migration for the bundled SQLite database.

    Production deployments should use Alembic. This keeps existing demo databases
    usable after an upgrade without deleting accounting data.
    """
    if engine.dialect.name != "sqlite":
        return
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        if "cash_flow_articles" not in tables:
            connection.execute(text("""
                CREATE TABLE cash_flow_articles (
                    id INTEGER PRIMARY KEY,
                    code VARCHAR(30) NOT NULL UNIQUE,
                    name_ru VARCHAR(160) NOT NULL,
                    name_uz VARCHAR(160) NOT NULL,
                    name_uz_cyrl VARCHAR(160) NOT NULL,
                    account_code VARCHAR(16) NOT NULL DEFAULT '9410',
                    is_active BOOLEAN NOT NULL DEFAULT 1
                )
            """))
        if "audit_logs" not in tables:
            connection.execute(text("""
                CREATE TABLE audit_logs (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id),
                    action VARCHAR(30) NOT NULL,
                    entity_type VARCHAR(50) NOT NULL,
                    entity_id INTEGER,
                    old_value TEXT NOT NULL DEFAULT '',
                    new_value TEXT NOT NULL DEFAULT '',
                    ip_address VARCHAR(64) NOT NULL DEFAULT '',
                    user_agent VARCHAR(500) NOT NULL DEFAULT '',
                    created_at DATETIME NOT NULL
                )
            """))
        if "construction_objects" not in tables:
            connection.execute(text("""
                CREATE TABLE construction_objects (
                    id INTEGER PRIMARY KEY,
                    code VARCHAR(40) NOT NULL UNIQUE,
                    name VARCHAR(200) NOT NULL,
                    address VARCHAR(300) NOT NULL DEFAULT '',
                    contract_number VARCHAR(80) NOT NULL DEFAULT '',
                    customer VARCHAR(200) NOT NULL DEFAULT '',
                    status VARCHAR(20) NOT NULL DEFAULT 'active',
                    planned_cost_tiyin INTEGER NOT NULL DEFAULT 0,
                    start_date DATE,
                    end_date DATE,
                    created_by_id INTEGER REFERENCES users(id),
                    created_at DATETIME NOT NULL
                )
            """))
        if "estimate_lines" not in tables:
            connection.execute(text("""
                CREATE TABLE estimate_lines (
                    id INTEGER PRIMARY KEY,
                    object_id INTEGER NOT NULL REFERENCES construction_objects(id),
                    nomenclature_id INTEGER REFERENCES nomenclature(id),
                    title VARCHAR(200) NOT NULL,
                    planned_qty_milli INTEGER NOT NULL DEFAULT 0,
                    planned_cost_tiyin INTEGER NOT NULL DEFAULT 0,
                    actual_cost_tiyin INTEGER NOT NULL DEFAULT 0,
                    unit VARCHAR(16) NOT NULL DEFAULT 'шт'
                )
            """))
        if "employees" not in tables:
            connection.execute(text("""
                CREATE TABLE employees (
                    id INTEGER PRIMARY KEY,
                    full_name VARCHAR(180) NOT NULL,
                    pinfl VARCHAR(20) NOT NULL DEFAULT '',
                    position VARCHAR(120) NOT NULL DEFAULT '',
                    phone VARCHAR(40) NOT NULL DEFAULT '',
                    hire_date DATE,
                    salary_tiyin INTEGER NOT NULL DEFAULT 0,
                    status VARCHAR(20) NOT NULL DEFAULT 'active',
                    note VARCHAR(300) NOT NULL DEFAULT '',
                    created_at DATETIME NOT NULL
                )
            """))
        if "payroll_accruals" not in tables:
            connection.execute(text("""
                CREATE TABLE payroll_accruals (
                    id INTEGER PRIMARY KEY,
                    employee_id INTEGER NOT NULL REFERENCES employees(id),
                    period DATE NOT NULL,
                    base_tiyin INTEGER NOT NULL DEFAULT 0,
                    bonus_tiyin INTEGER NOT NULL DEFAULT 0,
                    deduction_tiyin INTEGER NOT NULL DEFAULT 0,
                    net_tiyin INTEGER NOT NULL DEFAULT 0,
                    document_id INTEGER REFERENCES documents(id),
                    status VARCHAR(16) NOT NULL DEFAULT 'posted',
                    created_by_id INTEGER REFERENCES users(id),
                    created_at DATETIME NOT NULL
                )
            """))
        if "fuel_receipts" not in tables:
            connection.execute(text("""
                CREATE TABLE fuel_receipts (
                    id INTEGER PRIMARY KEY,
                    document_id INTEGER NOT NULL UNIQUE REFERENCES documents(id),
                    receipt_date DATE NOT NULL,
                    vehicle VARCHAR(120) NOT NULL,
                    station VARCHAR(160) NOT NULL DEFAULT '',
                    receipt_number VARCHAR(80) NOT NULL DEFAULT '',
                    fuel_type VARCHAR(40) NOT NULL DEFAULT 'АИ-92',
                    liters_milli INTEGER NOT NULL DEFAULT 0,
                    price_tiyin INTEGER NOT NULL DEFAULT 0,
                    total_tiyin INTEGER NOT NULL DEFAULT 0,
                    odometer INTEGER,
                    note VARCHAR(300) NOT NULL DEFAULT '',
                    created_by_id INTEGER REFERENCES users(id),
                    created_at DATETIME NOT NULL
                )
            """))
        columns = {column["name"] for column in inspector.get_columns("users")}
        if "is_active" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"))
        if "created_at" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN created_at DATETIME"))
        columns = {column["name"] for column in inspector.get_columns("documents")}
        additions = {
            "updated_at": "DATETIME",
            "created_by_id": "INTEGER REFERENCES users(id)",
            "posted_by_id": "INTEGER REFERENCES users(id)",
            "posted_at": "DATETIME",
            "article_id": "INTEGER REFERENCES cash_flow_articles(id)",
            "employee_id": "INTEGER REFERENCES employees(id)",
            "construction_object_id": "INTEGER REFERENCES construction_objects(id)",
            "work_stage": "VARCHAR(80) NOT NULL DEFAULT ''",
        }
        for name, ddl in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE documents ADD COLUMN {name} {ddl}"))

        columns = {column["name"] for column in inspector.get_columns("nomenclature")}
        for name, ddl in {"category": "VARCHAR(80) NOT NULL DEFAULT 'general'", "synonyms": "TEXT NOT NULL DEFAULT ''"}.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE nomenclature ADD COLUMN {name} {ddl}"))

        columns = {column["name"] for column in inspector.get_columns("employees")}
        additions = {
            "brigade": "VARCHAR(120) NOT NULL DEFAULT ''",
            "construction_object_id": "INTEGER REFERENCES construction_objects(id)",
            "passport_series": "VARCHAR(20) NOT NULL DEFAULT ''",
            "passport_issued_by": "VARCHAR(200) NOT NULL DEFAULT ''",
            "passport_issued_date": "DATE",
            "birth_date": "DATE",
            "registration_address": "VARCHAR(300) NOT NULL DEFAULT ''",
            "card_number": "VARCHAR(32) NOT NULL DEFAULT ''",
            "pay_scheme": "VARCHAR(20) NOT NULL DEFAULT 'salary'",
        }
        for name, ddl in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE employees ADD COLUMN {name} {ddl}"))
        if "material_issues" not in tables:
            connection.execute(text("""
                CREATE TABLE material_issues (
                    id INTEGER PRIMARY KEY,
                    document_id INTEGER NOT NULL UNIQUE REFERENCES documents(id),
                    object_id INTEGER NOT NULL REFERENCES construction_objects(id),
                    stage VARCHAR(80) NOT NULL,
                    responsible VARCHAR(160) NOT NULL DEFAULT '',
                    note VARCHAR(300) NOT NULL DEFAULT ''
                )
            """))

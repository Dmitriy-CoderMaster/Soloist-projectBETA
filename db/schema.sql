-- Production PostgreSQL schema. Money uses NUMERIC; never FLOAT.
-- The bundled SQLite demo stores tiyin as INTEGER and calculates via Decimal.

CREATE TABLE IF NOT EXISTS users (
  id BIGSERIAL PRIMARY KEY, username VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL, full_name VARCHAR(120) NOT NULL,
  role VARCHAR(20) NOT NULL CHECK (role IN ('admin','accountant','operator')),
  locale VARCHAR(16) NOT NULL DEFAULT 'ru' CHECK (locale IN ('ru','uz','uz-Cyrl')),
  is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS organizations (
  id BIGSERIAL PRIMARY KEY, name_ru VARCHAR(200) NOT NULL, name_uz VARCHAR(200) NOT NULL,
  name_uz_cyrl VARCHAR(200) NOT NULL, inn VARCHAR(20) NOT NULL DEFAULT '',
  address VARCHAR(300) NOT NULL DEFAULT '', vat_payer BOOLEAN NOT NULL DEFAULT TRUE,
  vat_rate NUMERIC(7,4) NOT NULL DEFAULT 12.0000 CHECK (vat_rate >= 0 AND vat_rate <= 100)
);
CREATE TABLE IF NOT EXISTS accounts (
  id BIGSERIAL PRIMARY KEY, code VARCHAR(16) NOT NULL UNIQUE,
  name_ru VARCHAR(200) NOT NULL, name_uz VARCHAR(200) NOT NULL, name_uz_cyrl VARCHAR(200) NOT NULL,
  kind VARCHAR(20) NOT NULL CHECK (kind IN ('asset','liability','equity','income','expense')),
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS counterparties (
  id BIGSERIAL PRIMARY KEY, name VARCHAR(200) NOT NULL, inn VARCHAR(20) NOT NULL DEFAULT '',
  kind VARCHAR(20) NOT NULL DEFAULT 'both', phone VARCHAR(40) NOT NULL DEFAULT '', note VARCHAR(300) NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS warehouses (id BIGSERIAL PRIMARY KEY, name VARCHAR(120) NOT NULL);
CREATE TABLE IF NOT EXISTS employees (
  id BIGSERIAL PRIMARY KEY, full_name VARCHAR(180) NOT NULL, pinfl VARCHAR(20) NOT NULL DEFAULT '',
  position VARCHAR(120) NOT NULL DEFAULT '', phone VARCHAR(40) NOT NULL DEFAULT '', hire_date DATE,
  salary NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (salary >= 0), status VARCHAR(20) NOT NULL DEFAULT 'active',
  note VARCHAR(300) NOT NULL DEFAULT '', brigade VARCHAR(120) NOT NULL DEFAULT '',
  construction_object_id BIGINT, passport_series VARCHAR(20) NOT NULL DEFAULT '',
  passport_issued_by VARCHAR(200) NOT NULL DEFAULT '', passport_issued_date DATE, birth_date DATE,
  registration_address VARCHAR(300) NOT NULL DEFAULT '', card_number VARCHAR(32) NOT NULL DEFAULT '',
  pay_scheme VARCHAR(20) NOT NULL DEFAULT 'salary', created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS nomenclature (
  id BIGSERIAL PRIMARY KEY, sku VARCHAR(40) NOT NULL DEFAULT '',
  name_ru VARCHAR(200) NOT NULL, name_uz VARCHAR(200) NOT NULL, name_uz_cyrl VARCHAR(200) NOT NULL,
  unit VARCHAR(16) NOT NULL DEFAULT 'шт', sale_price NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (sale_price >= 0),
  vat_rate NUMERIC(7,4) NOT NULL DEFAULT 12.0000 CHECK (vat_rate >= 0 AND vat_rate <= 100),
  category VARCHAR(80) NOT NULL DEFAULT 'general', synonyms TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS cash_flow_articles (
  id BIGSERIAL PRIMARY KEY, code VARCHAR(30) NOT NULL UNIQUE, name_ru VARCHAR(160) NOT NULL,
  name_uz VARCHAR(160) NOT NULL, name_uz_cyrl VARCHAR(160) NOT NULL,
  account_code VARCHAR(16) NOT NULL REFERENCES accounts(code), is_active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS construction_objects (
  id BIGSERIAL PRIMARY KEY, code VARCHAR(40) NOT NULL UNIQUE, name VARCHAR(200) NOT NULL,
  address VARCHAR(300) NOT NULL DEFAULT '', contract_number VARCHAR(80) NOT NULL DEFAULT '',
  customer VARCHAR(200) NOT NULL DEFAULT '', status VARCHAR(20) NOT NULL DEFAULT 'active',
  planned_cost NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (planned_cost >= 0), start_date DATE, end_date DATE,
  created_by_id BIGINT REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS documents (
  id BIGSERIAL PRIMARY KEY, doc_type VARCHAR(20) NOT NULL, number VARCHAR(40) NOT NULL,
  doc_date DATE NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','posted','cancelled')),
  counterparty_id BIGINT REFERENCES counterparties(id), warehouse_id BIGINT REFERENCES warehouses(id),
  article_id BIGINT REFERENCES cash_flow_articles(id), employee_id BIGINT REFERENCES employees(id),
  construction_object_id BIGINT REFERENCES construction_objects(id), work_stage VARCHAR(80) NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',
  amount NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (amount >= 0),
  created_by_id BIGINT REFERENCES users(id), posted_by_id BIGINT REFERENCES users(id), posted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (doc_type, number),
  CONSTRAINT expense_reason_required CHECK (status = 'draft' OR doc_type NOT IN ('cash_out','bank_out','expense','other_expense','salary','salary_payment') OR length(btrim(comment)) >= 10)
);
CREATE TABLE IF NOT EXISTS estimate_lines (
  id BIGSERIAL PRIMARY KEY, object_id BIGINT NOT NULL REFERENCES construction_objects(id),
  nomenclature_id BIGINT REFERENCES nomenclature(id), title VARCHAR(200) NOT NULL,
  planned_quantity NUMERIC(20,3) NOT NULL DEFAULT 0, planned_cost NUMERIC(20,2) NOT NULL DEFAULT 0,
  actual_cost NUMERIC(20,2) NOT NULL DEFAULT 0, unit VARCHAR(16) NOT NULL DEFAULT 'шт'
);
CREATE TABLE IF NOT EXISTS material_issues (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL UNIQUE REFERENCES documents(id),
  object_id BIGINT NOT NULL REFERENCES construction_objects(id), stage VARCHAR(80) NOT NULL,
  responsible VARCHAR(160) NOT NULL DEFAULT '', note VARCHAR(300) NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS fuel_receipts (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL UNIQUE REFERENCES documents(id),
  receipt_date DATE NOT NULL, vehicle VARCHAR(120) NOT NULL, station VARCHAR(160) NOT NULL DEFAULT '',
  receipt_number VARCHAR(80) NOT NULL DEFAULT '', fuel_type VARCHAR(40) NOT NULL DEFAULT 'АИ-92',
  liters NUMERIC(20,3) NOT NULL DEFAULT 0 CHECK (liters > 0), price NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (price >= 0),
  total NUMERIC(20,2) NOT NULL DEFAULT 0 CHECK (total >= 0), odometer INTEGER,
  note VARCHAR(300) NOT NULL DEFAULT '', created_by_id BIGINT REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS payroll_accruals (
  id BIGSERIAL PRIMARY KEY, employee_id BIGINT NOT NULL REFERENCES employees(id), period DATE NOT NULL,
  base_amount NUMERIC(20,2) NOT NULL DEFAULT 0, bonus_amount NUMERIC(20,2) NOT NULL DEFAULT 0,
  deduction_amount NUMERIC(20,2) NOT NULL DEFAULT 0, net_amount NUMERIC(20,2) NOT NULL DEFAULT 0,
  document_id BIGINT REFERENCES documents(id), status VARCHAR(16) NOT NULL DEFAULT 'posted',
  created_by_id BIGINT REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (employee_id, period),
  CHECK (base_amount >= 0 AND bonus_amount >= 0 AND deduction_amount >= 0 AND net_amount >= 0)
);
CREATE TABLE IF NOT EXISTS document_lines (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  nomenclature_id BIGINT NOT NULL REFERENCES nomenclature(id), quantity NUMERIC(20,3) NOT NULL CHECK (quantity > 0),
  price NUMERIC(20,2) NOT NULL CHECK (price >= 0), vat_rate NUMERIC(7,4) NOT NULL DEFAULT 12.0000 CHECK (vat_rate >= 0 AND vat_rate <= 100),
  amount NUMERIC(20,2) NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ledger_entries (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  debit_id BIGINT NOT NULL REFERENCES accounts(id), credit_id BIGINT NOT NULL REFERENCES accounts(id),
  amount NUMERIC(20,2) NOT NULL CHECK (amount > 0), counterparty_id BIGINT REFERENCES counterparties(id), memo VARCHAR(300) NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS stock_movements (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  warehouse_id BIGINT NOT NULL REFERENCES warehouses(id), nomenclature_id BIGINT NOT NULL REFERENCES nomenclature(id),
  quantity NUMERIC(20,3) NOT NULL, cost NUMERIC(20,2) NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit_logs (
  id BIGSERIAL PRIMARY KEY, user_id BIGINT REFERENCES users(id), action VARCHAR(30) NOT NULL,
  entity_type VARCHAR(50) NOT NULL, entity_id BIGINT, old_value JSONB NOT NULL DEFAULT '{}'::jsonb,
  new_value JSONB NOT NULL DEFAULT '{}'::jsonb, ip_address INET, user_agent VARCHAR(500) NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_documents_date_status ON documents (doc_date, status);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs (user_id);

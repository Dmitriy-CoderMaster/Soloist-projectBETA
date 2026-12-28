import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from bugalter.auth import hash_password
from bugalter.construction_seed import seed_construction_catalog, seed_construction_objects
from bugalter.models import Account, CashFlowArticle, Counterparty, Nomenclature, Organization, User, Warehouse

ACCOUNTS = [
    ("1010", "asset", "Kassa", "Касса", "Касса"),
    ("1030", "asset", "Hisob raqami", "Расчётный счёт", "Ҳисоб рақами"),
    ("1510", "asset", "Tovarlar", "Товары", "Товарлар"),
    ("4010", "asset", "Xaridorlar", "Расчёты с покупателями", "Харидорлар"),
    ("4410", "asset", "QQS hisobi", "НДС к зачёту", "ҚҚС ҳисоби"),
    ("6010", "liability", "Yetkazib beruvchilar", "Расчёты с поставщиками", "Етказиб берувчилар"),
    ("6410", "liability", "QQS to‘lovi", "НДС к уплате", "ҚҚС тўлови"),
    ("6710", "liability", "Ish haqi bo‘yicha hisob-kitoblar", "Расчёты по оплате труда", "Иш ҳақи бўйича ҳисоб-китоблар"),
    ("8310", "equity", "Ustav kapitali", "Уставный капитал", "Устав капитали"),
    ("8530", "equity", "Taqsimlanmagan foyda", "Нераспределённая прибыль", "Тақсимланмаган фойда"),
    ("9010", "income", "Savdo tushumi", "Выручка от продаж", "Савдо тушуми"),
    ("9110", "expense", "Tannarx", "Себестоимость продаж", "Таннарх"),
    ("9410", "expense", "Savdo xarajatlari", "Коммерческие расходы", "Савдо харажатлари"),
    ("9430", "expense", "Ma’muriy xarajatlar", "Административные расходы", "Маъмурий харажатлар"),
]

ARTICLES = [
    ("OTHER", "Прочие расходы", "Boshqa xarajatlar", "Бошқа харажатлар", "9410"),
    ("RENT", "Аренда", "Ijara", "Ижара", "9410"),
    ("BANK_FEE", "Комиссия банка", "Bank komissiyasi", "Банк комиссияси", "9410"),
    ("TRANSPORT", "Транспорт и доставка", "Transport va yetkazib berish", "Транспорт ва етказиб бериш", "9410"),
    ("UTILITIES", "Коммунальные услуги", "Kommunal xizmatlar", "Коммунал хизматлар", "9410"),
    ("COMMUNICATION", "Связь и интернет", "Aloqa va internet", "Алоқа ва интернет", "9410"),
    ("REPAIR", "Ремонт и обслуживание", "Ta’mirlash va xizmat", "Таъмирлаш ва хизмат", "9430"),
    ("OFFICE", "Канцелярия и офис", "Kanselyariya va ofis", "Канцелярия ва офис", "9430"),
    ("FUEL", "Топливо и ГСМ", "Yoqilg‘i va moylash materiallari", "Ёқилғи ва мойлаш материаллари", "9410"),
    ("TAX", "Налоги и сборы", "Soliqlar va yig‘imlar", "Солиқлар ва йиғимлар", "9430"),
    ("SALARY", "Заработная плата", "Ish haqi", "Иш ҳақи", "6710"),
]

def _bootstrap_password(env_name: str) -> str | None:
    value = os.environ.get(env_name)
    if not value and os.environ.get("BUGALTER_ENV", "").lower() == "production":
        raise RuntimeError(f"{env_name} must be set in production before database seeding")
    return value


DEFAULT_ADMIN_PASSWORD = _bootstrap_password("BUGALTER_ADMIN_PASSWORD")
DEFAULT_OPERATOR_PASSWORD = _bootstrap_password("BUGALTER_OPERATOR_PASSWORD")


def _ensure_default_users(session: Session) -> None:
    admin = session.scalar(select(User).where(User.username == "admin"))
    if admin is None:
        if not DEFAULT_ADMIN_PASSWORD:
            raise RuntimeError("Set BUGALTER_ADMIN_PASSWORD before initializing a new database")
        session.add(User(username="admin", password_hash=hash_password(DEFAULT_ADMIN_PASSWORD), full_name="Администратор", role="admin", locale="ru"))
    else:
        admin.role = "admin"
        # Upgrade only the original demo password. Existing custom passwords stay untouched.
        from bugalter.auth import verify_password
        if verify_password("admin", admin.password_hash):
            admin.password_hash = hash_password(DEFAULT_ADMIN_PASSWORD)
    operator = session.scalar(select(User).where(User.username == "operator"))
    if operator is None:
        if not DEFAULT_OPERATOR_PASSWORD:
            raise RuntimeError("Set BUGALTER_OPERATOR_PASSWORD before initializing a new database")
        session.add(User(username="operator", password_hash=hash_password(DEFAULT_OPERATOR_PASSWORD), full_name="Оператор", role="operator", locale="ru"))
    session.flush()


def seed_if_empty(session: Session) -> None:
    if session.scalar(select(User.id).limit(1)):
        _ensure_default_users(session)
        if not session.scalar(select(Counterparty).where(Counterparty.name == "Zamonaviy Tashkent")):
            session.add(Counterparty(name="Zamonaviy Tashkent", inn="", kind="both", note="Основной контрагент проекта"))
        if not session.scalar(select(Account).where(Account.code == "6710")):
            session.add(Account(code="6710", kind="liability", name_uz="Ish haqi bo‘yicha hisob-kitoblar", name_ru="Расчёты по оплате труда", name_uz_cyrl="Иш ҳақи бўйича ҳисоб-китоблар"))
        existing = {row.code for row in session.scalars(select(CashFlowArticle)).all()}
        missing = [CashFlowArticle(code=code, name_ru=ru, name_uz=uz, name_uz_cyrl=cyrl, account_code=account)
                   for code, ru, uz, cyrl, account in ARTICLES if code not in existing]
        if missing:
            session.add_all(missing)
        seed_construction_catalog(session)
        seed_construction_objects(session)
        session.commit()
        return

    _ensure_default_users(session)
    session.add(
        Organization(
            name_uz="Chilonzor Savdo MChJ",
            name_ru="ООО «Чилонзор Савдо»",
            name_uz_cyrl="Чилионзор Савдо МЧЖ",
            inn="309123456",
            address="Toshkent",
            vat_payer=True,
            vat_bp=1200,
        )
    )
    session.add_all(
        [
            Account(code=code, kind=kind, name_uz=uz, name_ru=ru, name_uz_cyrl=cyrl)
            for code, kind, uz, ru, cyrl in ACCOUNTS
        ]
    )
    session.add_all(
        [CashFlowArticle(code=code, name_ru=ru, name_uz=uz, name_uz_cyrl=cyrl, account_code=account)
         for code, ru, uz, cyrl, account in ARTICLES]
    )
    session.add(Warehouse(name="Основной / Asosiy"))
    session.add_all(
        [
            Counterparty(name="Zamonaviy Tashkent", inn="", kind="both", note="Основной контрагент проекта"),
            Counterparty(name="ООО «Фарғона текстиль»", inn="305111222", kind="customer", phone="+998 90 111 22 33"),
            Counterparty(name="ИП Рахимов", inn="60100987654321", kind="supplier", phone="+998 97 555 44 33"),
        ]
    )
    session.add_all(
        [
            Nomenclature(
                sku="CH-001",
                name_uz="Paxta mato 1 m",
                name_ru="Хлопковая ткань 1 м",
                name_uz_cyrl="Пахта мато 1 м",
                unit="м",
                sale_price_tiyin=85_000_00,
                vat_bp=1200,
            ),
            Nomenclature(
                sku="CH-002",
                name_uz="Ipak ro‘mol",
                name_ru="Шёлковый платок",
                name_uz_cyrl="Ипак рўмол",
                unit="шт",
                sale_price_tiyin=120_000_00,
                vat_bp=1200,
            ),
        ]
    )
    seed_construction_catalog(session)
    seed_construction_objects(session)
    session.commit()

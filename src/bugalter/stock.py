from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from bugalter.models import Nomenclature, StockMovement, Warehouse


def stock_balance(session: Session, warehouse_id: int, nomenclature_id: int) -> tuple[int, int]:
    qty = session.scalar(
        select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
            StockMovement.warehouse_id == warehouse_id,
            StockMovement.nomenclature_id == nomenclature_id,
        )
    )
    cost = session.scalar(
        select(func.coalesce(func.sum(StockMovement.cost_tiyin), 0)).where(
            StockMovement.warehouse_id == warehouse_id,
            StockMovement.nomenclature_id == nomenclature_id,
        )
    )
    return int(qty or 0), int(cost or 0)


def stock_map(session: Session) -> dict[int, int]:
    rows = session.execute(
        select(StockMovement.nomenclature_id, func.coalesce(func.sum(StockMovement.qty), 0)).group_by(
            StockMovement.nomenclature_id
        )
    ).all()
    return {int(nid): int(qty) for nid, qty in rows}


def stock_report(session: Session) -> list[dict]:
    rows = session.execute(
        select(
            StockMovement.warehouse_id,
            StockMovement.nomenclature_id,
            func.coalesce(func.sum(StockMovement.qty), 0),
            func.coalesce(func.sum(StockMovement.cost_tiyin), 0),
        ).group_by(StockMovement.warehouse_id, StockMovement.nomenclature_id)
    ).all()
    items = {n.id: n for n in session.scalars(select(Nomenclature)).all()}
    warehouses = {w.id: w for w in session.scalars(select(Warehouse)).all()}
    out = []
    for wid, nid, qty, cost in rows:
        qty = int(qty)
        cost = int(cost)
        if qty == 0 and cost == 0:
            continue
        item = items.get(nid)
        warehouse = warehouses.get(wid)
        if not item or not warehouse:
            continue
        avg = int(round(cost * 1000 / qty)) if qty else 0
        out.append(
            {
                "warehouse": warehouse,
                "item": item,
                "qty": qty,
                "cost": cost,
                "avg": avg,
            }
        )
    out.sort(key=lambda r: (r["warehouse"].name, r["item"].sku, r["item"].name_ru))
    return out


def recent_moves(session: Session, limit: int = 40) -> list[StockMovement]:
    return (
        session.scalars(
            select(StockMovement)
            .options(
                joinedload(StockMovement.document),
                joinedload(StockMovement.nomenclature),
                joinedload(StockMovement.warehouse),
            )
            .order_by(StockMovement.id.desc())
            .limit(limit)
        )
        .unique()
        .all()
    )

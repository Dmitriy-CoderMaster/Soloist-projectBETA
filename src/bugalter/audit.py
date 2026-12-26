from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy.orm import Session
from starlette.requests import Request

from bugalter.models import AuditLog, Document, User


def is_admin(user: User | None) -> bool:
    return bool(user and user.is_active and user.role in {"admin", "chief"})


def _json_default(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def document_snapshot(doc: Document) -> dict[str, object]:
    return {
        "id": doc.id,
        "type": doc.doc_type,
        "number": doc.number,
        "date": doc.doc_date,
        "status": doc.status,
        "amount_tiyin": doc.amount_tiyin,
        "counterparty_id": doc.counterparty_id,
        "warehouse_id": doc.warehouse_id,
        "article_id": doc.article_id,
        "comment": doc.comment,
        "created_by_id": doc.created_by_id,
        "posted_by_id": doc.posted_by_id,
    }


def record(
    session: Session,
    request: Request | None,
    user: User | None,
    action: str,
    entity_type: str,
    entity_id: int | None,
    old_value: object = "",
    new_value: object = "",
) -> AuditLog:
    client = request.client if request else None
    entry = AuditLog(
        user_id=user.id if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_value=json.dumps(old_value, ensure_ascii=False, default=_json_default) if old_value != "" else "",
        new_value=json.dumps(new_value, ensure_ascii=False, default=_json_default) if new_value != "" else "",
        ip_address=client.host if client else "",
        user_agent=(request.headers.get("user-agent", "")[:500] if request else ""),
    )
    session.add(entry)
    return entry

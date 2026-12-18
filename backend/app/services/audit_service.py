from datetime import datetime, timezone
from typing import Any, Dict, Optional
from bson import ObjectId
from app.database.mongodb import get_database

SENSITIVE_KEYS = {"password", "password_hash", "initial_password", "access_token", "refresh_token", "token"}


def _sanitize_metadata(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not data:
        return {}
    sanitized: Dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_KEYS:
            continue
        if isinstance(v, dict):
            sanitized[k] = _sanitize_metadata(v)
        else:
            sanitized[k] = v
    return sanitized


async def record_audit_log(
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    school_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    db = get_database()
    doc = {
        "actor_id": ObjectId(actor_id) if actor_id and ObjectId.is_valid(actor_id) else actor_id,
        "actor_role": actor_role,
        "school_id": ObjectId(school_id) if school_id and ObjectId.is_valid(school_id) else school_id,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "timestamp": datetime.now(timezone.utc),
        "metadata": _sanitize_metadata(metadata),
    }
    await db.audit_logs.insert_one(doc)

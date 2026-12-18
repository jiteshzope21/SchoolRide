import csv
import io
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import CalendarEventType, TripStatus
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log

WEEKDAY_CODES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


async def is_school_working_day(db, sid: ObjectId, target_date: str) -> tuple[bool, str]:
    cal = await db.school_calendar.find_one({"school_id": sid, "date": target_date})
    if cal:
        ev_type = cal.get("event_type", "HOLIDAY")
        if ev_type == CalendarEventType.SPECIAL_WORKING_DAY.value or cal.get("override_allow_trips"):
            return True, cal.get("title") or "Special Working Day"
        if cal.get("is_holiday", True) or ev_type in (
            CalendarEventType.HOLIDAY.value,
            CalendarEventType.VACATION.value,
            CalendarEventType.CLOSURE.value,
        ):
            return False, cal.get("title") or ev_type

    school = await db.schools.find_one({"_id": sid}, {"configuration.working_days": 1})
    working_days = ((school or {}).get("configuration") or {}).get("working_days") or ["MON", "TUE", "WED", "THU", "FRI"]
    dt = date.fromisoformat(target_date)
    day_code = WEEKDAY_CODES[dt.weekday()]
    if day_code in working_days:
        return True, "Regular Working Day"
    return False, f"Non-working day ({day_code})"


async def list_calendar_events(
    school_id: str, month: Optional[str] = None, year: Optional[str] = None
) -> List[dict]:
    db = get_database()
    query: dict = {"school_id": ObjectId(school_id)}
    if month:
        query["date"] = {"$regex": f"^{month}"}
    elif year:
        query["date"] = {"$regex": f"^{year}"}
    docs = await db.school_calendar.find(query).sort("date", 1).to_list(400)
    return [
        {
            "id": str(d["_id"]),
            "school_id": school_id,
            "date": d["date"],
            "title": d.get("title", ""),
            "event_type": d.get("event_type", "HOLIDAY" if d.get("is_holiday", True) else "SPECIAL_WORKING_DAY"),
            "is_holiday": bool(d.get("is_holiday", True)),
            "override_allow_trips": bool(d.get("override_allow_trips", False)),
        }
        for d in docs
    ]


async def upsert_calendar_event(
    school_id: str,
    date_str: str,
    title: str,
    event_type: str,
    confirm_cancel_trips: bool,
    actor: UserMeOut,
) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)
    is_hol = event_type in (
        CalendarEventType.HOLIDAY.value,
        CalendarEventType.VACATION.value,
        CalendarEventType.CLOSURE.value,
    )

    cancelled_count = 0
    if is_hol:
        existing_trips = await db.trips.find(
            {
                "school_id": sid,
                "scheduled_date": date_str,
                "status": {"$in": [TripStatus.SCHEDULED.value, TripStatus.READY.value]},
            },
            {"_id": 1},
        ).to_list(100)
        if existing_trips and not confirm_cancel_trips:
            raise ConflictException(
                f"{len(existing_trips)} scheduled/ready trip(s) already exist on {date_str}. "
                "Confirm cancellation to convert this date into a holiday."
            )
        if existing_trips and confirm_cancel_trips:
            t_ids = [t["_id"] for t in existing_trips]
            await db.trips.update_many(
                {"_id": {"$in": t_ids}},
                {"$set": {"status": TripStatus.CANCELLED.value, "is_active_instance": False, "updated_at": now}},
            )
            cancelled_count = len(t_ids)

    doc = await db.school_calendar.find_one_and_update(
        {"school_id": sid, "date": date_str},
        {
            "$set": {
                "title": title.strip(),
                "event_type": event_type,
                "is_holiday": is_hol,
                "override_allow_trips": event_type == CalendarEventType.SPECIAL_WORKING_DAY.value,
                "updated_at": now,
            },
            "$setOnInsert": {"school_id": sid, "date": date_str, "created_at": now},
        },
        upsert=True,
        return_document=True,
    )
    await record_audit_log(
        action="CALENDAR_EVENT_UPSERTED",
        entity_type="school_calendar",
        entity_id=str(doc["_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"date": date_str, "event_type": event_type, "cancelled_trips": cancelled_count},
    )
    return {
        "id": str(doc["_id"]),
        "school_id": school_id,
        "date": doc["date"],
        "title": doc["title"],
        "event_type": doc["event_type"],
        "is_holiday": doc["is_holiday"],
        "cancelled_trips": cancelled_count,
    }


async def create_vacation_range(
    school_id: str,
    start_date: str,
    end_date: str,
    title: str,
    event_type: str,
    confirm_cancel_trips: bool,
    actor: UserMeOut,
) -> dict:
    s_dt = date.fromisoformat(start_date)
    e_dt = date.fromisoformat(end_date)
    if e_dt < s_dt or (e_dt - s_dt).days > 180:
        raise BadRequestException("Invalid vacation range (max 180 days)")
    created = 0
    cur = s_dt
    while cur <= e_dt:
        await upsert_calendar_event(school_id, cur.isoformat(), title, event_type, confirm_cancel_trips, actor)
        created += 1
        cur += timedelta(days=1)
    return {"days_updated": created}


async def import_calendar_csv(school_id: str, csv_content: str, actor: UserMeOut) -> dict:
    reader = csv.DictReader(io.StringIO(csv_content.strip()))
    if not reader.fieldnames:
        raise BadRequestException("Empty CSV")
    imported = 0
    skipped = 0
    for row in reader:
        d_str = (row.get("date") or "").strip()
        title = (row.get("title") or "Holiday").strip()
        ev_type = (row.get("event_type") or "HOLIDAY").strip().upper()
        if not d_str or ev_type not in CalendarEventType.__members__:
            skipped += 1
            continue
        try:
            date.fromisoformat(d_str)
            await upsert_calendar_event(school_id, d_str, title, ev_type, True, actor)
            imported += 1
        except Exception:
            skipped += 1
    return {"imported": imported, "skipped": skipped}


async def delete_calendar_event(school_id: str, date_str: str, actor: UserMeOut) -> None:
    db = get_database()
    res = await db.school_calendar.delete_one({"school_id": ObjectId(school_id), "date": date_str})
    if res.deleted_count == 0:
        raise NotFoundException("Calendar event not found")
    await record_audit_log(
        action="CALENDAR_EVENT_DELETED",
        entity_type="school_calendar",
        entity_id=date_str,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )

"""Persistent schedule definitions and deterministic trigger calculations."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.db.models import Agent, Schedule
from agent.secrets import redact

ScheduleKind = Literal["interval", "cron", "one_time"]
_MAX_INPUT_BYTES = 256 * 1024
_MAX_INTERVAL_SECONDS = 365 * 24 * 60 * 60


class ScheduleError(Exception):
    """Base class for schedule domain errors."""


class ScheduleValidationError(ScheduleError, ValueError):
    """Raised when schedule metadata or trigger semantics are invalid."""


class ScheduleNotFoundError(ScheduleError, LookupError):
    """Raised when a Schedule identifier does not exist."""


@dataclass(frozen=True, slots=True)
class ScheduleRecord:
    """Immutable read model for a persisted Schedule definition."""

    schedule_id: UUID
    agent_id: UUID
    name: str
    task_type: str
    task_type_version: int
    input_document: Any
    schedule_kind: ScheduleKind
    trigger_document: dict[str, Any]
    timezone: str
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class _CronField:
    values: frozenset[int]
    wildcard: bool


@dataclass(frozen=True, slots=True)
class _CronExpression:
    minute: _CronField
    hour: _CronField
    day: _CronField
    month: _CronField
    weekday: _CronField

    @classmethod
    def parse(cls, expression: str) -> _CronExpression:
        if not isinstance(expression, str):
            raise ScheduleValidationError("cron expression must be a string")
        fields = expression.split()
        if len(fields) != 5:
            raise ScheduleValidationError("cron expression must contain exactly five fields")
        return cls(
            minute=_parse_cron_field(fields[0], 0, 59),
            hour=_parse_cron_field(fields[1], 0, 23),
            day=_parse_cron_field(fields[2], 1, 31),
            month=_parse_cron_field(fields[3], 1, 12),
            weekday=_parse_cron_field(fields[4], 0, 7, weekday=True),
        )


def _parse_cron_field(
    expression: str, minimum: int, maximum: int, *, weekday: bool = False
) -> _CronField:
    if not expression:
        raise ScheduleValidationError("cron fields must not be empty")
    values: set[int] = set()
    wildcard = expression == "*" or expression.startswith("*/")
    for part in expression.split(","):
        if not part:
            raise ScheduleValidationError("cron list contains an empty item")
        pieces = part.split("/")
        if len(pieces) > 2:
            raise ScheduleValidationError("cron step syntax is invalid")
        base = pieces[0]
        try:
            step = int(pieces[1]) if len(pieces) == 2 else 1
        except ValueError as error:
            raise ScheduleValidationError("cron step must be an integer") from error
        if step < 1:
            raise ScheduleValidationError("cron step must be positive")
        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            bounds = base.split("-")
            if len(bounds) != 2:
                raise ScheduleValidationError("cron range syntax is invalid")
            try:
                start, end = (int(item) for item in bounds)
            except ValueError as error:
                raise ScheduleValidationError("cron range values must be integers") from error
        else:
            try:
                start = end = int(base)
            except ValueError as error:
                raise ScheduleValidationError("cron values must be integers") from error
        upper = 7 if weekday else maximum
        if start < minimum or end > upper or start > end:
            raise ScheduleValidationError("cron value is outside its allowed range")
        for item in range(start, end + 1, step):
            values.add(0 if weekday and item == 7 else item)
    if not values:
        raise ScheduleValidationError("cron field selects no values")
    return _CronField(frozenset(values), wildcard)


def _cron_matches(expression: _CronExpression, value: date, hour: int, minute: int) -> bool:
    if minute not in expression.minute.values or hour not in expression.hour.values:
        return False
    if value.month not in expression.month.values:
        return False
    cron_weekday = (value.weekday() + 1) % 7
    day_matches = value.day in expression.day.values
    weekday_matches = cron_weekday in expression.weekday.values
    if expression.day.wildcard and expression.weekday.wildcard:
        return True
    if expression.day.wildcard:
        return weekday_matches
    if expression.weekday.wildcard:
        return day_matches
    return day_matches or weekday_matches


def _aware_utc(value: datetime, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ScheduleValidationError(f"{field} must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _timezone(value: str) -> ZoneInfo:
    if not isinstance(value, str) or not value or len(value) > 100:
        raise ScheduleValidationError("timezone must be a valid IANA timezone name")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ScheduleValidationError("timezone must be a valid IANA timezone name") from error


def _json_document(value: Any) -> Any:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as error:
        raise ScheduleValidationError("input_document must contain finite JSON values") from error
    if len(encoded.encode("utf-8")) > _MAX_INPUT_BYTES:
        raise ScheduleValidationError("input_document must not exceed 256 KiB")
    return json.loads(encoded)


def validate_trigger(
    schedule_kind: str, trigger_document: dict[str, Any], timezone: str
) -> tuple[dict[str, Any], str]:
    """Validate and canonicalize a trigger document without consulting wall-clock time."""
    if not isinstance(trigger_document, dict):
        raise ScheduleValidationError("trigger_document must be an object")
    zone = _timezone(timezone)
    if schedule_kind == "interval":
        if set(trigger_document) != {"every_seconds", "start_at"}:
            raise ScheduleValidationError("interval trigger requires every_seconds and start_at")
        interval = trigger_document["every_seconds"]
        if (
            not isinstance(interval, int)
            or isinstance(interval, bool)
            or not 1 <= interval <= _MAX_INTERVAL_SECONDS
        ):
            raise ScheduleValidationError("every_seconds must be an integer from 1 to 31536000")
        try:
            start_at = datetime.fromisoformat(trigger_document["start_at"])
        except (TypeError, ValueError) as error:
            raise ScheduleValidationError("start_at must be an ISO-8601 timestamp") from error
        start_utc = _aware_utc(start_at, "start_at")
        return {"every_seconds": interval, "start_at": start_utc.isoformat()}, "UTC"
    if schedule_kind == "cron":
        if set(trigger_document) != {"expression"}:
            raise ScheduleValidationError("cron trigger requires only expression")
        expression = trigger_document["expression"]
        _CronExpression.parse(expression)
        return {"expression": " ".join(expression.split())}, zone.key
    if schedule_kind == "one_time":
        if set(trigger_document) != {"run_at"}:
            raise ScheduleValidationError("one_time trigger requires only run_at")
        try:
            run_at = datetime.fromisoformat(trigger_document["run_at"])
        except (TypeError, ValueError) as error:
            raise ScheduleValidationError("run_at must be an ISO-8601 timestamp") from error
        run_utc = _aware_utc(run_at, "run_at")
        return {"run_at": run_utc.isoformat()}, "UTC"
    raise ScheduleValidationError("schedule_kind must be interval, cron, or one_time")


def next_fire_time(
    schedule_kind: ScheduleKind,
    trigger_document: dict[str, Any],
    timezone: str,
    after: datetime,
) -> datetime | None:
    """Return the first trigger instant strictly after an aware timestamp, in UTC.

    Cron uses five-field POSIX syntax and the schedule's IANA timezone. A nonexistent
    local wall time is skipped; during a DST fold only the first occurrence is selected.
    """
    after_utc = _aware_utc(after, "after")
    normalized, zone_name = validate_trigger(schedule_kind, trigger_document, timezone)
    if schedule_kind == "one_time":
        run_at = datetime.fromisoformat(normalized["run_at"])
        return run_at if run_at > after_utc else None
    if schedule_kind == "interval":
        start_at = datetime.fromisoformat(normalized["start_at"])
        interval = normalized["every_seconds"]
        if start_at > after_utc:
            return start_at
        elapsed = (after_utc - start_at).total_seconds()
        occurrence = int(elapsed // interval) + 1
        return start_at + timedelta(seconds=occurrence * interval)

    expression = _CronExpression.parse(normalized["expression"])
    zone = _timezone(zone_name)
    first_day = after_utc.astimezone(zone).date()
    for offset in range(366 * 8):
        candidate_day = first_day + timedelta(days=offset)
        if candidate_day.month not in expression.month.values:
            continue
        for hour in sorted(expression.hour.values):
            for minute in sorted(expression.minute.values):
                if not _cron_matches(expression, candidate_day, hour, minute):
                    continue
                local_naive = datetime.combine(candidate_day, time(hour, minute))
                local_candidate = local_naive.replace(tzinfo=zone, fold=0)
                # Round-trip validation rejects nonexistent wall times in a DST gap.
                round_trip = local_candidate.astimezone(UTC).astimezone(zone)
                if round_trip.replace(tzinfo=None) != local_naive:
                    continue
                candidate_utc = local_candidate.astimezone(UTC)
                if candidate_utc > after_utc:
                    return candidate_utc
    raise ScheduleValidationError("cron expression has no occurrence within the next eight years")


class ScheduleService:
    """Persist validated Schedule definitions inside a caller-owned Session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_schedule(
        self,
        *,
        agent_id: UUID | str,
        task_type: str,
        task_type_version: int,
        input_document: Any,
        schedule_kind: ScheduleKind,
        trigger_document: dict[str, Any],
        timezone: str = "UTC",
        name: str = "",
    ) -> ScheduleRecord:
        identifier = _validate_uuid(agent_id, "agent_id")
        agent = self._session.get(Agent, identifier)
        if agent is None or agent.status == "archived":
            raise ScheduleValidationError("schedule requires an existing, non-archived Agent")
        if not isinstance(task_type, str) or not task_type.strip() or len(task_type) > 200:
            raise ScheduleValidationError("task_type must contain 1 to 200 characters")
        if (
            not isinstance(task_type_version, int)
            or isinstance(task_type_version, bool)
            or task_type_version < 1
        ):
            raise ScheduleValidationError("task_type_version must be a positive integer")
        if not isinstance(name, str) or len(name) > 100:
            raise ScheduleValidationError("name must not exceed 100 characters")
        document = _json_document(input_document)
        redact(document, strict=True)
        normalized_trigger, normalized_timezone = validate_trigger(
            schedule_kind, trigger_document, timezone
        )
        now = datetime.now(UTC)
        row = Schedule(
            schedule_id=str(uuid4()),
            agent_id=identifier,
            name=name.strip(),
            task_type=task_type.strip(),
            task_type_version=task_type_version,
            input_document=document,
            schedule_kind=schedule_kind,
            trigger_document=normalized_trigger,
            timezone=normalized_timezone,
            status="active",
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._session.flush()
        return _to_record(row)

    def get_schedule(self, schedule_id: UUID | str) -> ScheduleRecord:
        identifier = _validate_uuid(schedule_id, "schedule_id")
        row = self._session.get(Schedule, identifier)
        if row is None:
            raise ScheduleNotFoundError("Schedule was not found")
        return _to_record(row)

    def list_schedules(
        self, *, agent_id: UUID | str | None = None, include_inactive: bool = True
    ) -> list[ScheduleRecord]:
        statement = select(Schedule).order_by(Schedule.created_at, Schedule.schedule_id)
        if agent_id is not None:
            statement = statement.where(Schedule.agent_id == _validate_uuid(agent_id, "agent_id"))
        if not include_inactive:
            statement = statement.where(Schedule.status == "active")
        return [_to_record(row) for row in self._session.scalars(statement)]


def _validate_uuid(value: UUID | str, field: str) -> str:
    try:
        identifier = value if isinstance(value, UUID) else UUID(value)
    except (ValueError, TypeError, AttributeError) as error:
        raise ScheduleValidationError(f"{field} must be a valid UUID") from error
    return str(identifier)


def _to_record(row: Schedule) -> ScheduleRecord:
    return ScheduleRecord(
        schedule_id=UUID(row.schedule_id),
        agent_id=UUID(row.agent_id),
        name=row.name,
        task_type=row.task_type,
        task_type_version=row.task_type_version,
        input_document=_json_document(row.input_document),
        schedule_kind=row.schedule_kind,
        trigger_document=dict(row.trigger_document),
        timezone=row.timezone,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )

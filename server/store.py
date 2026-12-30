"""Single-process in-memory mock for consent, a seven-step form and booking.

A lock covers validation, per-session retry receipts and the shared slot check.
The store has no transport, model, analytics, filesystem or network dependency.
"""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import re
import secrets
from threading import RLock
from uuid import uuid4

from .fixtures import (CHOICES, MINOR_EXAMPLE, QUESTIONS, RETENTION_DAYS, VERSION,
                       canonical, policy_for, station_cards)


MAX_SESSIONS = 128
MAX_RECEIPTS = 32
MAX_RETIRED = 2048
SOURCE = re.compile(r"[a-zA-Z0-9._-]{1,48}")
KEY = re.compile(r"[a-zA-Z0-9._:~-]{1,128}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                   r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:0[0-9]|1[0-4]):[0-5][0-9])")


class Problem(Exception):
    """Display-safe error. Never include request text, credentials or tracebacks."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    def body(self) -> dict:
        return {"code": self.code, "message": self.message}


def invalid() -> Problem:
    return Problem(422, "INVALID_INPUT", "请按演示格式提交完整信息。")


def conflict() -> Problem:
    return Problem(409, "RETRY_CONFLICT", "操作编号已用于其他请求，请刷新后重试。")


def gone() -> Problem:
    return Problem(404, "SESSION_GONE", "会话已结束，请从告知页重新开始。")


def digest(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def fingerprint(verb: str, data: dict) -> str:
    return digest(json.dumps([verb, data], sort_keys=True, separators=(",", ":")))


def stamp(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate_consent(data: dict, now: datetime) -> datetime:
    if data.get("consent") is not True:
        raise Problem(422, "CONSENT_REQUIRED", "请先阅读告知并主动勾选同意。")
    if data.get("consent_version") != VERSION:
        raise Problem(422, "CONSENT_VERSION", "请阅读当前版本的告知后再确认。")
    source = data.get("source_channel")
    if (not isinstance(source, str) or not SOURCE.fullmatch(source) or re.search(r"[0-9]{7}", source)
            or not re.search(r"[A-Za-z]", source)):
        raise Problem(422, "INVALID_CHANNEL", "请使用简短的演示渠道码。")
    value = data.get("consent_at")
    if isinstance(value, str) and STAMP.fullmatch(value):
        try:
            moment = datetime.fromisoformat(value).astimezone(UTC)
            expiry = moment + timedelta(days=RETENTION_DAYS)
            if moment <= now + timedelta(minutes=5) and now < expiry:
                return expiry
        except (ValueError, OverflowError):
            pass
    raise Problem(422, "CONSENT_TIME", "同意时间无效或已过期，请重新确认。")


@dataclass
class Session:
    sid: str
    token: str = field(repr=False)
    cid: str
    source: str
    consent_at: str
    expiry: datetime
    created: str
    updated: str
    creation_key: str | None = field(repr=False)
    creation_fingerprint: str = field(repr=False)
    answers: dict[str, str] = field(default_factory=dict)
    handoff: bool = False
    booking: dict | None = None
    receipts: OrderedDict = field(default_factory=OrderedDict, repr=False)

    @property
    def minor(self) -> bool:
        # This fixture is a pre-authored demonstration branch, not age inference.
        return self.answers.get("birth_ym") == MINOR_EXAMPLE

    @property
    def complete(self) -> bool:
        return len(self.answers) == len(CHOICES)

    def status(self) -> str:
        if self.handoff:
            return "handoff"
        if self.booking:
            return "booked"
        if self.complete:
            return "complete"
        return "collecting" if self.answers else "new"

    def candidate(self) -> dict:
        return {
            "id": self.cid, "name_token": "demo_name_" + self.cid,
            "phone_token": "demo_phone_" + self.cid, **canonical(self.answers),
            "source_channel": self.source,
            "station_id": self.booking["station_id"] if self.booking else None,
            "status": self.status(), "consent_version": VERSION, "consent_at": self.consent_at,
            "retention_until": stamp(self.expiry), "created_at": self.created,
            "updated_at": self.updated,
        }

    def prompt(self) -> tuple[str, list[str], list[str]]:
        if self.minor:
            return ("未成年演示流程到此结束，不再收集信息或提供预约。你仍可查看或删除资料。",
                    [], ["end_minor"])
        if self.handoff:
            return "已切换到人工咨询演示，报名进度已保留。", ["继续报名"], ["handoff"]
        if self.booking:
            return "预约成功，到站前可查看路线、改约或取消。", [], ["booking_confirmed"]
        if self.complete:
            return "七项信息已收齐，请选择站点和面谈时段。", [], ["show_stations"]
        name = next(k for k in CHOICES if k not in self.answers)
        return QUESTIONS[name], list(CHOICES[name]), []

    def credentials(self) -> dict:
        return {"session_id": self.sid, "session_token": self.token}


class Store:
    """One object per process. All public answers are detached from live state."""

    def __init__(self):
        self._lock = RLock()
        self._sessions: dict[str, Session] = {}
        self._retired: OrderedDict[str, None] = OrderedDict()

    def _forget(self, sid: str):
        # Reservations and retry receipts live inside a session. Removing this
        # sole reference releases all three. Only an opaque creation-key digest
        # is retained briefly to block a delayed retry recreating a deletion.
        session = self._sessions.pop(sid)
        if session.creation_key:
            self._retired[session.creation_key] = None
            if len(self._retired) > MAX_RETIRED:
                self._retired.popitem(last=False)

    def _open(self, data: dict, key: str | None, now: datetime) -> dict:
        signature = fingerprint("open", data)
        if key:
            if key in self._retired:
                raise gone()
            for item in self._sessions.values():
                if item.creation_key == key:
                    if item.creation_fingerprint != signature:
                        raise conflict()
                    return item.credentials()
        expiry = validate_consent(data, now)
        if len(self._sessions) >= MAX_SESSIONS:
            raise Problem(503, "DEMO_FULL", "本机演示会话已满，请结束不用的会话。")
        item = Session(sid=str(uuid4()), token=secrets.token_urlsafe(32), cid=str(uuid4()),
                       source=data["source_channel"], consent_at=data["consent_at"],
                       expiry=expiry, created=stamp(now), updated=stamp(now),
                       creation_key=key, creation_fingerprint=signature)
        self._sessions[item.sid] = item
        return item.credentials()

    def _authorize(self, sid: str, token: str | None) -> Session:
        if not token or not token.isascii():
            raise Problem(401, "TOKEN_REQUIRED", "请使用当前演示会话。")
        current = self._sessions.get(sid)
        if current is None:
            raise gone()
        if not secrets.compare_digest(current.token, token):
            raise Problem(403, "SESSION_MISMATCH", "此会话不可访问。")
        return current

    def _stations(self, item: Session, now: datetime) -> list[dict]:
        occupied = {(other.booking["station_id"], other.booking["slot_start"])
                    for other in self._sessions.values() if other is not item and other.booking}
        return station_cards(now, occupied)

    def _snapshot(self, item: Session, now: datetime, policy: dict | None = None) -> dict:
        reply, quick, actions = item.prompt()
        if policy:
            reply = "这张卡片附有演示出处。看完可以接着刚才的进度。"
        return {
            "session_id": item.sid, "reply": reply, "quick_replies": quick,
            "progress": {"done": len(item.answers), "total": len(CHOICES),
                         "fields": list(item.answers)},
            "actions": actions, "candidate": item.candidate(), "answers": item.answers.copy(),
            "booking": deepcopy(item.booking), "stations": self._stations(item, now),
            "policy": policy,
        }

    def _reserve(self, item: Session, data: dict, now: datetime):
        if not item.complete or item.handoff:
            raise Problem(409, "NOT_READY", "请先完成七项报名并返回自助流程。")
        code, slot = data["station_id"], data["slot_start"]
        if item.booking and (item.booking["station_id"], item.booking["slot_start"]) == (code, slot):
            return
        all_cards = {s["id"]: s["slots"] for s in station_cards(now, set())}
        if code not in all_cards or slot not in all_cards[code]:
            raise Problem(422, "INVALID_SLOT", "请刷新并选择演示站点发布的可约时段。")
        free = {s["id"]: s["slots"] for s in self._stations(item, now)}
        if slot not in free[code]:
            raise Problem(409, "SLOT_TAKEN", "该时段刚被预约，请刷新后改选其他时段。")
        # Atomic replacement under the same lock. A failed check leaves the
        # existing reservation in place, and a successful move frees it.
        item.booking = {"id": str(uuid4()), "candidate_id": item.cid, "station_id": code,
                        "slot_start": slot, "status": "booked"}
        item.updated = stamp(now)

    @staticmethod
    def _answer(item: Session, field_name: str, answer: str, now: datetime):
        if answer not in CHOICES.get(field_name, ()):
            raise Problem(422, "DEMO_ONLY", "仅可选用当前演示选项，请勿输入真实个人信息。")
        item.answers[field_name] = answer
        if item.minor:
            item.answers = {"birth_ym": MINOR_EXAMPLE}
            item.receipts.clear()
            item.handoff = False
            item.booking = None
        item.updated = stamp(now)

    def _message(self, item: Session, text: str, now: datetime) -> dict | None:
        card = policy_for(text)
        if card:
            return card
        if text in ("转人工", "继续报名"):
            item.handoff = text == "转人工"
            item.updated = stamp(now)
        elif item.handoff:
            raise Problem(409, "HANDOFF", "请先选择继续报名。")
        elif item.complete:
            raise Problem(422, "DEMO_ONLY", "报名已完成，可查看政策或从个人信息页更正。")
        else:
            name = next(k for k in CHOICES if k not in item.answers)
            self._answer(item, name, text, now)
        return None

    def _apply(self, item: Session, action: str, data: dict, now: datetime) -> dict:
        if action == "export":
            return {"candidate": item.candidate(), "booking": deepcopy(item.booking),
                    "consent_version": VERSION, "consent_at": item.consent_at}
        if item.minor and action != "read":
            raise Problem(409, "END_MINOR", "该演示流程已结束，仅可查看、下载或删除。")
        card = None
        if action == "message":
            card = self._message(item, data["text"].strip(), now)
        elif action == "correct":
            if data["field"] not in item.answers:
                raise Problem(422, "NOT_COLLECTED", "仅可更正已经填写的项目。")
            self._answer(item, data["field"], data["value"], now)
        elif action == "reserve":
            self._reserve(item, data, now)
        elif action == "cancel":
            if item.booking:
                item.booking = None
                item.updated = stamp(now)
        elif action != "read":
            raise invalid()
        return self._snapshot(item, now, card)

    def execute(self, action: str, data: dict | None = None, *, sid: str = "",
                token: str | None = None, key: str | None = None) -> dict:
        payload = {} if data is None else data
        validate_shape(action, payload)
        if key is not None and (not isinstance(key, str) or not KEY.fullmatch(key)):
            raise Problem(422, "INVALID_KEY", "操作编号格式无效，请重新操作。")
        receipt = digest(key) if key else None
        with self._lock:
            now = datetime.now(UTC)
            for expired in [i.sid for i in self._sessions.values() if i.expiry <= now]:
                self._forget(expired)
            if action == "open":
                return self._open(payload, receipt, now)
            item = self._authorize(sid, token)
            if action in ("read", "export"):
                return self._apply(item, action, payload, now)
            signature = fingerprint(action, payload)
            if receipt:
                if receipt == item.creation_key:
                    raise conflict()
                if receipt in item.receipts:
                    previous, snapshot = item.receipts[receipt]
                    if previous != signature:
                        raise conflict()
                    return deepcopy(snapshot)
            if action == "delete":
                self._forget(sid)
                return {"deleted": True}
            result = self._apply(item, action, payload, now)
            if receipt:
                item.receipts[receipt] = (signature, deepcopy(result))
                if len(item.receipts) > MAX_RECEIPTS:
                    item.receipts.popitem(last=False)
            return result


FIELDS = {
    "open": {"source_channel", "consent", "consent_at", "consent_version"},
    "read": set(), "message": {"text"}, "correct": {"field", "value"},
    "reserve": {"station_id", "slot_start"}, "cancel": set(),
    "export": set(), "delete": set(),
}


def validate_shape(action: str, payload: dict):
    if not isinstance(payload, dict) or action not in FIELDS or set(payload) != FIELDS[action]:
        raise invalid()
    for field_name, value in payload.items():
        if field_name == "consent":
            if type(value) is not bool:
                raise invalid()
        elif not isinstance(value, str) or not value or len(value) > 128:
            raise invalid()

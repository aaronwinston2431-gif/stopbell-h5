"""Pure stdlib behavior checks. Run with Python 3.12 -B -S."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from threading import Barrier
import unittest
from uuid import UUID

from server.store import MAX_RECEIPTS, Problem, Store


FIRST = ("1998-06", "晴湾街道", "全职", "有车", "明天", "第一次", "已持有")
FIELDS = ("birth_ym", "area_text", "job_type", "has_ebike", "start_text",
          "experience_text", "health_cert")


def consent():
    return {"source_channel": "poster_demo", "consent": True, "consent_version": "demo-1",
            "consent_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")}


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.store = Store()

    def open(self):
        receipt = self.store.execute("open", consent())
        return {"sid": receipt["session_id"], "token": receipt["session_token"]}

    def check_error(self, code, func, *args, **kwargs):
        with self.assertRaises(Problem) as result:
            func(*args, **kwargs)
        self.assertEqual(result.exception.code, code)
        self.assertEqual(set(result.exception.body()), {"code", "message"})

    def message(self, auth, text, key=None):
        return self.store.execute("message", {"text": text}, key=key, **auth)

    def complete(self, auth):
        for answer in FIRST:
            current = self.message(auth, answer)
        return current

    def test_consent_must_be_explicit_current_and_well_formed(self):
        invalid = [
            ("consent", False, "CONSENT_REQUIRED"), ("consent", 1, "INVALID_INPUT"),
            ("consent_version", "other", "CONSENT_VERSION"),
            ("consent_at", "2026-04-31T15:00:00Z", "CONSENT_TIME"),
            ("consent_at", "2026-01-01", "CONSENT_TIME"),
            ("consent_at", datetime.now().isoformat(), "CONSENT_TIME"),
            ("consent_at", (datetime.now(UTC) + timedelta(days=1)).isoformat(), "CONSENT_TIME"),
            ("consent_at", (datetime.now(UTC) - timedelta(days=31)).isoformat(), "CONSENT_TIME"),
            ("source_channel", "poster?contact=", "INVALID_CHANNEL"),
            ("source_channel", "test-00000000", "INVALID_CHANNEL"),
        ]
        for name, value, code in invalid:
            with self.subTest(name=name, code=code):
                payload = {**consent(), name: value}
                self.check_error(code, self.store.execute, "open", payload, key="refused")
        for name in consent():
            missing = consent()
            del missing[name]
            self.check_error("INVALID_INPUT", self.store.execute, "open", missing, key="refused")
        self.assertEqual(set(self.store.execute("open", consent(), key="refused")),
                         {"session_id", "session_token"})

    def test_creation_retries_are_stable_and_removal_prevents_replay(self):
        body = consent()
        a = self.store.execute("open", body, key="open-1")
        b = self.store.execute("open", dict(reversed(list(body.items()))), key="open-1")
        self.assertTrue(a == b)
        self.check_error("RETRY_CONFLICT", self.store.execute, "open",
                         {**body, "source_channel": "demo"}, key="open-1")
        credentials = {"sid": a["session_id"], "token": a["session_token"]}
        self.message(credentials, FIRST[0], key="m-1")
        self.assertEqual(self.store.execute("delete", key="close-1", **credentials), {"deleted": True})
        self.check_error("SESSION_GONE", self.store.execute, "open", body, key="open-1")
        self.check_error("SESSION_GONE", self.message, credentials, FIRST[0], key="m-1")
        self.check_error("SESSION_GONE", self.store.execute, "delete", **credentials, key="close-1")
        self.check_error("SESSION_GONE", self.store.execute, "export", **credentials)

    def test_id_without_its_own_token_grants_nothing(self):
        a, b = self.open(), self.open()
        self.check_error("TOKEN_REQUIRED", self.store.execute, "read", sid=a["sid"])
        for operation in ("read", "export", "delete", "cancel"):
            self.check_error("SESSION_MISMATCH", self.store.execute, operation, sid=a["sid"],
                             token=b["token"])
        self.assertEqual(self.store.execute("read", **a)["progress"]["done"], 0)

    def test_seven_steps_restore_canonical_values_and_export(self):
        body = consent()
        item = self.store.execute("open", body)
        person = {"sid": item["session_id"], "token": item["session_token"]}
        current = self.store.execute("read", **person)
        for index, answer in enumerate(FIRST):
            self.assertEqual(current["quick_replies"][0], answer)
            current = self.message(person, answer, key=f"step-{index}")
            saved = self.store.execute("read", **person)
            self.assertEqual(saved["progress"], {
                "done": index + 1, "total": 7, "fields": list(FIELDS[:index + 1])})
            self.assertEqual(saved["answers"], dict(zip(FIELDS, FIRST[:index + 1])))
        self.assertEqual(current["actions"], ["show_stations"])
        self.assertNotIn(person["token"], json.dumps(current))
        candidate = current["candidate"]
        UUID(candidate["id"])
        self.assertEqual([candidate[k] for k in FIELDS],
                         ["1998-06", "晴湾街道", "fulltime", True, "明天", "第一次", "holding"])
        self.assertEqual(candidate["source_channel"], body["source_channel"])
        self.assertEqual(candidate["status"], "complete")
        self.assertEqual(datetime.fromisoformat(candidate["retention_until"]) -
                         datetime.fromisoformat(body["consent_at"]), timedelta(days=30))
        export = self.store.execute("export", **person)
        self.assertEqual(export, {"candidate": candidate, "booking": None,
                                  "consent_version": "demo-1", "consent_at": body["consent_at"]})

    def test_snapshots_are_independent_of_receipts_and_live_state(self):
        user = self.open()
        delivered = self.message(user, FIRST[0], key="m")
        delivered["answers"].clear()
        delivered["stations"][0]["slots"].clear()
        delivered["candidate"]["job_type"] = "tamper"
        old = self.message(user, FIRST[0], key="m")
        self.assertEqual(old["answers"]["birth_ym"], FIRST[0])
        self.assertEqual(len(old["stations"][0]["slots"]), 3)
        self.assertEqual(old["candidate"]["job_type"], "undecided")
        self.assertEqual(self.store.execute("read", **user)["progress"]["done"], 1)

    def test_retry_collision_does_not_advance_or_change_other_sessions(self):
        a, b = self.open(), self.open()
        self.message(a, FIRST[0], key="m1")
        self.message(b, FIRST[0], key="m1")
        self.check_error("RETRY_CONFLICT", self.message, a, FIRST[1], key="m1")
        self.check_error("RETRY_CONFLICT", self.store.execute, "delete", **a, key="m1")
        self.check_error("INVALID_KEY", self.message, a, FIRST[1], key="invalid key")
        self.check_error("INVALID_KEY", self.message, a, FIRST[1], key="x" * 129)
        self.assertEqual(self.store.execute("read", **a)["progress"]["done"], 1)
        self.assertEqual(self.store.execute("read", **b)["progress"]["done"], 1)

    def test_cache_is_bounded_and_recent_receipts_survive(self):
        user = self.open()
        self.message(user, FIRST[0], key="old")
        for n in range(MAX_RECEIPTS):
            self.message(user, "装备", key=f"p{n}")
        self.check_error("DEMO_ONLY", self.message, user, FIRST[0], key="old")
        self.check_error("RETRY_CONFLICT", self.message, user, FIRST[1], key="p0")

    def test_policy_is_a_transient_card_and_never_an_answer(self):
        user = self.open()
        for phrase in ("政策", "装备要交押金吗", "请问薪资怎么算？", "保险政策", "押金", "装备"):
            packet = self.message(user, phrase)
            self.assertEqual(set(packet["policy"]), {"title", "body", "source", "disclaimer"})
            self.assertIn("演示", packet["policy"]["source"])
            self.assertEqual(packet["progress"]["done"], 0)
            self.assertIsNone(self.store.execute("read", **user)["policy"])
        complete = self.complete(user)
        self.assertEqual(self.message(user, "政策")["progress"], complete["progress"])

    def test_only_synthetic_inputs_and_existing_fields_can_change(self):
        user = self.open()
        before = self.store.execute("read", **user)
        for value in ("1998-07", "真实地址", "00000000000", "demo@invalid.test",
                      "薪资000000", "我想问政策，姓名为测试"):
            self.check_error("DEMO_ONLY", self.message, user, value)
        self.check_error("NOT_COLLECTED", self.store.execute, "correct",
                         {"field": "job_type", "value": "全职"}, **user)
        self.check_error("INVALID_INPUT", self.store.execute, "message",
                         {"text": FIRST[0], "extra": "unexpected"}, **user)
        self.assertEqual(self.store.execute("read", **user)["answers"], before["answers"])
        self.complete(user)
        for field, label, expected in (
                ("birth_ym", "2002-09", "2002-09"), ("area_text", "澄溪街道", "澄溪街道"),
                ("job_type", "兼职", "parttime"), ("job_type", "暂未确定", "undecided"),
                ("has_ebike", "没车", False), ("has_ebike", "还没想好", None),
                ("start_text", "下月", "下月"), ("experience_text", "半年以上", "半年以上"),
                ("health_cert", "办理中", "processing"), ("health_cert", "暂无", "none"),
                ("health_cert", "不确定", "unknown")):
            state = self.store.execute("correct", {"field": field, "value": label}, **user)
            self.assertEqual(state["candidate"][field], expected)
            self.assertEqual(state["answers"][field], label)
            self.assertEqual(state["progress"]["done"], 7)

    def test_minor_stop_only_preserves_birth_example_and_rights(self):
        user = self.open()
        data = self.message(user, "2012-03", key="minor")
        self.assertEqual(data["actions"], ["end_minor"])
        self.assertEqual(data["quick_replies"], [])
        self.check_error("END_MINOR", self.message, user, "继续报名")
        self.check_error("END_MINOR", self.message, user, FIRST[1])
        self.check_error("END_MINOR", self.store.execute, "reserve", slot(data), **user)
        self.assertEqual(self.store.execute("export", **user)["candidate"]["birth_ym"], "2012-03")
        self.assertEqual(self.store.execute("delete", **user), {"deleted": True})

    def test_booking_reschedule_cancel_and_retry_after_response_loss(self):
        user = self.open()
        start = self.store.execute("read", **user)
        self.check_error("NOT_READY", self.store.execute, "reserve", slot(start), **user)
        complete = self.complete(user)
        self.assertEqual([s["name"] for s in complete["stations"]],
                         ["晴湾东站", "沐光广场站", "澄溪路站"])
        for s in complete["stations"]:
            self.assertEqual(len(s["slots"]), 3)
            self.assertTrue(s["virtual_phone"].startswith("000-"))
            for value in s["slots"]:
                self.assertTrue(value.endswith("+08:00"))
                self.assertGreater(datetime.fromisoformat(value), datetime.now(UTC))
        old, new = slot(complete), slot(complete, 1, 2)
        first = self.store.execute("reserve", old, key="book", **user)
        self.assertEqual(first["booking"]["candidate_id"], first["candidate"]["id"])
        self.assertEqual(first["actions"], ["booking_confirmed"])
        self.assertEqual(first, self.store.execute("reserve", old, key="book", **user))
        self.assertEqual(first["booking"], self.store.execute("reserve", old, **user)["booking"])
        self.assertEqual(self.message(user, "保险")["booking"], first["booking"])
        self.check_error("INVALID_SLOT", self.store.execute, "reserve",
                         {**old, "slot_start": "not-a-slot"}, **user)
        self.assertEqual(self.store.execute("read", **user)["booking"], first["booking"])
        moved = self.store.execute("reserve", new, **user)
        self.assertEqual(moved["candidate"]["station_id"], new["station_id"])
        self.assertNotEqual(moved["booking"]["id"], first["booking"]["id"])
        self.assertEqual(self.store.execute("export", **user)["booking"], moved["booking"])
        result = self.store.execute("cancel", **user, key="cancel")
        self.assertIsNone(result["booking"])
        self.assertIsNone(result["candidate"]["station_id"])
        self.assertEqual(result["actions"], ["show_stations"])
        self.assertEqual(self.store.execute("cancel", **user, key="cancel"), result)

    def test_handoff_can_resume_before_and_after_booking(self):
        user = self.open()
        pause = self.message(user, "转人工")
        self.assertEqual(pause["actions"], ["handoff"])
        self.assertEqual(pause["quick_replies"], ["继续报名"])
        self.check_error("HANDOFF", self.message, user, FIRST[0])
        self.assertEqual(self.message(user, "继续报名")["progress"]["done"], 0)
        choice = slot(self.complete(user))
        reserved = self.store.execute("reserve", choice, **user)
        self.assertEqual(self.message(user, "转人工")["candidate"]["status"], "handoff")
        resumed = self.message(user, "继续报名")
        self.assertEqual(resumed["booking"], reserved["booking"])
        self.assertEqual(resumed["candidate"]["status"], "booked")

    def test_conflict_preserves_existing_slot_and_delete_releases_it(self):
        first, other = self.open(), self.open()
        initial = self.complete(first)
        self.complete(other)
        a, b = slot(initial), slot(initial, 1)
        self.store.execute("reserve", a, **first)
        prior = self.store.execute("reserve", b, **other)
        self.assertNotIn(a["slot_start"], prior["stations"][0]["slots"])
        self.check_error("SLOT_TAKEN", self.store.execute, "reserve", a, **other)
        self.assertEqual(self.store.execute("read", **other)["booking"], prior["booking"])
        self.store.execute("delete", **first)
        booked = self.store.execute("reserve", a, **other)["booking"]
        self.assertEqual(booked["slot_start"], a["slot_start"])

    def test_birth_correction_to_terminal_case_releases_slot_and_old_receipts(self):
        person, peer = self.open(), self.open()
        choice = slot(self.complete(person))
        self.complete(peer)
        self.store.execute("reserve", choice, **person, key="old")
        result = self.store.execute("correct", {"field": "birth_ym", "value": "2012-03"},
                                    **person, key="correction")
        self.assertIsNone(result["booking"])
        self.assertEqual(result["actions"], ["end_minor"])
        self.assertEqual(result["answers"], {"birth_ym": "2012-03"})
        self.check_error("END_MINOR", self.store.execute, "reserve", choice, **person, key="old")
        self.assertIsNotNone(self.store.execute("reserve", choice, **peer)["booking"])

    def test_two_competing_requests_never_receive_the_same_slot(self):
        users = [self.open() for _ in range(2)]
        choices = [slot(self.complete(who)) for who in users]
        self.assertEqual(choices[0], choices[1])
        barrier = Barrier(2, timeout=5)

        def go(user):
            barrier.wait()
            try:
                return self.store.execute("reserve", choices[0], **user)["booking"]["status"]
            except Problem as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertCountEqual(workers.map(go, users), ["booked", "SLOT_TAKEN"])

    def test_concurrent_delivery_uses_one_logical_answer(self):
        person = self.open()
        barrier = Barrier(6, timeout=5)

        def go(_):
            barrier.wait()
            return self.message(person, FIRST[0], key="first")["progress"]["done"]

        with ThreadPoolExecutor(max_workers=6) as workers:
            self.assertEqual(list(workers.map(go, range(6))), [1] * 6)
        self.assertEqual(self.store.execute("read", **person)["answers"], {"birth_ym": FIRST[0]})


def slot(state, place=0, time=0):
    station = state["stations"][place]
    return {"station_id": station["id"], "slot_start": station["slots"][time]}


if __name__ == "__main__":
    unittest.main()

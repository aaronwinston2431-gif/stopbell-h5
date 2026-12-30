"""Portable OpenAPI 3.1 description shared by both offline runners."""
import json

from .fixtures import CHOICES, VERSION
from .transport import ROUTES


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def record(fields, *, optional=False):
    schema = {"type": "object", "properties": fields, "additionalProperties": False}
    if not optional:
        schema["required"] = list(fields)
    return schema


def array(items):
    return {"type": "array", "items": items}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def choice(values):
    return {"type": "string", "enum": list(values)}


def schemas():
    text = {"type": "string"}
    uuid = {"type": "string", "format": "uuid"}
    moment = {"type": "string", "format": "date-time"}
    version = {"type": "string", "const": VERSION}
    number = {"type": "number"}
    source = {"type": "string", "pattern": "^[a-zA-Z0-9._-]{1,48}$",
              "description": "演示渠道码，至少有一个英文字母，不得含连续七位数字。"}
    station = choice(("qingwan", "muguang", "chengxi"))
    result = {
        "Error": record({"code": text, "message": text}),
        "Consent": record({"source_channel": source, "consent": {"type": "boolean", "const": True},
                           "consent_version": version, "consent_at": moment}),
        "Session": record({"session_id": uuid, "session_token": text}),
        "Message": record({"text": {"type": "string", "minLength": 1, "maxLength": 128,
                            "description": "当前选项、短政策提问、转人工或继续报名。拒收真实个人信息。"}}),
        "Correction": {"oneOf": [
            record({"field": {"type": "string", "const": name}, "value": choice(options)})
            for name, options in CHOICES.items()]},
        "Reservation": record({"station_id": station, "slot_start": moment}),
        "Candidate": record({
            "id": uuid, "name_token": text, "phone_token": text,
            "birth_ym": nullable(choice(CHOICES["birth_ym"])),
            "area_text": nullable(choice(CHOICES["area_text"])),
            "job_type": choice(("fulltime", "parttime", "undecided")),
            "has_ebike": nullable({"type": "boolean"}),
            "start_text": nullable(choice(CHOICES["start_text"])),
            "experience_text": nullable(choice(CHOICES["experience_text"])),
            "health_cert": choice(("none", "holding", "processing", "unknown")),
            "source_channel": source, "station_id": nullable(station),
            "status": choice(("new", "collecting", "complete", "booked", "interviewed",
                              "hired", "rejected", "handoff")),
            "consent_version": version, "consent_at": moment, "retention_until": moment,
            "created_at": moment, "updated_at": moment,
        }),
        "Booking": record({"id": uuid, "candidate_id": uuid, "station_id": station,
                           "slot_start": moment,
                           "status": choice(("booked", "cancelled", "done", "no_show"))}),
        "Station": record({
            "id": station, "name": text, "lat": number, "lng": number,
            "open_quota": {"type": "integer", "minimum": 0}, "distance_km": number,
            "slots": array(moment), "area_text": text, "route": text, "notice": text,
            "virtual_phone": {"type": "string", "pattern": "^000-0000-010[123]$"},
        }),
        "Progress": record({"done": {"type": "integer", "minimum": 0, "maximum": 7},
                            "total": {"type": "integer", "const": 7},
                            "fields": array(choice(CHOICES))}),
        "Policy": record({"title": text, "body": text, "source": text, "disclaimer": text}),
        "Snapshot": record({
            "session_id": uuid, "reply": text, "quick_replies": array(text),
            "progress": ref("Progress"),
            "actions": array(choice(("show_stations", "booking_confirmed", "handoff", "end_minor"))),
            "candidate": ref("Candidate"),
            "answers": record({k: choice(values) for k, values in CHOICES.items()}, optional=True),
            "booking": nullable(ref("Booking")), "stations": array(ref("Station")),
            "policy": nullable(ref("Policy")),
        }),
        "Export": record({"candidate": ref("Candidate"), "booking": nullable(ref("Booking")),
                          "consent_version": version, "consent_at": moment}),
        "Deleted": record({"deleted": {"type": "boolean", "const": True}}),
    }
    return result


def media(name: str):
    return {"application/json": {"schema": ref(name)}}


def specification():
    paths = {}
    labels = {
        400: "无法解析的 JSON", 401: "未提供有效格式的演示令牌", 403: "会话不匹配",
        404: "会话已撤回或不存在", 409: "操作冲突、状态不允许或预约已满",
        413: "请求超过 4096 字节", 415: "仅支持 JSON", 422: "参数或演示输入不符合约定",
        500: "服务内部异常", 503: "本机演示容量已满",
    }
    for method, pattern, action, title, body, output in ROUTES:
        op = {"operationId": action, "summary": title, "parameters": [],
              "security": [] if action == "open" else [{"SessionToken": []}],
              "responses": {"200": {"description": "操作成功", "content": media(output)}}}
        if "{id}" in pattern:
            op["parameters"].append({"name": "id", "in": "path", "required": True,
                                      "schema": {"type": "string", "format": "uuid"}})
        if method != "GET":
            op["parameters"].append({
                "name": "Idempotency-Key", "in": "header", "required": False,
                "schema": {"type": "string", "pattern": "^[a-zA-Z0-9._:~-]{1,128}$"},
                "description": "每次新操作使用新的高熵值。相同请求重试沿用原值。删除后不可重放。",
            })
        if body:
            op["requestBody"] = {"required": True, "content": media(body)}
        for status, label in labels.items():
            if (action == "open" and status in (401, 403)) or (action != "open" and status == 503):
                continue
            op["responses"][str(status)] = {"description": label, "content": media("Error")}
        op["responses"]["default"] = {"description": "其他错误", "content": media("Error")}
        paths.setdefault(pattern, {})[method.lower()] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": "风铃到站 · 本机合成联调", "version": "1.0.0",
                 "description": "仅模拟求职者 H5 依赖的会话、预约和同意权利接口。无真实用户、模型或人事决策。"},
        "servers": [{"url": "/"}], "paths": paths,
        "components": {"schemas": schemas(), "securitySchemes": {
            "SessionToken": {"type": "http", "scheme": "bearer",
                             "description": "本次演示会话的不透明令牌，不是员工 JWT。"}}},
    }


if __name__ == "__main__":
    print(json.dumps(specification(), ensure_ascii=False, indent=2))

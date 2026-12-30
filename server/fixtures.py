"""Entirely synthetic fixtures for one applicant-facing demonstration.

No maps, GPS, real numbers, ordinary conversation histories or model clients.
The dated station cards are generated from the current day in UTC+08:00.
"""
from datetime import datetime, timedelta, timezone
import re


LOCAL = timezone(timedelta(hours=8))
VERSION = "demo-1"
RETENTION_DAYS = 30
MINOR_EXAMPLE = "2012-03"

CHOICES = {
    "birth_ym": ("1998-06", "2002-09", MINOR_EXAMPLE),
    "area_text": ("晴湾街道", "沐光街道", "澄溪街道"),
    "job_type": ("全职", "兼职", "暂未确定"),
    "has_ebike": ("有车", "没车", "还没想好"),
    "start_text": ("明天", "一周内", "下月"),
    "experience_text": ("第一次", "半年以内", "半年以上"),
    "health_cert": ("已持有", "办理中", "暂无", "不确定"),
}
QUESTIONS = {
    "birth_ym": "先选一个演示出生年月。请勿填写真实个人资料。",
    "area_text": "你想在哪条街道附近工作？",
    "job_type": "你更想做全职还是兼职？",
    "has_ebike": "你有可以使用的电动车吗？",
    "start_text": "你计划什么时候开始工作？",
    "experience_text": "之前做过配送工作吗？",
    "health_cert": "你的健康证目前是什么状态？",
}
LABELS = {
    "job_type": {"全职": "fulltime", "兼职": "parttime", "暂未确定": "undecided"},
    "has_ebike": {"有车": True, "没车": False, "还没想好": None},
    "health_cert": {"已持有": "holding", "办理中": "processing",
                    "暂无": "none", "不确定": "unknown"},
}
DEFAULTS = {"job_type": "undecided", "health_cert": "unknown"}


def canonical(answers: dict[str, str]) -> dict:
    result = {}
    for name in CHOICES:
        value = answers.get(name)
        if value is None:
            result[name] = DEFAULTS.get(name)
        else:
            result[name] = LABELS[name][value] if name in LABELS else value
    return result


# Coordinates are fictitious diagram anchors near (0, 0). Never call a map.
PLACES = (
    ("qingwan", "晴湾东站", 0.012, 0.018, 12, 0.8, "晴湾街道",
     "沿晴湾步道向东，到风铃廊右转，蓝色接待台即是。", "000-0000-0101"),
    ("muguang", "沐光广场站", 0.019, 0.007, 8, 1.6, "沐光街道",
     "从沐光广场南侧步行入口进入，白色廊架尽头见橙色服务台。", "000-0000-0102"),
    ("chengxi", "澄溪路站", 0.027, 0.026, 5, 2.3, "澄溪街道",
     "沿澄溪路示意线经过小花园，到有绿旗的等候区。", "000-0000-0103"),
)
TIMES = (((9, 30), (14, 0), (16, 30)), ((10, 0), (14, 30), (17, 0)),
         ((9, 0), (13, 30), (15, 30)))
NOTICE = "建议提前 10 分钟到接待台报到。仅供演示，请勿携带或上传真实证件。"


def station_cards(now: datetime, occupied: set[tuple[str, str]]) -> list[dict]:
    tomorrow = now.astimezone(LOCAL) + timedelta(days=1)
    cards = []
    for index, place in enumerate(PLACES):
        code, name, lat, lng, quota, distance, area, route, phone = place
        slots = []
        for hour, minute in TIMES[index]:
            slot = tomorrow.replace(hour=hour, minute=minute, second=0, microsecond=0).isoformat()
            if (code, slot) not in occupied:
                slots.append(slot)
        cards.append({
            "id": code, "name": name, "lat": lat, "lng": lng, "open_quota": quota,
            "distance_km": distance, "slots": slots, "area_text": area, "route": route,
            "notice": NOTICE, "virtual_phone": phone,
        })
    return cards


# Policy cards below are the complete source text for this exercise.
# Match only a small set of words. Never echo the user's free text.
POLICIES = {
    "政策": ("到站流程", "选好站点和时段后，到接待台出示演示预约结果即可。", "01"),
    "装备": ("装备说明", "演示站点备有样品头盔和配送箱，到站可向工作人员了解借用方式。", "02"),
    "薪资": ("薪资说明", "演示说明按班次和配送任务展示计费构成，具体标准由工作人员说明。", "03"),
    "保险": ("保障说明", "演示站点会在面谈时介绍保障范围和办理步骤，详情可转人工咨询。", "04"),
    "押金": ("费用说明", "本演示不收取押金，也不会提供付款链接或要求转账。", "05"),
}
POLICY_WORDS = re.compile(
    r"(?:(?:请问|我想|想|一下|咨询|问问|问|看看|了解|关于|的|说说|查看|有什么|有|需要|要|交|"
    r"多少|吗|呢|怎么|算|领|办|收|和|与|配送|站点|什么|样|是|哪些|问答|说明|介绍|相关|发放|计算|待遇|费用|规则|配送员|骑手|怎么回事|"
    r"政策|装备|薪资|保险|押金|[，。！？ ?!]))+"
)


def policy_for(text: str) -> dict | None:
    if len(text) > 24 or not POLICY_WORDS.fullmatch(text):
        return None
    subject = next((k for k in ("押金", "装备", "薪资", "保险", "政策") if k in text), None)
    if subject is None:
        return None
    title, body, section = POLICIES[subject]
    return {
        "title": title, "body": body, "source": f"风铃演示手册 · 第 {section} 节",
        "disclaimer": "仅为合成示例，不构成承诺。实际安排请向工作人员确认。",
    }

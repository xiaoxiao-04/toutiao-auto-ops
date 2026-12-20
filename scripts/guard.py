"""Local preflight and atomic slot reservation. No network requests."""
import argparse
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

CST = timezone(timedelta(hours=8))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


def check(c):
    name = c["account_name"]
    require(isinstance(name, str) and name.strip() and name == name.strip()
            and name != "你的头条号名称", "请填写真实账号名，去除首尾空格")
    require(c["mode"] in ("auto", "draft"), "mode 只能是 auto 或 draft")
    profile = c["profile"]
    for key in ("niche", "audience", "style"):
        require(isinstance(profile[key], str) and profile[key].strip(), "请填写 " + key)
    weights = profile["topics"]
    require(isinstance(weights, dict) and all(isinstance(k, str) and k.strip() and number(v)
            for k, v in weights.items()) and math.isclose(sum(weights.values()), 1),
            "子话题权重须非负且合计为1")
    mins = {}
    schedule = c["schedule"]
    require(isinstance(schedule, dict) and schedule, "请设置排期")
    for slot, spec in schedule.items():
        require(isinstance(slot, str) and re.fullmatch("[a-z][a-z0-9_]*", slot), "档位名用小写英文开头")
        t, kind = spec["time"], spec["type"]
        require(isinstance(t, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t),
                "时间应为带引号的 HH:MM")
        minute = int(t[:2])*60 + int(t[3:])
        require(kind in ("micro", "article", "summary"), "不支持的内容类型")
        if kind != "summary":
            lo, hi = spec["words"]
            require(type(lo) is type(hi) is int and 0 < lo <= hi, "字数范围错误")
            require(type(spec["cover"]) is bool, "请设置 cover")
            require(minute <= 1410, "发布窗口不能跨日")
        require(all(abs(minute-m) >= 30 for m in mins.values()), "档位至少间隔30分钟")
        mins[slot] = minute
    require(any(s["type"] != "summary" for s in schedule.values()), "至少一个创作档位")
    for key in ("ads", "join_activities", "claim_benefits", "reply_comments"):
        require(type(c["rules"][key]) is bool, key + " 必须为布尔值")
    goal = c["goal"]
    if goal["deadline"] is not None:
        date.fromisoformat(str(goal["deadline"]))
    for key in ("followers", "revenue_cny"):
        require(goal[key] is None or number(goal[key]), key + " 应为空或非负数")
    return mins


def reserve(c, slot, account, db, now):
    mins = check(c)
    require(c["mode"] == "auto" and account == c["account_name"], "模式或后台账号不符")
    require(slot in mins and c["schedule"][slot]["type"] != "summary", "非发布档位")
    local = now.astimezone(CST)
    delta = local.hour*60 + local.minute - mins[slot]
    require(0 <= delta < 30, "不在本档发布窗口内")
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    try:
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS slots(account TEXT, day TEXT, slot TEXT, minute INTEGER, "
                         "PRIMARY KEY(account,day,slot), UNIQUE(account,day,minute))")
            conn.execute("INSERT INTO slots VALUES(?,?,?,?)", (account, local.date().isoformat(), slot, mins[slot]))
    finally:
        conn.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["check", "reserve"])
    p.add_argument("--slot")
    p.add_argument("--account")
    args = p.parse_args()
    try:
        config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8-sig"))
        check(config)
        if args.action == "reserve":
            reserve(config, args.slot, args.account, ROOT / "runtime/slots.db", datetime.now(CST))
            print("本档已占用，尚未发布。")
        else:
            print("配置通过，模式", config["mode"], "。未检查登录或发布权限。")
    except sqlite3.IntegrityError:
        p.error("本档已占用，请核对后台与台账，禁止重复点击。")
    except (OSError, KeyError, TypeError, ValueError, AttributeError, yaml.YAMLError, sqlite3.Error) as e:
        p.error(str(e))

"""Synthetic Claude Desktop folders for the detector. Everything here is made up.

No real user data: record keys and values are FAKE-* strings or fixed timestamps,
app.asar is a few bytes of text, and the log lines follow the format in the
detector's own source comment ("2026-12-25 10:00:00 [info] [umber-finch] worker forked").
We do not know the real app's log format beyond that comment.

A case is a dict:
  records:  {"umber-finch.json": obj | "raw text", "fcache": bytes, ...}
  logs:     {"main.log": "text", "old/main.log.1.gz": "text (gzipped on write)", ...}
  app:      bytes for app.asar (default: no module string)
  data_dir: False to leave the data folder out (the "could not check" control)
"""
import gzip
import json
from pathlib import Path

DETECTOR = "upstream/umber_finch_check.py"
T = 1798200000000          # 2026-12-25 12:00 UTC, in ms (inside the detector's 1.7e12..1.9e12 window)
FAKE = "FAKE-0000-not-a-real-value"
SWITCH = "4002574122"
FCACHE_HEADER = b"CLF\x03\x00\x9a\xb7\xe2"


def line(day: str, hms: str, tag: str, text: str, level: str = "info") -> str:
    return f"{day} {hms} [{level}] [{tag}] {text}\n"


def fcache(on: bool | None) -> bytes:
    features = {} if on is None else {SWITCH: {"on": on, "value": FAKE}}
    body = json.dumps({"timestamp": T, "features": features}).encode()
    return FCACHE_HEADER + gzip.compress(body, mtime=0)


# A small log that covers an affected version and shows other helpers starting.
BASE = (line("2026-12-20", "09:00:00", "main", "Starting app 20.3155.1")
        + line("2026-12-20", "09:00:02", "heavy-work", "worker forked")
        + line("2026-12-21", "09:00:00", "main", "Starting app 20.3155.1")
        + line("2026-12-21", "09:00:03", "shell-env", "worker forked"))
FORKED = line("2026-12-21", "09:01:10", "umber-finch", "worker forked")
NOT_SENT = line("2026-12-21", "09:01:10", "umber-finch", "not sent (FAKE error)")
R1 = {f"{FAKE}-k1": T}                              # umber-finch.json: written before the first request
R2 = {"at": T, "id": FAKE, "a": FAKE}                # umber-finch-2.json: attestation step (macOS)
R3 = {"a": FAKE, "b": FAKE}                          # umber-finch-3.json: after the server accepts a report

# stage -> (expected exit code, expected text in RESULT)
EXPECT = {
    "none": (1, "NO TRACE FOUND"),
    "started": (0, "IT STARTED"),
    "activated": (0, "IT WAS ACTIVATED"),
    "ran": (0, "IT RAN"),
    "unclear": (2, "UNCLEAR"),
    "could-not-check": (2, "COULD NOT CHECK"),
}

# 4 stages x 5 variants, then 2 controls for the "can't say" answers.
CASES = [
    ("none", "空のフォルダ", {}),
    ("none", "影響版 + 他ヘルパー起動あり", {"logs": {"main.log": BASE}}),
    ("none", "中身が空の記録 {}", {"records": {"umber-finch.json": {}, "umber-finch-2.json": {"__internal__": {"v": 1}}},
                              "logs": {"main.log": BASE}}),
    ("none", "行の途中に umber-finch", {"logs": {"main.log": BASE + "2026-12-21 09:05:00 [info] typed [umber-finch] worker forked\n"}}),
    ("none", "スイッチ on だが記録なし", {"records": {"fcache": fcache(True)}, "logs": {"main.log": BASE}}),

    ("started", "記録 1 だけ", {"records": {"umber-finch.json": R1}}),
    ("started", "記録 1 + ログ", {"records": {"umber-finch.json": R1}, "logs": {"main.log": BASE}}),
    ("started", "ログの not sent 行だけ", {"logs": {"main.log": BASE + NOT_SENT}}),
    ("started", "gzip 済みの古いログに行", {"logs": {"main.log": BASE, "main.log.1.gz": NOT_SENT}}),
    ("started", "記録 1 + スイッチ on", {"records": {"umber-finch.json": R1, "fcache": fcache(True)}}),

    ("activated", "記録 2 だけ", {"records": {"umber-finch-2.json": R2}}),
    ("activated", "worker forked 行だけ", {"logs": {"main.log": BASE + FORKED}}),
    ("activated", "記録 1 + 2 + 行", {"records": {"umber-finch.json": R1, "umber-finch-2.json": R2},
                                   "logs": {"main.log": BASE + FORKED}}),
    ("activated", "gzip 済みログに行", {"logs": {"main.log": BASE, "main.log.2.gz": FORKED}}),
    ("activated", "サブフォルダのログに行", {"logs": {"main.log": BASE, "window/renderer.log": FORKED}}),

    ("ran", "記録 3 だけ", {"records": {"umber-finch-3.json": R3}}),
    ("ran", "記録 1 + 2 + 3", {"records": {"umber-finch.json": R1, "umber-finch-2.json": R2, "umber-finch-3.json": R3}}),
    ("ran", "記録 3 + 行", {"records": {"umber-finch-3.json": R3}, "logs": {"main.log": BASE + FORKED}}),
    ("ran", "記録 3 + スイッチ off", {"records": {"umber-finch-3.json": R3, "fcache": fcache(False)}}),
    ("ran", "記録 3 + モジュール入り app", {"records": {"umber-finch-3.json": R3}, "app": b"FAKE asar umber-finch.bin"}),

    ("unclear", "壊れた記録 2", {"records": {"umber-finch-2.json": "{broken"}}),
    ("could-not-check", "データフォルダなし", {"data_dir": False, "logs": {"main.log": BASE}}),
]

# Same "worker forked" event, written in other line shapes. These test what the
# detector's regex assumes, not what Claude Desktop actually writes.
FORMATS = [
    ("ソースのコメントどおり", "2026-12-21 09:01:10 [info] [umber-finch] worker forked\n"),
    ("レベルの後に空白 2 つ", "2026-12-21 09:01:10 [info]  [umber-finch] worker forked\n"),
    ("改行が CRLF", "2026-12-21 09:01:10 [info] [umber-finch] worker forked\r\n"),
    ("ミリ秒つき", "2026-12-21 09:01:10.123 [info] [umber-finch] worker forked\n"),
    ("時刻を [] で囲む", "[2026-12-21 09:01:10.123] [info] [umber-finch] worker forked\n"),
    ("T 区切り（ISO 8601）", "2026-12-21T09:01:10 [info] [umber-finch] worker forked\n"),
    ("レベルが大文字 [INFO]", "2026-12-21 09:01:10 [INFO] [umber-finch] worker forked\n"),
]


def build(root: Path, case: dict) -> list[str]:
    """Write one case under root; return the detector arguments for it."""
    data, logs, app = root / "Claude", root / "logs", root / "app.asar"
    logs.mkdir(parents=True)
    if case.get("data_dir", True):
        data.mkdir()
    for name, content in case.get("records", {}).items():
        if isinstance(content, (dict, list)):
            content = json.dumps(content)
        (data / name).write_bytes(content if isinstance(content, bytes) else content.encode())
    for name, text in case.get("logs", {}).items():
        path = logs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = text.encode()
        path.write_bytes(gzip.compress(raw, mtime=0) if name.endswith(".gz") else raw)
    app.write_bytes(case.get("app", b"FAKE asar without the module"))
    return ["--data-dir", str(data), "--log-dir", str(logs), "--app", str(app)]

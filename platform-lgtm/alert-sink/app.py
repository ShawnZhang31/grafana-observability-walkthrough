"""Grafana Alerting 本地通知接收器（Webhook Sink）。

只用于课堂观察告警通知与恢复通知，不替代任何生产通知渠道。
POST / 接收 Grafana 告警 Webhook；GET / 返回最近收到的通知列表。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_lock = threading.Lock()
_notifications: list[dict] = []


def _record(alert: dict) -> None:
    entry = {
        "received_at": datetime.now(timezone.utc).isoformat(),
        "title": alert.get("title", ""),
        "state": alert.get("state", ""),
        "message": alert.get("message", ""),
        "alerts": alert.get("alerts", []),
    }
    with _lock:
        _notifications.insert(0, entry)
        del _notifications[200:]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        with _lock:
            body = json.dumps(_notifications, ensure_ascii=False, indent=2)
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        try:
            alert = json.loads(raw)
        except json.JSONDecodeError:
            alert = {"title": "无法解析的通知", "raw": raw.decode("utf-8", "replace")}
        _record(alert)
        payload = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args) -> None:
        print(f"{datetime.now(timezone.utc).isoformat()} {format % args}")


if __name__ == "__main__":
    port = int(__import__("os").environ.get("SINK_PORT", "9080"))
    print(f"alert-sink 监听 0.0.0.0:{port}，最近通知见 GET /")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()

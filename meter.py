#!/usr/bin/env python3
"""Local, read-only Mihomo traffic accounting. Python 3.9+, standard library only."""
import argparse
import csv
import datetime as dt
import hashlib
import http.client
import io
import json
import os
import secrets
from pathlib import Path
import signal
import socket
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
INSTANCE = os.environ.get("FLOWMETER_INSTANCE", hashlib.sha256(str(ROOT).encode()).hexdigest()[:16])
TZ = ZoneInfo("Asia/Tokyo")
INTERVAL = 0.5
RETENTION_DAYS = 90


def scalar(text):
    text = text.strip()
    if text.startswith('"'):
        try:
            return json.loads(text)
        except ValueError:
            pass
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    return text.split(" #", 1)[0].strip()


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=4)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Controller:
    def __init__(self):
        self.endpoint = None
        self.secret = ""
        self.proxies = {}
        self.version = ""

    def discover(self):
        paths = []
        if os.environ.get("MIHOMO_SOCKET"):
            paths.append(os.environ["MIHOMO_SOCKET"])
        paths.append(f"/var/run/clash-verge-service/users/{os.getuid()}/verge-mihomo.sock")
        config = Path(os.environ.get("MIHOMO_CONFIG", str(Path.home() / "Library/Application Support/io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml")))
        values = {}
        if config.exists():
            for line in config.read_text().splitlines():
                if line.startswith(("external-controller:", "external-controller-unix:", "secret:")):
                    key, val = line.split(":", 1)
                    values[key] = scalar(val)
        if values.get("external-controller-unix"):
            paths.append(values["external-controller-unix"])
        paths.extend([str(Path(os.environ.get("TMPDIR", "/tmp")) / "verge-mihomo.sock"), "/tmp/verge-mihomo.sock"])
        candidates = [("unix", p) for p in dict.fromkeys(paths) if Path(p).exists()]
        address = os.environ.get("MIHOMO_CONTROLLER") or values.get("external-controller")
        if address:
            parsed = urlsplit(address if "://" in address else "http://" + address)
            if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1") or not parsed.port:
                raise RuntimeError("控制接口必须为本机 HTTP 地址")
            candidates.append(("tcp", (parsed.hostname, parsed.port)))
        self.secret = os.environ.get("MIHOMO_SECRET", values.get("secret", ""))
        for endpoint in candidates:
            self.endpoint = endpoint
            try:
                self.version = self.get("/version").get("version", "Mihomo")
                self.refresh_proxies()
                return
            except (OSError, ValueError, http.client.HTTPException, RuntimeError):
                pass
        self.endpoint = None
        raise RuntimeError("未连接到 Clash Verge，请确认 Clash 正在运行；5 秒后自动重试")

    def get(self, path):
        if not self.endpoint:
            raise RuntimeError("尚未连接代理")
        kind, target = self.endpoint
        connection = UnixHTTPConnection(target) if kind == "unix" else http.client.HTTPConnection(*target, timeout=4)
        try:
            headers = {"Authorization": "Bearer " + self.secret} if self.secret else {}
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            body = response.read(32 * 1024 * 1024)
            if response.status != 200:
                raise RuntimeError(f"代理接口返回 HTTP {response.status}")
            return json.loads(body)
        finally:
            connection.close()

    def refresh_proxies(self):
        self.proxies = self.get("/proxies").get("proxies", {})


def describe(connection, proxies):
    meta = connection.get("metadata") or {}
    path = meta.get("processPath") or ""
    if ".app/" in path:
        app = Path(path.split(".app/", 1)[0]).name
    else:
        app = meta.get("process") or (Path(path).name if path else "未识别应用")
    domain = meta.get("host") or meta.get("sniffHost") or meta.get("destinationIP") or "未知目标"
    chain = connection.get("chains") or []
    node = chain[0] if chain else "未知出口"
    types = [str(proxies.get(n, {}).get("type", "")).lower() for n in chain]
    if any(t in ("reject", "rejectdrop") for t in types) or node.upper() in ("REJECT", "REJECT-DROP"):
        route = "blocked"
    elif types and types[0] in ("direct", "compatible") or node.upper() in ("DIRECT", "COMPATIBLE"):
        route = "direct"
    elif not chain or not types or types[0] in ("selector", "urltest", "fallback", "loadbalance", "pass", "passrule", ""):
        route = "unknown"
    else:
        route = "proxy"
    return {"app": app, "domain": domain.lower(), "node": node, "route": route,
            "processPath": path, "chain": list(reversed(chain)), "rule": connection.get("rule", ""),
            "rulePayload": connection.get("rulePayload", ""), "network": meta.get("network", ""),
            "destination": f"{meta.get('destinationIP', '')}:{meta.get('destinationPort', '')}",
            "start": connection.get("start", "")}


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS usage (
              minute INTEGER, app TEXT, domain TEXT, node TEXT, route TEXT,
              upload INTEGER NOT NULL, download INTEGER NOT NULL,
              PRIMARY KEY (minute, app, domain, node, route));
            CREATE TABLE IF NOT EXISTS totals (
              minute INTEGER PRIMARY KEY, upload INTEGER, download INTEGER, seconds REAL);
            CREATE TABLE IF NOT EXISTS gaps (at REAL, reason TEXT);
        """)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('started', ?)", (str(time.time()),))
        self.db.commit()
        self.started = float(self.db.execute("SELECT value FROM meta WHERE key='started'").fetchone()[0])
        self.pending = {}
        self.pending_totals = {}
        self.last_flush = time.monotonic()
        self.last_prune = 0

    def record(self, now, rows, upload, download, seconds):
        minute = int(now // 60 * 60)
        with self.lock:
            for desc, up, down in rows:
                key = (minute, desc["app"], desc["domain"], desc["node"], desc["route"])
                entry = self.pending.setdefault(key, [0, 0])
                entry[0] += up
                entry[1] += down
            totals = self.pending_totals.setdefault(minute, [0, 0, 0])
            totals[0] += upload
            totals[1] += download
            totals[2] += seconds
            if time.monotonic() - self.last_flush >= 3:
                self.flush()

    def gap(self, now, reason):
        with self.lock:
            self.db.execute("INSERT INTO gaps VALUES (?, ?)", (now, reason))
            self.db.commit()

    def flush(self):
        with self.lock:
            self.db.executemany("""INSERT INTO usage VALUES (?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET
              upload=upload+excluded.upload, download=download+excluded.download""",
              [(*k, *v) for k, v in self.pending.items()])
            self.db.executemany("""INSERT INTO totals VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET
              upload=upload+excluded.upload, download=download+excluded.download, seconds=seconds+excluded.seconds""",
              [(k, *v) for k, v in self.pending_totals.items()])
            if time.time() - self.last_prune > 3600:
                cutoff = int((time.time() - RETENTION_DAYS * 86400) // 60 * 60)
                for table, column in (("usage", "minute"), ("totals", "minute"), ("gaps", "at")):
                    self.db.execute(f"DELETE FROM {table} WHERE {column} < ?", (cutoff,))
                self.last_prune = time.time()
            self.db.commit()
            self.pending.clear()
            self.pending_totals.clear()
            self.last_flush = time.monotonic()

    def query(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]

    def report(self, period, scope, group, search, now=None):
        now = now or time.time()
        if period == "today":
            since = dt.datetime.fromtimestamp(now, TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        else:
            since = now - {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "all": RETENTION_DAYS * 86400}.get(period, 86400)
        since = int(since // 60 * 60)
        with self.lock:
            self.flush()
            args = [since]
            where = "minute >= ?"
            if scope != "all":
                where += " AND route = ?"
                args.append(scope)
            if search:
                where += " AND (instr(lower(app), ?) OR instr(lower(domain), ?) OR instr(lower(node), ?))"
                args.extend([search.lower()] * 3)
            rows = self.query(f"""SELECT {group} AS name, SUM(upload) AS upload, SUM(download) AS download,
                COUNT(DISTINCT domain) AS domains, COUNT(DISTINCT app) AS apps, MAX(minute) AS lastSeen
                FROM usage WHERE {where} GROUP BY {group} ORDER BY SUM(upload+download) DESC LIMIT 500""", args)
            selected = self.query(f"SELECT COALESCE(SUM(upload),0) AS upload, COALESCE(SUM(download),0) AS download FROM usage WHERE {where}", args)[0]
            core = self.query("SELECT COALESCE(SUM(upload),0) AS upload, COALESCE(SUM(download),0) AS download, COALESCE(SUM(seconds),0) AS seconds FROM totals WHERE minute >= ?", (since,))[0]
            routes = self.query("SELECT route, SUM(upload) AS upload, SUM(download) AS download FROM usage WHERE minute >= ? GROUP BY route", (since,))
            attributed = sum(r["upload"] + r["download"] for r in routes)
            unresolved = max(0, core["upload"] + core["download"] - attributed)
            bucket = 60 if period in ("today", "24h") else 3600
            trend = self.query(f"SELECT CAST(minute / ? AS INTEGER)*? AS time, SUM(upload) AS upload, SUM(download) AS download FROM usage WHERE {where} GROUP BY 1 ORDER BY 1", [bucket, bucket, *args])
            gaps = self.query("SELECT COUNT(*) AS count FROM gaps WHERE at >= ?", (since,))[0]["count"]
            return {"rows": rows, "selected": selected, "core": core, "routes": routes,
                    "unattributed": unresolved, "trend": trend, "bucketSeconds": bucket,
                    "since": since, "now": now, "gaps": gaps, "started": self.started,
                    "retentionDays": RETENTION_DAYS, "timezone": "Asia/Tokyo"}


class Collector:
    def __init__(self, store, controller=None):
        self.store = store
        self.controller = controller or Controller()
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.sampling_lock = threading.RLock()
        self.lock = threading.RLock()
        self.previous = None
        self.previous_time = None
        self.previous_monotonic = None
        self.active = []
        self.status = "connecting"
        self.error = "正在连接 Clash Verge…"
        self.last_sample = None
        self.rate = {"upload": 0, "download": 0}

    def ingest(self, snapshot, now=None, monotonic=None):
        with self.sampling_lock:
            if not self.paused.is_set():
                self._ingest(snapshot, now, monotonic)

    def set_paused(self, paused):
        with self.sampling_lock:
            self.previous = None
            self.paused.set() if paused else self.paused.clear()
            with self.lock:
                self.status = "paused" if paused else "connecting"
                self.error = "采集已暂停；可从菜单栏恢复。" if paused else "正在恢复采集…"
                self.rate = {"upload": 0, "download": 0}
                self.active = []
            self.store.gap(time.time(), "用户暂停采集" if paused else "恢复采集，重新建立基线")
            self.store.flush()

    def _ingest(self, snapshot, now=None, monotonic=None):
        now = time.time() if now is None else now
        mono = time.monotonic() if monotonic is None else monotonic
        connections = snapshot.get("connections") or []
        totals = (int(snapshot.get("uploadTotal", 0)), int(snapshot.get("downloadTotal", 0)))
        current = {c["id"]: (int(c.get("upload", 0)), int(c.get("download", 0))) for c in connections}
        elapsed = mono - self.previous_monotonic if self.previous_monotonic is not None else 0
        wall_elapsed = now - self.previous_time if self.previous_time is not None else 0
        baseline = self.previous is None or elapsed > 10 or wall_elapsed > 10 or elapsed <= 0
        if self.previous is not None and any(v < p for v, p in zip(totals, self.previous[0])):
            baseline = True
            self.store.gap(now, "代理内核计数器重置")
        elif self.previous is not None and (elapsed > 10 or wall_elapsed > 10):
            self.store.gap(now, "电脑休眠或采集间隔过长，已重新建立基线")
        rows, active = [], []
        for connection in connections:
            desc = describe(connection, self.controller.proxies)
            up, down = current[connection["id"]]
            prev = self.previous[1].get(connection["id"], (0, 0)) if self.previous else (up, down)
            du, dd = (0, 0) if baseline else (max(0, up-prev[0]), max(0, down-prev[1]))
            if du or dd:
                rows.append((desc, du, dd))
            active.append({**desc, "id": connection["id"], "upload": up, "download": down,
                           "uploadRate": du / elapsed if not baseline else 0,
                           "downloadRate": dd / elapsed if not baseline else 0})
        gu, gd = (0, 0) if baseline else tuple(max(0, v-p) for v, p in zip(totals, self.previous[0]))
        if not baseline:
            self.store.record(now, rows, gu, gd, elapsed)
        with self.lock:
            self.active = sorted(active, key=lambda c: c["uploadRate"] + c["downloadRate"], reverse=True)
            self.rate = {"upload": gu / elapsed if not baseline else 0, "download": gd / elapsed if not baseline else 0}
            self.status, self.error, self.last_sample = "connected", "", now
        self.previous = (totals, current)
        self.previous_time, self.previous_monotonic = now, mono

    def live(self):
        with self.lock:
            return {"status": self.status, "error": self.error, "lastSample": self.last_sample,
                    "rate": self.rate, "active": list(self.active), "version": self.controller.version,
                    "interval": INTERVAL, "endpoint": "本机 Unix Socket" if self.controller.endpoint and self.controller.endpoint[0] == "unix" else "本机 HTTP"}

    def run(self):
        last_proxies = 0
        self.store.gap(time.time(), "采集器启动，建立新基线；停止期间的流量不补计")
        while not self.stop.is_set():
            if self.paused.is_set():
                self.stop.wait(0.25)
                continue
            started = time.monotonic()
            try:
                if self.controller.endpoint is None:
                    self.controller.discover()
                    last_proxies = started
                if started - last_proxies > 60:
                    self.controller.refresh_proxies()
                    last_proxies = started
                self.ingest(self.controller.get("/connections"))
                self.stop.wait(max(0.05, INTERVAL - (time.monotonic() - started)))
            except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException, RuntimeError):
                if self.paused.is_set():
                    continue
                if self.previous is not None:
                    self.store.gap(time.time(), "Clash 连接中断，恢复后重新建立基线")
                self.previous = None
                self.controller.endpoint = None
                with self.lock:
                    self.status = "disconnected"
                    self.error = "暂时无法读取 Clash Verge，请确认代理正在运行；5 秒后自动重连。"
                    self.rate = {"upload": 0, "download": 0}
                    self.active = []
                self.stop.wait(5)
        self.store.flush()


def safe_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r")) else text


def make_handler(store, collector, port, control_token=""):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, content_type, code=200, filename=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self.send("Forbidden host", "text/plain", 403)
                return
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query)
            arg = lambda key, default: query.get(key, [default])[0]
            if parsed.path == "/api/health":
                self.send(json.dumps({"app": "proxy-meter", "instance": INSTANCE, "version": "1.0.0", "pid": os.getpid(), "status": collector.live()["status"]}), "application/json")
            elif parsed.path in ("/api/stats", "/api/export"):
                period, scope, group, search = arg("period", "today"), arg("scope", "proxy"), arg("group", "domain"), arg("q", "")[:200]
                if period not in ("today", "24h", "7d", "30d", "all") or scope not in ("proxy", "direct", "unknown", "all") or group not in ("domain", "app", "node"):
                    self.send('{"error":"无效筛选参数"}', "application/json", 400)
                    return
                report = store.report(period, scope, group, search)
                if parsed.path == "/api/export":
                    output = io.StringIO()
                    writer = csv.writer(output)
                    writer.writerow([{"domain": "域名", "app": "应用", "node": "节点"}[group], "上传字节", "下载字节", "总字节", "域名数", "应用数", "最近活跃（日本时间）"])
                    for row in report["rows"]:
                        writer.writerow([safe_cell(row["name"]), row["upload"], row["download"], row["upload"]+row["download"], row["domains"], row["apps"], dt.datetime.fromtimestamp(row["lastSeen"], TZ).isoformat()])
                    self.send("\ufeff" + output.getvalue(), "text/csv; charset=utf-8", filename="proxy-traffic.csv")
                else:
                    report["live"] = collector.live()
                    self.send(json.dumps(report, ensure_ascii=False), "application/json; charset=utf-8")
            elif parsed.path in ("/", "/app.js", "/style.css"):
                name = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}[parsed.path]
                mime = {"/": "text/html", "/app.js": "text/javascript", "/style.css": "text/css"}[parsed.path]
                self.send((ROOT / "static" / name).read_bytes(), mime + "; charset=utf-8")
            elif parsed.path == "/favicon.ico":
                self.send(b"", "image/x-icon", 204)
            else:
                self.send("Not found", "text/plain", 404)

        def do_POST(self):
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self.send("Forbidden host", "text/plain", 403)
                return
            supplied = self.headers.get("X-FlowMeter-Control", "")
            if not control_token or not secrets.compare_digest(supplied, control_token):
                self.send('{"error":"unauthorized"}', "application/json", 403)
                return
            if self.path not in ("/api/pause", "/api/resume"):
                self.send("Not found", "text/plain", 404)
                return
            collector.set_paused(self.path == "/api/pause")
            self.send(json.dumps({"status": collector.live()["status"]}), "application/json")
    return Handler


def main():
    parser = argparse.ArgumentParser(description="流向 · 本地代理流量统计")
    parser.add_argument("--port", type=int, default=18797)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--parent-pid", type=int, help="Exit when the owning menu bar app exits")
    args = parser.parse_args()
    os.umask(0o077)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(args.data_dir / "traffic.sqlite3")
    collector = Collector(store)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store, collector, args.port, os.environ.get("FLOWMETER_CONTROL_TOKEN", "")))
    thread = threading.Thread(target=collector.run, daemon=True)
    thread.start()
    def stop(*_):
        collector.stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if args.parent_pid:
        def watch_parent():
            while not collector.stop.wait(2):
                try:
                    os.kill(args.parent_pid, 0)
                except ProcessLookupError:
                    stop()
                    return
        threading.Thread(target=watch_parent, daemon=True).start()
    print(f"流向已启动：http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        collector.stop.set()
        thread.join(timeout=10)
        store.flush()
        server.server_close()


if __name__ == "__main__":
    main()

"""忙机入列闸验收夹具共用工具（仅标准库）。

职责：
- 黑盒 HTTP 客户端（urllib），不依赖第三方包；
- 可拉起**隔离的真实 API 子进程**（项目 .venv 的 uvicorn + 临时 SQLite），
  供 splat/twin 等需要杀进程、并发的夹具使用；
- 也可对接已在运行的 API（环境变量 INKRUN_BASE_URL 或 --base-url，
  或自动探测 127.0.0.1:14000），对接时先调 /api/验收/重置 开干净验收窗；
- Checker 提供“少一页先停、失败即非零退出”的统一断言与汇总。

所有路径都按本文件位置推导，从任意 CWD 运行均可。
"""
from __future__ import annotations

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit, urlunsplit
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parents[1]
BACKEND_DIR = WORKSPACE / "backend"
VENV_UVICORN = WORKSPACE / ".venv" / "bin" / "uvicorn"
VENV_PYTHON = WORKSPACE / ".venv" / "bin" / "python"
DEFAULT_EXTERNAL_BASE = "http://127.0.0.1:14000/api"


def encode_url(url: str) -> str:
    """把含中文路径/查询的 URL 按 UTF-8 百分号编码（urllib 不会自动编码非 ASCII）。"""
    parts = urlsplit(url)
    path = quote(parts.path, safe="/%")
    query = quote(parts.query, safe="=&%?")
    return urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))


# --------------------------------------------------------------------------- #
# 断言
# --------------------------------------------------------------------------- #
class Checker:
    def __init__(self, name: str):
        self.name = name
        self.passes = 0
        self.failures: list[tuple[str, str]] = []

    def check(self, cond: bool, label: str, detail: str = "") -> bool:
        if cond:
            self.passes += 1
            print(f"  PASS  {label}")
            return True
        self.failures.append((label, detail))
        print(f"  FAIL  {label} :: {detail}")
        return False

    def require(self, cond: bool, label: str, detail: str = "") -> None:
        if not self.check(cond, label, detail):
            raise AssertionError(f"前置条件不成立，先停：{label} :: {detail}")

    def section(self, title: str) -> None:
        print(f"\n== {title} ==")

    def finish(self) -> int:
        print(f"\n[{self.name}] 断言通过 {self.passes} 条，失败 {len(self.failures)} 条")
        if self.failures:
            print("失败清单：")
            for label, detail in self.failures:
                print(f"  - {label} :: {detail}")
            return 1
        print(f"[{self.name}] 全部验收通过 ✔")
        return 0


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
@dataclass
class Response:
    status: int
    data: Any = None
    text: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def detail_text(self) -> str:
        if isinstance(self.data, dict):
            d = self.data.get("detail")
            if isinstance(d, str):
                return d
            if d is not None:
                return json.dumps(d, ensure_ascii=False)
        return self.text


def http_raw(method: str, url: str, body: Any = None, timeout: float = 20.0) -> Response:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(encode_url(url), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", errors="replace")
        status = e.code
    except (urllib.error.URLError, ConnectionError, OSError) as e:
        return Response(status=0, data=None, text=f"__CONN_ERROR__ {e!r}")
    try:
        parsed = json.loads(text) if text else None
    except json.JSONDecodeError:
        parsed = None
    return Response(status=status, data=parsed, text=text)


class Client:
    """针对某个 /api 根地址的领域客户端。"""

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def _url(self, path: str) -> str:
        if path.startswith("/"):
            return self.base + path
        return self.base + "/" + path

    def req(self, method: str, path: str, body: Any = None, timeout: float = 20.0) -> Response:
        return http_raw(method, self._url(path), body=body, timeout=timeout)

    def get(self, path: str, timeout: float = 20.0) -> Response:
        return self.req("GET", path, timeout=timeout)

    def post(self, path: str, body: Any = None, timeout: float = 20.0) -> Response:
        return self.req("POST", path, {} if body is None else body, timeout=timeout)

    def put(self, path: str, body: Any = None, timeout: float = 20.0) -> Response:
        return self.req("PUT", path, {} if body is None else body, timeout=timeout)

    # --- 领域读法 ------------------------------------------------------- #
    def health(self) -> Response:
        return self.get("/健康", timeout=5)

    def gate(self) -> dict:
        return self.get("/忙机闸").data

    def set_mode(self, mode: str) -> Response:
        return self.put("/忙机闸", {"mode": mode})

    def jobs(self) -> list[dict]:
        return self.get("/作业").data or []

    def heads(self) -> list[dict]:
        return self.get("/机头").data or []

    def locks(self) -> list[dict]:
        return self.get("/独占").data or []

    def events(self, limit: int = 500) -> list[dict]:
        return self.get(f"/事记?limit={limit}").data or []

    def ledger(self, limit: int = 500) -> list[dict]:
        return self.get(f"/忙机闸/口档?limit={limit}").data or []

    def seam(self) -> dict:
        return self.get("/合缝").data or {}

    def reset(self) -> Response:
        return self.post("/验收/重置", {})

    # --- 领域动作 ------------------------------------------------------- #
    def enqueue(self, title: str, head_id: str, pages: int = 1,
                timeout: float = 20.0) -> Response:
        return self.post("/作业", {"title": title, "head_id": head_id, "pages": pages},
                         timeout=timeout)

    def start(self, job_id: int, timeout: float = 20.0) -> Response:
        return self.post(f"/作业/{job_id}/开打", {}, timeout=timeout)

    def finish(self, job_id: int, timeout: float = 20.0) -> Response:
        return self.post(f"/作业/{job_id}/收口", {}, timeout=timeout)

    # --- 查找 ----------------------------------------------------------- #
    def find_jobs(self, title: str) -> list[dict]:
        return [j for j in self.jobs() if j.get("title") == title]

    def find_events(self, needle: str, kind: str | None = None) -> list[dict]:
        out = []
        for e in self.events():
            if needle in (e.get("detail") or "") and (kind is None or e.get("kind") == kind):
                out.append(e)
        return out


# --------------------------------------------------------------------------- #
# 隔离 API 子进程
# --------------------------------------------------------------------------- #
def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class SpawnedAPI:
    """拉起一个真实 uvicorn 进程，使用独立临时 DB；支持 SIGKILL 与同库重启。"""

    def __init__(self, delay_ms: int = 0, default_mode: str | None = None,
                 port: int | None = None):
        self.port = port or free_port()
        self.base = f"http://127.0.0.1:{self.port}/api"
        self.tmpdir = Path(tempfile.mkdtemp(prefix="inkrun-fixture-"))
        self.db_path = self.tmpdir / "inkrun.db"
        self.log_path = self.tmpdir / "uvicorn.log"
        self.delay_ms = delay_ms
        self.default_mode = default_mode
        self.proc: subprocess.Popen | None = None
        self._logf = None

    def _command(self) -> list[str]:
        if VENV_UVICORN.exists():
            return [str(VENV_UVICORN), "app.main:app", "--host", "127.0.0.1",
                    "--port", str(self.port)]
        py = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
        return [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                "--port", str(self.port)]

    def start(self, delay_ms: int | None = None) -> Client:
        if delay_ms is not None:
            self.delay_ms = delay_ms
        if self._logf is not None:
            try:
                self._logf.close()
            except OSError:
                pass
        env = os.environ.copy()
        env["INKRUN_DB"] = str(self.db_path)
        env["PYTHONPATH"] = str(BACKEND_DIR) + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )
        if self.delay_ms and int(self.delay_ms) > 0:
            env["INKRUN_BUSY_GATE_DELAY_MS"] = str(int(self.delay_ms))
        if self.default_mode:
            env["INKRUN_GATE_DEFAULT_MODE"] = self.default_mode
        self._logf = open(self.log_path, "ab")
        self.proc = subprocess.Popen(
            self._command(),
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=self._logf,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self._wait_health()
        return Client(self.base)

    def _wait_health(self, timeout: float = 45.0) -> None:
        deadline = time.time() + timeout
        last = "尚未开始探测"
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(
                    f"API 进程提前退出 rc={self.proc.returncode}；日志尾部:\n{self.tail_log()}"
                )
            try:
                r = http_raw("GET", self.base + "/健康", timeout=2.0)
                if r.status == 200:
                    return
                last = f"健康检查 status={r.status}"
            except Exception as e:  # noqa: BLE001
                last = repr(e)
            time.sleep(0.25)
        raise RuntimeError(f"API 健康检查超时（{last}）；日志尾部:\n{self.tail_log()}")

    def tail_log(self, n: int = 6000) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")[-n:]
        except OSError:
            return "(uvicorn 日志不可读)"

    def kill(self) -> None:
        """SIGKILL 整个进程组（模拟硬杀 API，确认未落）。"""
        if self.proc is None:
            return
        if self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)

    def restart(self, delay_ms: int = 0) -> Client:
        """杀掉后用同一 DB 文件重新拉起（冷加载）。"""
        self.kill()
        # 等待端口与文件锁释放。
        time.sleep(0.4)
        return self.start(delay_ms=delay_ms)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.kill()
        if self._logf is not None:
            try:
                self._logf.close()
            except OSError:
                pass

    def db_connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=5.0)
        con.row_factory = sqlite3.Row
        return con

    def journal_files(self) -> list[str]:
        return [p.name for p in self.tmpdir.glob("inkrun.db-*")]


# --------------------------------------------------------------------------- #
#  获取客户端：外部已运行 API 优先（带重置），否则拉起隔离实例
# --------------------------------------------------------------------------- #
def _parse_base(argv: list[str]) -> str | None:
    if "--base-url" in argv:
        i = argv.index("--base-url")
        if i + 1 < len(argv):
            return argv[i + 1]
    return os.environ.get("INKRUN_BASE_URL")


def acquire(argv: list[str] | None = None, *, force_spawn: bool = False,
            delay_ms: int = 0) -> tuple[Client, SpawnedAPI | None]:
    argv = list(sys.argv[1:] if argv is None else argv)
    base = _parse_base(argv)
    if base:
        if not base.rstrip("/").endswith("/api"):
            base = base.rstrip("/") + "/api"
        client = Client(base)
        r = client.reset()
        if not r.ok:
            raise RuntimeError(f"对接外部 API 但验收重置失败: {r.status} {r.text[:300]}")
        print(f"[harness] 对接外部 API：{base}（已开验收重置窗）")
        return client, None

    if not force_spawn:
        try:
            r = http_raw("GET", DEFAULT_EXTERNAL_BASE + "/健康", timeout=1.0)
            if r.status == 200:
                client = Client(DEFAULT_EXTERNAL_BASE)
                rr = client.reset()
                if rr.ok:
                    print(f"[harness] 探测到运行中的 API：{DEFAULT_EXTERNAL_BASE}（已重置验收窗）")
                    return client, None
                print(f"[harness] 14000 有服务但重置失败({rr.status})，改为拉起隔离实例")
        except Exception:  # noqa: BLE001
            pass

    srv = SpawnedAPI(delay_ms=delay_ms)
    client = srv.start()
    print(f"[harness] 拉起隔离 API：{srv.base}（DB={srv.db_path}，delay={delay_ms}ms）")
    return client, srv


# --------------------------------------------------------------------------- #
#  场景小助手
# --------------------------------------------------------------------------- #
def setup_owner(client: Client, head_id: str, title: str, pages: int = 1,
                checker: Checker | None = None) -> int:
    """占机：入队 owner 稿并开打落独占闩，返回 owner job id。"""
    r = client.enqueue(title, head_id, pages)
    if checker is not None:
        checker.require(r.ok, f"owner 稿《{title}》入队成功", f"status={r.status} {r.text[:200]}")
    if not r.ok:
        raise AssertionError(f"owner 入队失败 {r.status}: {r.text[:300]}")
    owner_id = r.data["id"]
    rs = client.start(owner_id)
    if checker is not None:
        checker.require(rs.ok, f"owner 作业#{owner_id} 开打并落闩", f"status={rs.status} {rs.text[:200]}")
    if not rs.ok:
        raise AssertionError(f"owner 开打失败 {rs.status}: {rs.text[:300]}")
    return int(owner_id)


def lock_for(client: Client, head_id: str) -> dict | None:
    for lk in client.locks():
        if lk.get("head_id") == head_id:
            return lk
    return None


def head_state(client: Client, head_id: str) -> str | None:
    for h in client.heads():
        if h.get("id") == head_id:
            return h.get("state")
    return None


def ids(rows: list[dict], key: str = "id") -> list[Any]:
    return [r.get(key) for r in rows]

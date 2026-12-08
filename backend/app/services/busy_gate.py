"""忙机入列闸调度层（提交册新开的唯一入列裁决权威）。

路由 ``POST /api/作业`` 不再直接调用 ``spool.enqueue``，而是经
:func:`submit_enqueue` 裁决：

1. 读落库闸档 ``gate_state.mode``（queue / reject，冷加载可读，可运行期切换）；
2. 只认独占闩 ``locks.held`` + 机头态判定目标机头是否忙——前端灰显/禁用
   不算数，列里已有稿的“再点开打/同号连击”走 ``spool.start_print``，不进本闸；
3. 机头空闲：两档都直接入列（decision='idle_accepted'，事记 kind='入队'）；
4. 机头忙：按闸档**只**派发到
   - :mod:`app.services.busy_gate_queue`（排队档：写 jobs 可核排队），或
   - :mod:`app.services.busy_gate_reject`（拒入档：409 且 jobs 无稿）。

排队与拒入两套账目由两个包各自在同一事务内落齐（列册 jobs / 口档
gate_ledger / 事记 events），杀进程中断时未提交事务整体回滚，不留半截稿。
"""
from __future__ import annotations

import time
from typing import Any

from app.config import BUSY_GATE_DELAY_MS, GATE_DEFAULT_MODE
from app.db import db, log, one, rows
from app.services.busy_gate_queue import adjudicate as queue_adjudicate
from app.services.busy_gate_reject import adjudicate as reject_adjudicate

GATE_NAME = "忙机入列闸"
MODES = ("queue", "reject")
MODE_LABELS = {"queue": "排队档", "reject": "拒入档"}
MODE_HINTS = {
    "queue": "忙机时新稿仍写入可核排队，所有者收口释放独占闩后即可开打",
    "reject": "忙机时提交当场失败（409），假脱机列册不出现该稿",
}

# 裁决注册表：两个目录包是仅有的两个忙机裁决实现，拨档即换实现。
STRATEGIES = {
    "queue": queue_adjudicate,
    "reject": reject_adjudicate,
}


def _ensure_state(con) -> None:
    con.execute(
        "INSERT OR IGNORE INTO gate_state(id, mode) VALUES (1, ?)",
        (GATE_DEFAULT_MODE,),
    )


def get_mode() -> str:
    with db() as con:
        _ensure_state(con)
        row = one(con, "SELECT mode FROM gate_state WHERE id=1")
    mode = (row or {}).get("mode")
    return mode if mode in MODES else GATE_DEFAULT_MODE


def _busy_heads(con) -> list[dict[str, Any]]:
    return rows(
        con,
        """
        SELECT h.id AS head_id, h.name AS head_name, h.state AS head_state,
               l.job_id AS held_job_id, l.since AS since
          FROM locks l
          JOIN heads h ON h.id = l.head_id
         WHERE l.held = 1 AND l.job_id IS NOT NULL
         ORDER BY h.id
        """,
    )


def get_gate() -> dict[str, Any]:
    with db() as con:
        _ensure_state(con)
        state = one(con, "SELECT mode, updated_at FROM gate_state WHERE id=1")
        busy = _busy_heads(con)
    mode = (state or {}).get("mode") if state else GATE_DEFAULT_MODE
    if mode not in MODES:
        mode = GATE_DEFAULT_MODE
    return {
        "闸": GATE_NAME,
        "档": mode,
        "档名": MODE_LABELS[mode],
        "档说明": MODE_HINTS[mode],
        "更新时间": (state or {}).get("updated_at"),
        "忙机头": busy,
        "忙机头数": len(busy),
        "可选档": [
            {"档": m, "档名": MODE_LABELS[m], "说明": MODE_HINTS[m]} for m in MODES
        ],
    }


def set_mode(mode: str) -> dict[str, Any]:
    if mode not in MODES:
        raise ValueError(f"未知闸档：{mode}（只支持 queue=排队档 / reject=拒入档）")
    with db() as con:
        _ensure_state(con)
        con.execute(
            "UPDATE gate_state SET mode=?, updated_at=datetime('now') WHERE id=1",
            (mode,),
        )
        log(
            con,
            "闸档切换",
            f"{GATE_NAME}拨到{MODE_LABELS[mode]}（{mode}）：{MODE_HINTS[mode]}",
        )
    return get_gate()


def list_ledger(limit: int = 200) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 200), 1000))
    with db() as con:
        return rows(
            con,
            "SELECT * FROM gate_ledger ORDER BY id DESC LIMIT ?",
            (limit,),
        )


def _is_head_busy(con, head_id: str) -> tuple[bool, dict[str, Any] | None, dict[str, Any] | None]:
    head = one(con, "SELECT * FROM heads WHERE id=?", (head_id,))
    if not head:
        raise ValueError("机头不存在")
    lock = one(
        con,
        """
        SELECT l.head_id, l.job_id, l.held, l.since, h.state AS head_state, h.name AS head_name
          FROM locks l JOIN heads h ON h.id = l.head_id
         WHERE l.head_id = ?
        """,
        (head_id,),
    )
    busy = bool(lock and lock["held"] and lock["job_id"] is not None)
    return busy, head, lock


def _insert_idle(con, *, title: str, head_id: str, pages: int, mode: str) -> dict[str, Any]:
    """空闲机头直接入列：两档下都成功，账目走既有假脱机列。"""
    pages = max(1, int(pages))
    mx = one(
        con,
        "SELECT COALESCE(MAX(queue_pos),0) AS m FROM jobs WHERE status IN ('排队','挂起')",
    )
    pos = int(mx["m"]) + 1
    cur = con.execute(
        """
        INSERT INTO jobs(title, head_id, pages, status, queue_pos, note, gate_mode, gate_decision)
        VALUES (?, ?, ?, '排队', ?, ?, ?, '空闲入列')
        """,
        (
            title,
            head_id,
            pages,
            pos,
            f"机头 {head_id} 空闲，直接入假脱机（闸档={MODE_LABELS[mode]}）",
            mode,
        ),
    )
    job_id = int(cur.lastrowid)
    job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))
    detail = (
        f"《{title}》提交到空闲机头 {head_id}：{MODE_LABELS[mode]} 下不触发忙机裁决，"
        f"直接入假脱机作业#{job_id}，位次 {pos}"
    )
    led = con.execute(
        """
        INSERT INTO gate_ledger(
            title, head_id, pages, mode, busy, decision, job_id, detail
        ) VALUES (?, ?, ?, ?, 0, 'idle_accepted', ?, ?)
        """,
        (title, head_id, pages, mode, job_id, detail),
    )
    log(
        con,
        "入队",
        f"作业#{job_id}《{title}》空闲机头 {head_id} 直接进假脱机，位次 {pos}（{MODE_LABELS[mode]}）",
    )
    return {
        "http": 200,
        "闸": GATE_NAME,
        "档": mode,
        "档名": MODE_LABELS[mode],
        "裁决": "idle_accepted",
        "文案": detail,
        "busy": False,
        "head_id": head_id,
        "owner_job_id": None,
        "queue_pos": pos,
        "job": job,
        "ledger_id": int(led.lastrowid),
    }


def submit_enqueue(title: str, head_id: str, pages: int) -> dict[str, Any]:
    """提交册新稿的唯一入列裁决入口，返回可直接序列化的裁决结果。"""
    title = (title or "").strip()
    if not title:
        raise ValueError("标题不能为空")
    mode = get_mode()

    with db() as con:
        busy, head, lock = _is_head_busy(con, head_id)
        if not busy:
            verdict = _insert_idle(
                con, title=title, head_id=head_id, pages=pages, mode=mode
            )
        else:
            # 拨档即换包：queue -> busy_gate_queue.adjudicate；reject -> busy_gate_reject.adjudicate。
            verdict = STRATEGIES[mode](
                con, title=title, head=head, lock=lock, pages=pages
            )

        # 验收混沌缝：在全部落账之后、事务提交之前驻留，制造“确认未落”的杀进程窗口。
        # 默认 0（不驻留）；仅 splat 夹具以环境变量打开。
        if BUSY_GATE_DELAY_MS > 0:
            time.sleep(BUSY_GATE_DELAY_MS / 1000.0)

    return verdict


def reset_acceptance() -> dict[str, Any]:
    """验收窗重置：清空作业/事记/口档并把机头、闩、纸道、策略复位到种子态。

    仅为可重复验收与夹具外部连接模式提供；不影响正式裁决代码路径。
    """
    with db() as con:
        con.execute("DELETE FROM jobs")
        con.execute("DELETE FROM events")
        con.execute("DELETE FROM gate_ledger")
        con.execute("DELETE FROM sqlite_sequence WHERE name IN ('jobs','events','gate_ledger')")
        con.execute("UPDATE heads SET state='空闲', pages_done=0")
        con.execute("UPDATE locks SET job_id=NULL, held=0, since=NULL")
        con.execute("UPDATE paper_path SET jammed=0, sheet_in_path=0, note='纸道清空' WHERE id=1")
        con.execute(
            "UPDATE policy SET exclusive_mode='独占开打', jam_fate='卡纸挂起', "
            "cancel_releases=1, requeue_front=0 WHERE id=1"
        )
        con.execute(
            "UPDATE gate_state SET mode=?, updated_at=datetime('now') WHERE id=1",
            (GATE_DEFAULT_MODE,),
        )
        log(con, "验收重置", "验收窗已重置：列册、事记、口档清空，机头/独占闩/纸道/策略复位")
    return get_gate()

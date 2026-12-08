"""忙机入列闸 · 排队档（busy_gate_queue）。

裁决语义（本档唯一权威实现）：
- 提交目标机头正被独占闩占住（hold-owner 未收口）时，新稿**仍然写入**
  假脱机列册 ``jobs``（status='排队'，带位次与闸留痕列）；
- 同一事务内写闸口档 ``gate_ledger``（decision='queued'，关联 job_id）
  与事记 ``events``（kind='忙机入列'）；
- 提交确认返回 200 与可核作业行；所有者收口释放独占闩后，该稿可经
  开打手 ``POST /api/作业/{id}/开打`` 正常开打。

本包只负责“忙机 + queue 档”的裁决落账；空闲机头入列与档位切换在
``app.services.busy_gate`` 调度层处理。拒入档见
``app.services.busy_gate_reject``，两档账目互不串档。
"""
from __future__ import annotations

from typing import Any

from app.db import log, one

MODE = "queue"
MODE_LABEL = "排队档"
DECISION = "queued"
EVENT_KIND = "忙机入列"


def queue_position(con) -> int:
    mx = one(
        con,
        "SELECT COALESCE(MAX(queue_pos), 0) AS m FROM jobs WHERE status IN ('排队','挂起')",
    )
    return int(mx["m"]) + 1


def adjudicate(con, *, title: str, head: dict[str, Any], lock: dict[str, Any] | None,
               pages: int) -> dict[str, Any]:
    """在调用方开启的事务 ``con`` 内完成排队档裁决与全部落账。"""
    head_id = head["id"]
    owner_job_id = lock["job_id"] if lock and lock.get("job_id") is not None else None
    pages = max(1, int(pages))
    pos = queue_position(con)

    cur = con.execute(
        """
        INSERT INTO jobs(
            title, head_id, pages, status, queue_pos, note, gate_mode, gate_decision
        ) VALUES (?, ?, ?, '排队', ?, ?, ?, ?)
        """,
        (
            title,
            head_id,
            pages,
            pos,
            f"忙机入列闸·排队档：机头 {head_id} 正被作业#{owner_job_id} 独占，"
            "新稿已入可核排队，待所有者收口释闩后开打",
            MODE,
            "忙机入列",
        ),
    )
    job_id = int(cur.lastrowid)
    job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))

    detail = (
        f"《{title}》指向忙机头 {head_id}（hold-owner 作业#{owner_job_id} 独占中）；"
        f"忙机入列闸拨在{MODE_LABEL}，裁决入列：作业#{job_id} 落假脱机位次 {pos}，"
        "列册可核；待所有者收口释放独占闩后即可开打"
    )
    led = con.execute(
        """
        INSERT INTO gate_ledger(
            title, head_id, pages, mode, busy, decision, job_id, detail
        ) VALUES (?, ?, ?, ?, 1, 'queued', ?, ?)
        """,
        (title, head_id, pages, MODE, job_id, detail),
    )
    ledger_id = int(led.lastrowid)
    log(con, EVENT_KIND, detail)

    return {
        "http": 200,
        "闸": "忙机入列闸",
        "档": MODE,
        "档名": MODE_LABEL,
        "裁决": "queued",
        "文案": detail,
        "busy": True,
        "head_id": head_id,
        "owner_job_id": owner_job_id,
        "queue_pos": pos,
        "job": job,
        "ledger_id": ledger_id,
    }

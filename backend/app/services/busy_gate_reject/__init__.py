"""忙机入列闸 · 拒入档（busy_gate_reject）。

裁决语义（本档唯一权威实现）：
- 提交目标机头正被独占闩占住时，新稿**当场裁决拒入**：API 返回 409，
  失败文案说明机头被哪一个 hold-owner 独占、应待机头空闲后再交；
- **绝不向假脱机列册 ``jobs`` 写任何行**——收口后列册也不得冒出该稿；
- 同一事务内只写闸口档 ``gate_ledger``（decision='rejected'，job_id=NULL）
  与事记 ``events``（kind='忙机拒入'），留下可核的拒入账；
- 拒入是“按目标机头忙闲”的局部裁决，不是全局禁提：空闲机头（含另一机头
  乙）在本档下提交仍由调度层走空闲入列，两档对照均成功。

与 ``app.services.busy_gate_queue`` 的排队档严格互斥：调度层按
``gate_state.mode`` 只调用本包或排队包之一，不存在一稿两裁。
"""
from __future__ import annotations

from typing import Any

from app.db import log

MODE = "reject"
MODE_LABEL = "拒入档"
DECISION = "rejected"
EVENT_KIND = "忙机拒入"


def adjudicate(con, *, title: str, head: dict[str, Any], lock: dict[str, Any] | None,
               pages: int) -> dict[str, Any]:
    """在调用方开启的事务 ``con`` 内完成拒入档裁决与拒入账落写。

    注意：本函数不插入 jobs 行；调用方据返回的 ``http=409`` 在事务提交后
    向客户端抛 HTTP 409，而拒入档口与事记已经持久化。
    """
    head_id = head["id"]
    owner_job_id = lock["job_id"] if lock and lock.get("job_id") is not None else None
    pages = max(1, int(pages))

    detail = (
        f"《{title}》指向忙机头 {head_id}（hold-owner 作业#{owner_job_id} 独占中）；"
        f"忙机入列闸拨在{MODE_LABEL}，裁决当场拒入：提交失败，假脱机列册不写该稿，"
        "请待所有者收口、独占闩释放后再提交"
    )
    led = con.execute(
        """
        INSERT INTO gate_ledger(
            title, head_id, pages, mode, busy, decision, job_id, detail
        ) VALUES (?, ?, ?, ?, 1, 'rejected', NULL, ?)
        """,
        (title, head_id, pages, MODE, detail),
    )
    ledger_id = int(led.lastrowid)
    log(con, EVENT_KIND, detail)

    return {
        "http": 409,
        "闸": "忙机入列闸",
        "档": MODE,
        "档名": MODE_LABEL,
        "裁决": "rejected",
        "文案": detail,
        "busy": True,
        "head_id": head_id,
        "owner_job_id": owner_job_id,
        "queue_pos": None,
        "job": None,
        "ledger_id": ledger_id,
    }

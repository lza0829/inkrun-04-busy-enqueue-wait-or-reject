from __future__ import annotations
from app.db import db, one, log
from app.config import GATE_DEFAULT_MODE


def seed_if_empty() -> None:
    with db() as con:
        if one(con, "SELECT id FROM heads LIMIT 1"):
            # 旧库也要保证闸档行存在（冷加载可读）。
            con.execute(
                "INSERT OR IGNORE INTO gate_state(id, mode) VALUES (1, ?)",
                (GATE_DEFAULT_MODE,),
            )
            return
        con.execute(
            "INSERT INTO heads(id, name, media, state, pages_done) VALUES (?,?,?,?,?)",
            ("head-a", "前台喷墨甲", "A4 普通纸", "空闲", 0),
        )
        con.execute(
            "INSERT INTO heads(id, name, media, state, pages_done) VALUES (?,?,?,?,?)",
            ("head-b", "仓储激光乙", "A4 普通纸", "空闲", 0),
        )
        con.execute(
            "INSERT INTO locks(head_id, job_id, held, since) VALUES (?,?,?,?)",
            ("head-a", None, 0, None),
        )
        con.execute(
            "INSERT INTO locks(head_id, job_id, held, since) VALUES (?,?,?,?)",
            ("head-b", None, 0, None),
        )
        con.execute(
            "INSERT INTO paper_path(id, jammed, sheet_in_path, note) VALUES (1, 0, 0, '纸道清空')",
        )
        con.execute(
            "INSERT INTO policy(id, exclusive_mode, jam_fate, cancel_releases, requeue_front) VALUES (1,?,?,?,?)",
            ("独占开打", "卡纸挂起", 1, 0),
        )
        con.execute(
            "INSERT INTO gate_state(id, mode, updated_at) VALUES (1, ?, datetime('now'))",
            (GATE_DEFAULT_MODE,),
        )
        log(con, "种子", "机头甲乙、假脱机策略与忙机入列闸已落库")

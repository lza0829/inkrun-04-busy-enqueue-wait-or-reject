from __future__ import annotations
from app.db import db, rows, one, log


def list_heads():
    with db() as con:
        return rows(con, "SELECT * FROM heads ORDER BY id")


def list_jobs():
    with db() as con:
        return rows(con, "SELECT * FROM jobs ORDER BY queue_pos, id")


def list_locks():
    with db() as con:
        return rows(
            con,
            """SELECT l.head_id, l.job_id, l.held, l.since, h.name AS head_name, h.state AS head_state
               FROM locks l JOIN heads h ON h.id = l.head_id ORDER BY l.head_id""",
        )


def get_paper():
    with db() as con:
        return one(con, "SELECT * FROM paper_path WHERE id = 1")


def get_policy():
    with db() as con:
        return one(con, "SELECT * FROM policy WHERE id = 1")


def save_policy(body: dict):
    with db() as con:
        con.execute(
            """UPDATE policy SET exclusive_mode=?, jam_fate=?, cancel_releases=?, requeue_front=?
               WHERE id=1""",
            (
                body.get("exclusive_mode", "独占开打"),
                body.get("jam_fate", "卡纸挂起"),
                1 if body.get("cancel_releases", True) else 0,
                1 if body.get("requeue_front", False) else 0,
            ),
        )
        log(con, "策略", "假脱机策略已保存")
        return one(con, "SELECT * FROM policy WHERE id = 1")


def enqueue(title: str, head_id: str, pages: int):
    with db() as con:
        head = one(con, "SELECT * FROM heads WHERE id=?", (head_id,))
        if not head:
            raise ValueError("机头不存在")
        mx = one(con, "SELECT COALESCE(MAX(queue_pos),0) AS m FROM jobs WHERE status IN ('排队','挂起')")
        pos = int(mx["m"]) + 1
        cur = con.execute(
            "INSERT INTO jobs(title, head_id, pages, status, queue_pos) VALUES (?,?,?,?,?)",
            (title, head_id, max(1, pages), "排队", pos),
        )
        jid = cur.lastrowid
        log(con, "入队", f"作业#{jid}《{title}》进假脱机，位次 {pos}")
        return one(con, "SELECT * FROM jobs WHERE id=?", (jid,))


def start_print(job_id: int):
    with db() as con:
        job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))
        if not job:
            raise ValueError("作业不存在")
        if job["status"] not in ("排队", "挂起"):
            raise ValueError(f"作业状态为{job['status']}，不能开打")
        paper = one(con, "SELECT * FROM paper_path WHERE id=1")
        if paper and paper["jammed"]:
            raise ValueError("纸道卡纸，禁止开打")
        lock = one(con, "SELECT * FROM locks WHERE head_id=?", (job["head_id"],))
        if lock and lock["held"] and lock["job_id"] not in (None, job_id):
            raise ValueError("机头已被其它作业独占")
        # 条件落闩：把“查闩—落闩”收进同一条写语句，串行化并发开打，
        # 避免两条不同作业同时通过前置检查后互相覆盖独占闩。
        claim = con.execute(
            "UPDATE locks SET job_id=?, held=1, since=datetime('now') "
            "WHERE head_id=? AND (held=0 OR job_id=?)",
            (job_id, job["head_id"], job_id),
        )
        if claim.rowcount == 0:
            raise ValueError("机头已被其它作业独占")
        con.execute("UPDATE heads SET state=? WHERE id=?", ("开打中", job["head_id"]))
        con.execute(
            "UPDATE jobs SET status=?, queue_pos=0, note=? WHERE id=?",
            ("开打中", "机头独占已落闩", job_id),
        )
        con.execute(
            "UPDATE paper_path SET sheet_in_path=1, note=? WHERE id=1",
            ("纸道有张在途",),
        )
        log(con, "开打", f"作业#{job_id} 独占机头 {job['head_id']}")
        return one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))


def finish_print(job_id: int):
    with db() as con:
        job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))
        if not job:
            raise ValueError("作业不存在")
        if job["status"] != "开打中":
            raise ValueError("仅开打中作业可收口")
        paper = one(con, "SELECT * FROM paper_path WHERE id=1")
        if paper and paper["jammed"]:
            raise ValueError("卡纸未清，不能收口成功")
        con.execute(
            "UPDATE jobs SET status=?, note=? WHERE id=?",
            ("已完成", "假脱机收口", job_id),
        )
        con.execute(
            "UPDATE heads SET state=?, pages_done=pages_done+? WHERE id=?",
            ("空闲", job["pages"], job["head_id"]),
        )
        con.execute(
            "UPDATE locks SET job_id=NULL, held=0, since=NULL WHERE head_id=?",
            (job["head_id"],),
        )
        con.execute(
            "UPDATE paper_path SET sheet_in_path=0, note=? WHERE id=1",
            ("纸道清空",),
        )
        log(con, "收口", f"作业#{job_id} 完成，释放独占")
        return one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))


def set_jam(jammed: bool, note: str = ""):
    with db() as con:
        policy = one(con, "SELECT * FROM policy WHERE id=1")
        con.execute(
            "UPDATE paper_path SET jammed=?, note=? WHERE id=1",
            (1 if jammed else 0, note or ("卡纸检出" if jammed else "卡纸已清")),
        )
        if jammed:
            active = rows(con, "SELECT * FROM jobs WHERE status='开打中'")
            fate = (policy or {}).get("jam_fate") or "卡纸挂起"
            for j in active:
                if fate == "卡纸作废":
                    con.execute(
                        "UPDATE jobs SET status=?, note=? WHERE id=?",
                        ("已作废", "卡纸作废", j["id"]),
                    )
                    con.execute(
                        "UPDATE locks SET job_id=NULL, held=0, since=NULL WHERE head_id=?",
                        (j["head_id"],),
                    )
                    con.execute("UPDATE heads SET state=? WHERE id=?", ("空闲", j["head_id"]))
                else:
                    con.execute(
                        "UPDATE jobs SET status=?, note=? WHERE id=?",
                        ("挂起", "卡纸挂起待清", j["id"]),
                    )
                    con.execute("UPDATE heads SET state=? WHERE id=?", ("卡纸", j["head_id"]))
            log(con, "卡纸", f"纸道卡纸 · 命运={fate}")
        else:
            for h in rows(con, "SELECT * FROM heads WHERE state='卡纸'"):
                lock = one(con, "SELECT * FROM locks WHERE head_id=?", (h["id"],))
                if lock and lock["held"]:
                    con.execute("UPDATE heads SET state=? WHERE id=?", ("开打中", h["id"]))
                else:
                    con.execute("UPDATE heads SET state=? WHERE id=?", ("空闲", h["id"]))
            log(con, "清卡", "纸道卡纸已清除")
        return one(con, "SELECT * FROM paper_path WHERE id=1")


def cancel_job(job_id: int):
    with db() as con:
        job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))
        if not job:
            raise ValueError("作业不存在")
        if job["status"] in ("已完成", "已取消", "已作废"):
            raise ValueError("终态作业不能取消")
        policy = one(con, "SELECT * FROM policy WHERE id=1")
        release = bool((policy or {}).get("cancel_releases", 1))
        con.execute(
            "UPDATE jobs SET status=?, note=? WHERE id=?",
            ("已取消", "操作员取消", job_id),
        )
        if release or job["status"] == "开打中":
            con.execute(
                "UPDATE locks SET job_id=NULL, held=0, since=NULL WHERE head_id=? AND (job_id=? OR held=1)",
                (job["head_id"], job_id),
            )
            con.execute("UPDATE heads SET state=? WHERE id=?", ("空闲", job["head_id"]))
            con.execute(
                "UPDATE paper_path SET sheet_in_path=0, note=? WHERE id=1",
                ("取消后纸道清空",),
            )
        log(con, "取消", f"作业#{job_id} 已取消 · 释放独占={1 if release else 0}")
        return one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))


def requeue_job(job_id: int):
    with db() as con:
        job = one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))
        if not job:
            raise ValueError("作业不存在")
        if job["status"] not in ("挂起", "已取消", "已作废"):
            raise ValueError("仅挂起/取消/作废可重排队")
        policy = one(con, "SELECT * FROM policy WHERE id=1")
        front = bool((policy or {}).get("requeue_front", 0))
        if front:
            con.execute("UPDATE jobs SET queue_pos = queue_pos + 1 WHERE status='排队'")
            pos = 1
        else:
            mx = one(con, "SELECT COALESCE(MAX(queue_pos),0) AS m FROM jobs WHERE status='排队'")
            pos = int(mx["m"]) + 1
        con.execute(
            "UPDATE jobs SET status=?, queue_pos=?, note=? WHERE id=?",
            ("排队", pos, "重排队入列", job_id),
        )
        lock = one(con, "SELECT * FROM locks WHERE head_id=? AND job_id=?", (job["head_id"], job_id))
        if lock and lock["held"]:
            con.execute(
                "UPDATE locks SET job_id=NULL, held=0, since=NULL WHERE head_id=?",
                (job["head_id"],),
            )
            con.execute("UPDATE heads SET state=? WHERE id=?", ("空闲", job["head_id"]))
        log(con, "重排", f"作业#{job_id} 重回假脱机 · 位次={pos} · 插队={1 if front else 0}")
        return one(con, "SELECT * FROM jobs WHERE id=?", (job_id,))


def verify_seam():
    with db() as con:
        jobs = rows(con, "SELECT * FROM jobs ORDER BY id")
        locks = rows(
            con,
            """SELECT l.head_id, l.job_id, l.held, h.state AS head_state
               FROM locks l JOIN heads h ON h.id = l.head_id""",
        )
        paper = one(con, "SELECT * FROM paper_path WHERE id = 1")
        gate_state = one(con, "SELECT mode FROM gate_state WHERE id=1")
        gate_mode = (gate_state or {}).get("mode", "queue")
        gate_queued = rows(
            con,
            "SELECT id, title, head_id, status, queue_pos FROM jobs "
            "WHERE gate_decision='忙机入列' ORDER BY id",
        )
        issues = []
        for lk in locks:
            if lk["held"] and lk["job_id"]:
                j = one(con, "SELECT * FROM jobs WHERE id=?", (lk["job_id"],))
                if not j:
                    issues.append(f"独占闩挂着不存在的作业#{lk['job_id']}")
                elif j["status"] not in ("开打中", "挂起"):
                    issues.append(f"机头 {lk['head_id']} 仍占作业#{lk['job_id']}，但作业已是{j['status']}")
                if lk["head_state"] == "空闲":
                    issues.append(f"机头 {lk['head_id']} 闩仍占，态却是空闲")
            if not lk["held"] and lk["head_state"] == "开打中":
                issues.append(f"机头 {lk['head_id']} 无闩却显示开打中")
        for j in gate_queued:
            if j["status"] not in ("排队", "开打中", "已完成"):
                issues.append(f"忙机排队稿#{j['id']}《{j['title']}》状态异常：{j['status']}")
            lk = one(con, "SELECT * FROM locks WHERE head_id=?", (j["head_id"],))
            if j["status"] == "排队" and lk and lk["held"] and lk["job_id"] == j["id"]:
                issues.append(f"忙机排队稿#{j['id']} 尚在排队却自己挂了独占闩")
        printing = [j for j in jobs if j["status"] == "开打中"]
        if printing and paper and not paper["sheet_in_path"] and not paper["jammed"]:
            issues.append("有开打中作业，纸道却无在途张")
        return {
            "一致": len(issues) == 0,
            "问题": issues,
            "作业数": len(jobs),
            "开打中": len(printing),
            "纸道卡纸": bool(paper and paper["jammed"]),
            "忙机入列闸档": gate_mode,
            "忙机排队稿数": len(gate_queued),
            "忙机排队稿": gate_queued,
        }


def list_events(limit: int = 80):
    with db() as con:
        return rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))

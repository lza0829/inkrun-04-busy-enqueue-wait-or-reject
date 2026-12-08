#!/usr/bin/env python3
"""fixtures/splat_api_mid_busy_in.py

混沌验收：忙机提交 busy-in-jia 的确认尚未落（服务端已写事务但未提交）时，
SIGKILL 杀掉 API 进程组，再用同一 DB 拉起；随后核对：
  - 列册 jobs 与口档 gate_ledger、事记 events、独占闩、机头态全部退回
    提交前可读快照（事务整体回滚，不留半截 busy-in-jia）；
  - SQLite integrity_check=ok、无遗留回滚日志；
  - 重启后服务健康，重新提交 busy-in-jia 能排队，owner 收口后第二稿能开打完成。

退出码：通过 0；任一不符 1。

实现说明：服务端提供验收时序缝 INKRUN_BUSY_GATE_DELAY_MS——在裁决落账之后、
事务提交之前驻留，使“确认未落”窗口可稳定复现；生产默认 0。
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # fixtures/ 下的 _harness

import _harness as H  # noqa: E402

DELAY_MS = 3000
KILL_AT_SECONDS = 1.2


def signature_jobs(jobs: list[dict]) -> list[tuple]:
    return sorted((j["id"], j["title"], j["head_id"], j["status"], j["queue_pos"]) for j in jobs)


def signature_ledger(rows: list[dict]) -> list[tuple]:
    return sorted((x["id"], x["title"], x["head_id"], x["decision"], x["job_id"], x["mode"])
                 for x in rows)


def signature_events(events: list[dict]) -> list[tuple]:
    return sorted((e["id"], e["kind"], e["detail"]) for e in events)


def signature_locks(locks: list[dict]) -> list[tuple]:
    return sorted((l["head_id"], l["job_id"], l["held"]) for l in locks)


def signature_heads(heads: list[dict]) -> list[tuple]:
    return sorted((h["id"], h["state"], h["pages_done"]) for h in heads)


def main() -> int:
    ck = H.Checker("splat_api_mid_busy_in（提交确认未落杀 API，回滚无半截稿）")
    srv = H.SpawnedAPI(delay_ms=DELAY_MS, default_mode="queue")
    client = None
    owner_a = None
    try:
        ck.section("0. 拉起带提交驻留缝的隔离 API（delay=%dms）" % DELAY_MS)
        client = srv.start()
        ck.require(client.health().ok, "API 健康", "")
        ck.require(client.set_mode("queue").ok, "闸档=queue", "")

        # ---- 1. 提交前现场：hold-owner 占甲 ----------------------------------
        ck.section("1. 建立提交前现场：hold-owner-jia 占 head-a")
        owner_a = H.setup_owner(client, "head-a", "hold-owner-jia", pages=2, checker=ck)
        ck.require(H.lock_for(client, "head-a")["job_id"] == owner_a, "甲闩归 owner", "")

        pre = {
            "jobs": signature_jobs(client.jobs()),
            "ledger": signature_ledger(client.ledger()),
            "events": signature_events(client.events(1000)),
            "locks": signature_locks(client.locks()),
            "heads": signature_heads(client.heads()),
        }
        ck.check(not any(t == "busy-in-jia" for _, t, *_ in pre["jobs"]),
                 "提交前列册无 busy-in-jia", "")
        print(f"[splat] 提交前快照：jobs={len(pre['jobs'])} ledger={len(pre['ledger'])} "
              f"events={len(pre['events'])} owner={owner_a} db={srv.db_path}")

        # ---- 2. 两条控制：后台线程发起 busy-in-jia，确认未落时杀进程 -----------
        ck.section("2. 忙机提交在途（确认未落）→ SIGKILL API")
        outcome: dict = {}

        def victim() -> None:
            try:
                resp = H.Client(srv.base).enqueue("busy-in-jia", "head-a", pages=1, timeout=30)
                outcome["status"] = resp.status
                outcome["text"] = resp.text[:300]
                outcome["data"] = resp.data
            except Exception as e:  # noqa: BLE001
                outcome["exc"] = repr(e)

        t = threading.Thread(target=victim, name="busy-in-victim", daemon=True)
        t.start()
        time.sleep(KILL_AT_SECONDS)
        in_flight = t.is_alive()
        ck.require(in_flight, "杀进程瞬间 busy-in 提交仍在途（事务未提交、确认未落）",
                   f"thread_alive={t.is_alive()} outcome={outcome}")
        print(f"[splat] 提交已在途 {KILL_AT_SECONDS}s，执行 SIGKILL 进程组")
        srv.kill()
        t.join(timeout=15)
        ck.check(not t.is_alive(), "提交客户端线程在连接断开后返回", "")
        conn_broken = outcome.get("status") == 0 or bool(outcome.get("exc")) or \
            (isinstance(outcome.get("status"), int) and outcome["status"] >= 500)
        ck.check(conn_broken, "在途提交客户端观察到 API 被杀/连接中断（未收到成功确认）",
                 str(outcome)[:240])

        # ---- 3. 同库拉起（无驻留缝），冷加载读回 -----------------------------
        ck.section("3. 同一 DB 重新拉起 API 并冷读")
        client = srv.restart(delay_ms=0)
        ck.require(client.health().ok, "重启后 API 健康", srv.tail_log()[-500:])

        post = {
            "jobs": signature_jobs(client.jobs()),
            "ledger": signature_ledger(client.ledger()),
            "events": signature_events(client.events(1000)),
            "locks": signature_locks(client.locks()),
            "heads": signature_heads(client.heads()),
        }
        ck.check(post["jobs"] == pre["jobs"],
                 "列册 jobs 退回提交前快照（无半截 busy-in-jia、无多余作业）",
                 f"pre={pre['jobs']}\npost={post['jobs']}")
        ck.check(post["ledger"] == pre["ledger"],
                 "口档 gate_ledger 退回提交前快照（无半截裁决行）",
                 f"pre={pre['ledger']}\npost={post['ledger']}")
        ck.check(post["events"] == pre["events"],
                 "事记 events 退回提交前快照（忙机入列事记随事务回滚）",
                 f"pre_ids={[e[0] for e in pre['events']]} post_ids={[e[0] for e in post['events']]}")
        ck.check(post["locks"] == pre["locks"], "独占闩退回提交前（owner 占用仍在）",
                 f"pre={pre['locks']} post={post['locks']}")
        ck.check(post["heads"] == pre["heads"], "机头态退回提交前",
                 f"pre={pre['heads']} post={post['heads']}")

        # 直接开库核对：完整性、目标稿零行、无热回滚日志残留
        con = srv.db_connect()
        try:
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
            ck.check(integrity == "ok", "SQLite integrity_check=ok", str(integrity))
            n_jia = con.execute("SELECT COUNT(*) FROM jobs WHERE title='busy-in-jia'").fetchone()[0]
            n_led = con.execute("SELECT COUNT(*) FROM gate_ledger WHERE title='busy-in-jia'").fetchone()[0]
            n_ev = con.execute("SELECT COUNT(*) FROM events WHERE detail LIKE '%busy-in-jia%'").fetchone()[0]
            ck.check(n_jia == 0 and n_led == 0 and n_ev == 0,
                      "直连库核对 busy-in-jia 在 jobs/口档/事记均为 0 行",
                      f"jobs={n_jia} ledger={n_led} events={n_ev}")
            owner_row = con.execute("SELECT job_id, held FROM locks WHERE head_id='head-a'").fetchone()
            ck.check(owner_row is not None and owner_row["held"] == 1 and owner_row["job_id"] == owner_a,
                     "直连库核对甲闩仍归 hold-owner", str(dict(owner_row) if owner_row else None))
        finally:
            con.close()
        # 说明：SIGKILL 后可能残留热回滚日志文件；SQLite 在重启后首次写事务时
        # 完成恢复并删除它。上面的快照全等 + 零行 + integrity_ok 已证明读取面
        # 完全退回提交前；日志文件残留本身不构成半截稿。其清除在第 4 步恢复
        # 写入后再核（见文末）。

        # 闸与列冷读
        ck.check(client.gate().get("档") == "queue", "冷加载后闸档仍=queue", "")
        ck.check(client.seam().get("一致") is True, "恢复后合缝一致",
                 str(client.seam().get("问题")))

        # ---- 4. 恢复后功能闭环：重新提交 → 排队 → owner 收口 → 第二稿能开 ------
        ck.section("4. 恢复后重新提交 busy-in-jia 并走通主路径")
        r = client.enqueue("busy-in-jia", "head-a", pages=1)
        ck.require(r.status == 200 and r.data.get("忙机闸", {}).get("裁决") == "queued",
                   "重启后重交 busy-in-jia 成功入列", f"{r.status} {r.text[:240]}")
        new_jid = r.data["id"]
        ck.check(any(j["id"] == new_jid and j["status"] == "排队" for j in client.jobs()),
                 "新 busy-in-jia 在列排队", "")
        rf = client.finish(owner_a)
        ck.require(rf.ok, "原 hold-owner 收口成功（其占用在崩溃中完好）", rf.text[:200])
        rs = client.start(new_jid)
        ck.require(rs.ok and rs.data.get("status") == "开打中",
                   "收口后第二稿开打成功", f"{rs.status} {rs.text[:240]}")
        rf2 = client.finish(new_jid)
        ck.check(rf2.ok and rf2.data.get("status") == "已完成", "第二稿收口完成", rf2.text[:200])
        seam = client.seam()
        ck.check(seam.get("一致") is True and not seam.get("问题"),
                 "崩溃恢复终窗合缝一致", str(seam.get("问题")))
        # 恢复后的写事务已触发 SQLite 热日志回滚收尾，回滚日志不应再残留。
        time.sleep(0.2)
        ck.check(not srv.journal_files(),
                 "恢复写入后无遗留回滚日志（崩溃事务收尾干净）", str(srv.journal_files()))

    except AssertionError as e:
        ck.check(False, "夹具异常中止（先停）", repr(e))
    finally:
        if srv is not None:
            srv.stop()
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""fixtures/twin_busy_in_during_hold.py（两条线程同点提交 + 同号连击不走本闸）

用两条线程在 busy-in 提交未返回时同时再点一次提交（Barrier 齐发），
分别在 queue / reject 两档下各跑一个隔离 API：

不变量（任一破坏即退出非零）：
1. 同一档下两次并发提交裁决必须一致——不得一进列(200/queued)一拒入(409)
   且无解释；不允许 500 / database is locked / 进程崩溃；
2. queue 档：两稿都真实入列（两条不同 jobs、口档两条 queued、事记两笔
   忙机入列）；reject 档：两稿都 409、jobs 零行、口档两条 rejected；
3. 两次提交都不得改动 head-a 独占闩（闩仍归 hold-owner），口档无对打
   （id 唯一、关联完整、SQLite integrity_check=ok、日志无 locked）；
4. 列里已有稿的“点开打/同号连击”走开打手而不是入列闸：
   - 两个不同排队稿并发开打同一机头 → 条件落闩只放一个，另一个 400；
   - 同一 job  sequential 再点开打 → 第二次 400（状态已开打中）；
   - 开打不写口档（gate_ledger 行数不因开打变化）。

用法：python fixtures/twin_busy_in_during_hold.py
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _harness as H  # noqa: E402

TWIN_TITLE = "busy-in-jia"


def run_twin_mode(mode: str, ck: H.Checker) -> None:
    ck.section(f"========== twin 并发提交 · 闸档={mode} ==========")
    srv = H.SpawnedAPI(delay_ms=300, default_mode=mode)
    client = None
    owner_a = None
    try:
        client = srv.start()
        ck.require(client.health().ok, f"[{mode}] API 健康", "")
        r = client.set_mode(mode)
        ck.require(r.ok and r.data.get("档") == mode, f"[{mode}] 闸置 {mode}", r.text[:160])

        owner_a = H.setup_owner(client, "head-a", "hold-owner-jia", pages=1, checker=ck)
        ck.require(H.lock_for(client, "head-a")["job_id"] == owner_a,
                   f"[{mode}] hold-owner 占甲", "")

        # ---- 两条线程齐发同一稿（模拟提交未返回又点一次） --------------------
        results: list[dict] = []
        barrier = threading.Barrier(2)

        def worker(idx: int) -> None:
            try:
                barrier.wait(timeout=15)
            except threading.BrokenBarrierError:
                pass
            try:
                resp = H.Client(srv.base).enqueue(TWIN_TITLE, "head-a", pages=1, timeout=40)
                results.append({"i": idx, "status": resp.status, "data": resp.data,
                                "text": resp.text[:300]})
            except Exception as e:  # noqa: BLE001
                results.append({"i": idx, "exc": repr(e)})

        threads = [threading.Thread(target=worker, args=(i,), name=f"twin-submit-{i}", daemon=True)
                   for i in (1, 2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=45)
        ck.check(all(not t.is_alive() for t in threads), f"[{mode}] 两条提交线程都返回", "")
        ck.require(len(results) == 2, f"[{mode}] 收到两个提交结果", str(results))

        statuses = sorted(r.get("status") for r in results)
        ck.check(all(r.get("status", 0) > 0 for r in results),
                 f"[{mode}] 两个请求都有 HTTP 响应（无连接崩溃）", str(results))
        ck.check(not any("exc" in r for r in results),
                 f"[{mode}] 线程内无异常（无对打/锁死）", str([r.get("exc") for r in results]))
        ck.check(not any(s >= 500 for s in statuses),
                 f"[{mode}] 无 5xx", str(statuses))

        if mode == "queue":
            ck.check(statuses == [200, 200],
                     f"[queue] 两次并发忙机提交都 200（裁决一致，不得一进列一拒入）",
                     str(statuses))
            verdicts = [(r["data"] or {}).get("忙机闸", {}).get("裁决") for r in results]
            ck.check(verdicts == ["queued", "queued"] or verdicts == ["queued", "queued"],
                     "[queue] 两个响应裁决都是 queued", str(verdicts))
            jobs = client.find_jobs(TWIN_TITLE)
            ck.check(len(jobs) == 2 and len({j["id"] for j in jobs}) == 2,
                     "[queue] 列册恰有两条不同 id 的 busy-in-jia 排队稿",
                     str([(j["id"], j["status"]) for j in jobs]))
            ck.check(all(j["status"] == "排队" and j["head_id"] == "head-a" for j in jobs),
                     "[queue] 两稿均排队且签面 head-a", str([(j["id"], j["status"]) for j in jobs]))
            led_rows = [x for x in client.ledger() if x["title"] == TWIN_TITLE]
            ck.check(len(led_rows) == 2
                     and all(x["decision"] == "queued" and x["job_id"] for x in led_rows)
                     and len({x["id"] for x in led_rows}) == 2,
                     "[queue] 口档两条 queued 且各关联作业、id 唯一", str(led_rows))
            ck.check(len(client.find_events(TWIN_TITLE, kind="忙机入列")) == 2,
                     "[queue] 事记两笔忙机入列", "")
            job_ids = {j["id"] for j in jobs}
            led_job_ids = {x["job_id"] for x in led_rows}
            ck.check(job_ids == led_job_ids, "[queue] 列册作业与口档关联一一对应",
                     f"jobs={job_ids} ledger={led_job_ids}")

            # ---- 同号/并发开打不走本闸：闩的并发互斥 ---------------------------
            ck.section("[queue] 开打手并发与同号连击（不经入列闸）")
            ledger_count_before_starts = len(client.ledger())
            rf = client.finish(owner_a)
            ck.require(rf.ok, "[queue] owner 收口释放甲闩", rf.text[:160])
            t1, t2 = sorted(job_ids)

            start_results: list[dict] = []
            b2 = threading.Barrier(2)

            def start_worker(jid: int) -> None:
                try:
                    b2.wait(timeout=15)
                except threading.BrokenBarrierError:
                    pass
                rr = H.Client(srv.base).start(jid, timeout=20)
                start_results.append({"jid": jid, "status": rr.status, "text": rr.text[:200]})

            ts = [threading.Thread(target=start_worker, args=(jid,), daemon=True) for jid in (t1, t2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(timeout=30)
            s_statuses = sorted(r["status"] for r in start_results)
            ck.check(s_statuses == [200, 400],
                     "[queue] 两个不同排队稿并发开打同一机头：恰一个 200、一个 400（独占闩互斥）",
                     str(start_results))
            winner = next((r["jid"] for r in start_results if r["status"] == 200), None)
            loser = next((r["jid"] for r in start_results if r["status"] == 400), None)
            ck.check(winner in job_ids and loser in job_ids, "[queue] 胜负稿均为 twin 稿",
                     str(start_results))
            lk = H.lock_for(client, "head-a")
            ck.check(lk["held"] == 1 and lk["job_id"] == winner,
                     "[queue] 并发开打后闩归唯一赢家", str(lk))

            # 同号连击：对赢家再点一次开打 → 400（状态已开打中）
            r_again = client.start(winner)
            ck.check(r_again.status == 400 and "不能开打" in r_again.detail_text(),
                     "[queue] 同一作业同号连击第二次开打被开打手路径拒绝（不走入列闸）",
                     f"{r_again.status} {r_again.detail_text()[:120]}")

            # 开打/收口不写口档：口档行数与开打前一致（入列闸只管提交裁决）
            ledger_count_after_starts = len(client.ledger())
            ck.check(ledger_count_after_starts == ledger_count_before_starts,
                     "[queue] 开打/同号连击/收口不产生口档行（同号连击不走本闸）",
                     f"before={ledger_count_before_starts} after={ledger_count_after_starts}")
            ck.check(all(x["title"] != "__start__" for x in client.ledger()),
                     "[queue] 口档只记提交裁决，不记开打动作", "")

            # 收尾：赢家收口，输家（仍排队）再开打→收口
            ck.check(client.finish(winner).ok, "[queue] 赢家收口", "")
            loser_job = next(j for j in client.jobs() if j["id"] == loser)
            ck.check(loser_job["status"] == "排队", "[queue] 并发落败稿仍排队未被改账",
                     loser_job["status"])
            rs = client.start(loser)
            ck.check(rs.ok, "[queue] 落败稿随后可正常开打", rs.text[:160])
            ck.check(client.finish(loser).ok, "[queue] 落败稿收口", "")
            ck.check(client.seam().get("一致") is True, "[queue] twin 终窗合缝一致",
                     str(client.seam().get("问题")))

        else:  # reject
            ck.check(statuses == [409, 409],
                     "[reject] 两次并发忙机提交都 409（裁决一致，不得一进列一拒入无解释）",
                     str(statuses))
            msgs = " | ".join(r.get("text", "") for r in results)
            ck.check(all("busy-in-jia" in (r.get("text") or "") and "拒" in (r.get("text") or "")
                         for r in results),
                     "[reject] 两个 409 文案都点名 busy-in-jia 并说明拒入", msgs[:300])
            ck.check(not client.find_jobs(TWIN_TITLE),
                     "[reject] 列册零 busy-in-jia（并发双拒也不得冒稿）",
                     str([j["title"] for j in client.jobs()]))
            led_rows = [x for x in client.ledger() if x["title"] == TWIN_TITLE]
            ck.check(len(led_rows) == 2
                     and all(x["decision"] == "rejected" and x["job_id"] is None for x in led_rows)
                     and len({x["id"] for x in led_rows}) == 2,
                     "[reject] 口档两条 rejected/job_id 空/id 唯一", str(led_rows))
            ck.check(len(client.find_events(TWIN_TITLE, kind="忙机拒入")) == 2,
                     "[reject] 事记两笔忙机拒入", "")
            ck.check(client.seam().get("一致") is True, "[reject] twin 终窗合缝一致",
                     str(client.seam().get("问题")))

        # ---- 两档共用：闩未被 twin 提交对打、库完整、日志无 locked -------------
        lk_a = H.lock_for(client, "head-a")
        # queue 段收尾后闩已随各稿收口释放；reject 段 owner 仍占。分模式断言：
        if mode == "reject":
            ck.check(lk_a["held"] == 1 and lk_a["job_id"] == owner_a,
                     f"[{mode}] 两次拒入后甲闩仍归 hold-owner（口档/提交不对打闩）", str(lk_a))
        con = srv.db_connect()
        try:
            integ = con.execute("PRAGMA integrity_check").fetchone()[0]
            ck.check(integ == "ok", f"[{mode}] SQLite integrity_check=ok", str(integ))
            dup = con.execute(
                "SELECT COUNT(*) FROM gate_ledger WHERE title=? AND id IN "
                "(SELECT id FROM gate_ledger GROUP BY id HAVING COUNT(*)>1)",
                (TWIN_TITLE,)).fetchone()[0]
            ck.check(dup == 0, f"[{mode}] 口档无重复主键/对打残行", str(dup))
        finally:
            con.close()
        log_tail = srv.tail_log()
        ck.check("database is locked" not in log_tail and "OperationalError" not in log_tail,
                 f"[{mode}] API 日志无 database is locked / OperationalError",
                 log_tail[-400:])
    except AssertionError as e:
        ck.check(False, f"[{mode}] 夹具异常中止", repr(e))
    finally:
        if srv is not None:
            srv.stop()


def main() -> int:
    ck = H.Checker("twin_busy_in_during_hold（双线程同点提交一致性）")
    run_twin_mode("queue", ck)
    run_twin_mode("reject", ck)
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""夹具 2/4：reject_busy_submit.py

拒入档主路径验收窗：
  闸置 reject → hold-owner 占机头甲 → 提交 busy-in-jia
  → 当场 409、失败文案点名 → 列册（jobs）无该稿、口档 rejected/job_id 空、
    事记 kind=忙机拒入（与空闲入队 kind=入队 分开）→ 闩不动、合缝一致
  → 所有者收口 → 列册仍不得冒出 busy-in-jia（拒入档收口冒稿即整单废）
  → 闸拨到对面 queue，另占机头乙交 busy-in-yi → 必须反过来：200 入列，
    乙 owner 收口后 busy-in-yi 能开打并收口。

退出码：全部断言通过为 0；任一失败/缺页为 1。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _harness as H  # noqa: E402


def main() -> int:
    ck = H.Checker("reject_busy_submit（拒入档主路径 + 拨档反转）")
    client, srv = H.acquire(force_spawn="--spawn" in sys.argv)
    owner_a = None
    owner_b = None
    yid = None
    try:
        # ---- 0. 闸拨到拒入档 -------------------------------------------------
        ck.section("0. 闸档置为 reject（拒入档）")
        r = client.set_mode("reject")
        ck.require(r.ok, "PUT /api/忙机闸 mode=reject 返回 200", f"{r.status} {r.text[:200]}")
        ck.check(client.gate().get("档") == "reject", "读回闸档=reject",
                 str(client.gate().get("档")))

        # ---- 1. hold-owner 占机头甲 ------------------------------------------
        ck.section("1. hold-owner 占机头 head-a")
        owner_a = H.setup_owner(client, "head-a", "hold-owner-jia", pages=2, checker=ck)
        ck.check(H.lock_for(client, "head-a")["job_id"] == owner_a,
                 "甲闩归 hold-owner", str(H.lock_for(client, "head-a")))

        pre_job_ids = H.ids(client.jobs())
        pre_event_kinds = {e["kind"] for e in client.events()}

        # ---- 2. 忙机提交 busy-in-jia → 当场拒入 ------------------------------
        ck.section("2. 忙机提交 busy-in-jia（拒入档裁决拒入）")
        r = client.enqueue("busy-in-jia", "head-a", pages=1)
        ck.check(r.status == 409, "拒入档忙机提交返回 409（提交当场失败）",
                 f"status={r.status} body={r.text[:300]}")
        msg = r.detail_text()
        ck.check("busy-in-jia" in msg and ("拒" in msg or "忙机入列闸" in msg),
                 "失败文案点名新稿并说明拒入/闸档", msg[:240])

        # 列册不出现该稿（关键账目）
        ck.check(not client.find_jobs("busy-in-jia"),
                 "提交后列册无 busy-in-jia（声称拒入却列册有稿即错账）",
                 str([j["title"] for j in client.jobs()]))
        ck.check(H.ids(client.jobs()) == pre_job_ids,
                 "jobs 表 id 集合与提交前完全一致（无半截/无新稿）",
                 f"pre={pre_job_ids} now={H.ids(client.jobs())}")

        # 口档：只留拒入账，job_id 为空
        row = next((x for x in client.ledger() if x["title"] == "busy-in-jia"), None)
        ck.require(row is not None, "口档留下 busy-in-jia 裁决记录", "口档无记录")
        ck.check(row["decision"] == "rejected" and row["job_id"] is None
                 and row["mode"] == "reject" and row["busy"] == 1
                 and row["head_id"] == "head-a",
                 "口档=rejected/job_id=NULL/mode=reject/busy=1/指向甲", str(row))

        # 事记：忙机拒入 与 空闲入队 必须是两种 kind
        rej_events = client.find_events("busy-in-jia", kind="忙机拒入")
        ck.check(len(rej_events) == 1, "事记恰有一笔 kind=忙机拒入",
                 str([(e["kind"], e["detail"][:30]) for e in client.events()[:8]]))
        ck.check(not client.find_events("busy-in-jia", kind="忙机入列"),
                 "拒入档不得写忙机入列事记", "串档")
        ck.check("入队" in pre_event_kinds or any(e["kind"] == "入队" for e in client.events()),
                 "事记卷保留空闲入队 kind=入队（两类账目可分）", str(sorted(pre_event_kinds)))

        # 闩与机头态不受拒入影响
        lk_a = H.lock_for(client, "head-a")
        ck.check(lk_a["held"] == 1 and lk_a["job_id"] == owner_a,
                 "拒入后甲独占闩仍归 hold-owner，未被拒入流程清掉", str(lk_a))
        ck.check(H.head_state(client, "head-a") == "开打中", "机头甲仍开打中",
                 H.head_state(client, "head-a"))

        # 同一验收窗合缝
        seam = client.seam()
        ck.check(seam.get("一致") is True, "拒入窗合缝一致（拒入不留撕裂）", str(seam.get("问题")))
        ck.check(seam.get("忙机入列闸档") == "reject", "合缝页闸档=reject",
                 str(seam.get("忙机入列闸档")))

        # ---- 3. 甲 owner 收口；列册仍不得冒稿 ---------------------------------
        ck.section("3. 甲 owner 收口后复核列册")
        rf = client.finish(owner_a)
        ck.require(rf.ok and rf.data.get("status") == "已完成", "甲 owner 收口", rf.text[:200])
        ck.check(H.lock_for(client, "head-a")["held"] == 0, "甲闩释放",
                 str(H.lock_for(client, "head-a")))
        ck.check(not client.find_jobs("busy-in-jia"),
                 "收口后列册仍无 busy-in-jia（拒入档收口冒第二稿=整单废）",
                 str([(j["id"], j["title"], j["status"]) for j in client.jobs()]))
        # 不存在可开的 busy-in-jia：任何该标题作业都不应有 id
        ck.check(all(j["title"] != "busy-in-jia" for j in client.jobs()),
                 "开打手册中没有 busy-in-jia 可点", "开打手冒充入列闸")
        ck.check(client.seam().get("一致") is True, "收口后合缝一致",
                 str(client.seam().get("问题")))

        # ---- 4. 闸拨到对面 queue，另占机头乙交 busy-in-yi → 反过来 -----------
        ck.section("4. 拨到排队档 + 占 head-b 交 busy-in-yi → 必须入列且能开")
        r = client.set_mode("queue")
        ck.require(r.ok and r.data.get("档") == "queue", "闸拨到 queue（两档都拨得出）", r.text[:200])
        ck.check(any(e["kind"] == "闸档切换" for e in client.events()), "闸档切换入事记", "")

        owner_b = H.setup_owner(client, "head-b", "hold-owner-yi", pages=1, checker=ck)
        ck.check(H.lock_for(client, "head-b")["job_id"] == owner_b,
                 "机头乙被 hold-owner-yi 独占", str(H.lock_for(client, "head-b")))

        r = client.enqueue("busy-in-yi", "head-b", pages=1)
        ck.require(r.status == 200, "反转后排队档忙机提交返回 200",
                   f"status={r.status} {r.text[:300]}")
        verdict = (r.data or {}).get("忙机闸") or {}
        yid = (r.data or {}).get("id")
        ck.check(verdict.get("裁决") == "queued" and verdict.get("档") == "queue",
                 "busy-in-yi 裁决=queued/queue（与拒入档相反）", str(verdict))
        yjob = next((j for j in client.jobs() if j["id"] == yid), None)
        ck.require(yjob is not None and yjob["title"] == "busy-in-yi"
                   and yjob["head_id"] == "head-b" and yjob["status"] == "排队",
                   "busy-in-yi 在乙列且排队、签面 head-b 不串甲", str(yjob))
        row_y = next((x for x in client.ledger() if x["job_id"] == yid), None)
        ck.check(row_y is not None and row_y["decision"] == "queued" and row_y["mode"] == "queue",
                 "口档 busy-in-yi=queued 关联作业", str(row_y))
        ck.check(len(client.find_events("busy-in-yi", kind="忙机入列")) >= 1,
                 "事记记 busy-in-yi 为忙机入列", "缺事记")

        # 乙 owner 收口 → 第二稿能开 → 收口
        rf = client.finish(owner_b)
        ck.require(rf.ok, "乙 owner 收口释放乙闩", rf.text[:200])
        rs = client.start(yid)
        ck.require(rs.ok and rs.data.get("status") == "开打中",
                   "反转后 busy-in-yi 收口后能开打（排队档承诺在乙兑现）",
                   f"{rs.status} {rs.text[:300]}")
        ck.check(H.lock_for(client, "head-b")["job_id"] == yid,
                 "乙闩落到 busy-in-yi", str(H.lock_for(client, "head-b")))
        rf2 = client.finish(yid)
        ck.check(rf2.ok and rf2.data.get("status") == "已完成", "busy-in-yi 收口完成",
                 rf2.text[:200])

        # 六页终态对表
        seam = client.seam()
        ck.check(seam.get("一致") is True and not seam.get("问题"),
                 "终窗合缝一致", str(seam.get("问题")))
        jobs = client.jobs()
        titles = {j["title"]: j for j in jobs}
        ck.check(titles.get("busy-in-jia") is None,
                 "终态列册仍无 busy-in-jia（拒入账永远没变成稿）", str(list(titles)))
        ck.check(titles.get("busy-in-yi", {}).get("status") == "已完成",
                 "busy-in-yi 已走完排队→开打→完成", str(titles.get("busy-in-yi")))
        ck.check(all(not l["held"] for l in client.locks()), "终态两闩全释放",
                 str(client.locks()))

        # 冷加载再读闸与列（隔离实例时真重启）
        if srv is not None:
            client2 = srv.restart(delay_ms=0)
            ck.check(client2.gate().get("档") == "queue", "冷重启后闸档=queue", "")
            ck.check(any(j["id"] == yid and j["status"] == "已完成" for j in client2.jobs()),
                     "冷重启后 busy-in-yi 终态可读", "")
            ck.check(all(j["title"] != "busy-in-jia" for j in client2.jobs()),
                     "冷重启后 busy-in-jia 仍不存在（拒入持久账与列册不串）", "")
    except AssertionError as e:
        ck.check(False, "夹具异常中止（前置条件不成立，先停）", repr(e))
    finally:
        if srv is not None:
            srv.stop()
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

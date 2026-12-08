#!/usr/bin/env python3
"""夹具 1/4：queue_while_owner_busy.py

主路径（排队档）验收窗：
  占机(hold-owner 占 head-a) → 提交第二稿 busy-in-jia（忙机）
  → 断言写入可核排队（列册/口档/事记/合缝同一窗）
  → 冷加载（杀进程语义外的同库重启）后重读闸与列
  → 所有者收口 → 第二稿仍在列且能开打 → 再收口 → 合缝对列与闩
  → 拨到拒入档，另占 head-b 交 busy-in-yi，裁决必须反过来（409、列册无稿）。

退出码：全部断言通过为 0；任一失败/缺页为 1（缺一先停）。

用法：
  python fixtures/busy_in_gate/queue_while_owner_busy.py            # 自动探测 14000 或拉起隔离 API
  python fixtures/busy_in_gate/queue_while_owner_busy.py --spawn     # 强制隔离实例（含冷重启）
  python fixtures/busy_in_gate/queue_while_owner_busy.py --base-url http://127.0.0.1:14000/api
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # fixtures/ 下的 _harness

import _harness as H  # noqa: E402


def main() -> int:
    ck = H.Checker("queue_while_owner_busy（排队档主路径）")
    client, srv = H.acquire(force_spawn="--spawn" in sys.argv)
    rc = 0
    owner_a = None
    bjid = None
    try:        # ---- 0. 闸拨到排队档 -------------------------------------------------
        ck.section("0. 闸档置为 queue（排队档）")
        r = client.set_mode("queue")
        ck.require(r.ok, "PUT /api/忙机闸 mode=queue 返回 200", f"{r.status} {r.text[:200]}")
        gate = client.gate()
        ck.check(gate.get("档") == "queue", "读回闸档=queue", str(gate.get("档")))
        ck.check(gate.get("闸") == "忙机入列闸", "闸控件权威名=忙机入列闸", str(gate.get("闸")))

        # ---- 1. 主路径：hold-owner 占机头甲 ----------------------------------
        ck.section("1. hold-owner 占机头 head-a")
        owner_a = H.setup_owner(client, "head-a", "hold-owner-jia", pages=2, checker=ck)
        lk_a = H.lock_for(client, "head-a")
        ck.check(bool(lk_a and lk_a["held"] == 1 and lk_a["job_id"] == owner_a),
                 "独占闩 head-a 落给 hold-owner", str(lk_a))
        ck.check(H.head_state(client, "head-a") == "开打中", "机头甲态=开打中",
                 H.head_state(client, "head-a"))

        pre_jobs = client.jobs()
        pre_ledger_n = len(client.ledger())

        # ---- 2. 忙机提交第二稿 busy-in-jia（排队档） --------------------------
        ck.section("2. 忙机提交 busy-in-jia（排队档裁决入列）")
        r = client.enqueue("busy-in-jia", "head-a", pages=1)
        ck.require(r.status == 200, "排队档忙机提交返回 200（不是当场失败）",
                   f"status={r.status} {r.text[:300]}")
        verdict = (r.data or {}).get("忙机闸") or {}
        bjid = (r.data or {}).get("id")
        ck.check(verdict.get("裁决") == "queued" and verdict.get("档") == "queue",
                 "响应裁决=queued/queue", str(verdict))
        ck.check(bool(bjid), "响应带回新作业 id", str(r.data)[:200])
        job = next((j for j in client.jobs() if j["id"] == bjid), None)
        ck.require(job is not None, "提交册（jobs）出现 busy-in-jia 稿", "列册无该稿")
        ck.check(job["title"] == "busy-in-jia" and job["head_id"] == "head-a",
                 "第二稿签面指向机头甲 head-a", f"{job['title']}@{job['head_id']}")
        ck.check(job["status"] == "排队", "第二稿状态=排队（可核排队）", job["status"])
        ck.check(job.get("gate_decision") == "忙机入列" and job.get("gate_mode") == "queue",
                 "jobs 留闸痕 gate_decision=忙机入列/gate_mode=queue",
                 f"{job.get('gate_mode')}/{job.get('gate_decision')}")
        ck.check(int(job.get("queue_pos") or 0) >= 1, "第二稿有队列位次", str(job.get("queue_pos")))

        # 口档（gate_ledger）同账
        led = client.ledger()
        row = next((x for x in led if x["title"] == "busy-in-jia" and x["decision"] == "queued"), None)
        ck.require(row is not None and row["job_id"] == bjid and row["mode"] == "queue" and row["busy"] == 1,
                   "口档记 busy-in-jia=queued 且关联 job_id", str(row))
        # 事记分开记：忙机入列 ≠ 空闲入队
        gj = client.find_events("busy-in-jia", kind="忙机入列")
        ck.check(len(gj) >= 1, "事记有 kind=忙机入列（与空闲入队分开）",
                 str([(e["kind"], e["detail"][:40]) for e in client.events()[:6]]))
        ck.check(not client.find_events("busy-in-jia", kind="忙机拒入"),
                 "排队档下不得出现忙机拒入事记", "串档")
        # 同一验收窗：合缝
        seam = client.seam()
        ck.check(seam.get("一致") is True, "提交窗合缝一致", str(seam.get("问题")))
        ck.check(seam.get("忙机入列闸档") == "queue" and seam.get("忙机排队稿数", 0) >= 1,
                 "合缝页带上闸档与忙机排队稿数", str({k: seam.get(k) for k in ('忙机入列闸档', '忙机排队稿数')}))
        # 闩仍归 owner，第二稿没有抢闩
        lk_a = H.lock_for(client, "head-a")
        ck.check(lk_a["job_id"] == owner_a and lk_a["held"] == 1,
                 "入列后独占闩仍在 hold-owner 名下（排队稿不抢闩）", str(lk_a))

        # ---- 3. 冷加载：同库重启后再读闸与列 ----------------------------------
        ck.section("3. 冷加载后重读闸与列")
        if srv is not None:
            client = srv.restart(delay_ms=0)
            gate2 = client.gate()
            ck.check(gate2.get("档") == "queue", "冷重启后闸档仍=queue（落库持久）", str(gate2.get("档")))
            job2 = next((j for j in client.jobs() if j["id"] == bjid), None)
            ck.require(job2 is not None and job2["status"] == "排队",
                       "冷重启后 busy-in-jia 仍在列且排队", str(job2))
            row2 = next((x for x in client.ledger() if x["job_id"] == bjid), None)
            ck.check(row2 is not None and row2["decision"] == "queued",
                     "冷重启后口档裁决仍可核", str(row2))
            ck.check(len(client.find_events("busy-in-jia", kind="忙机入列")) >= 1,
                     "冷重启后事记仍在", "事记丢失")
            seam2 = client.seam()
            ck.check(seam2.get("一致") is True, "冷重启后合缝仍一致", str(seam2.get("问题")))
        else:
            ck.check(True, "外部 API 模式：冷重启由 splat 夹具与部署环境覆盖（跳过本脚本内重启）")

        # ---- 4. 所有者收口 → 第二稿仍在列、能开打 ------------------------------
        ck.section("4. hold-owner 收口，第二稿去向对列与闩")
        rf = client.finish(owner_a)
        ck.require(rf.ok and rf.data.get("status") == "已完成",
                   "owner 收口成功", f"{rf.status} {rf.text[:200]}")
        lk_a = H.lock_for(client, "head-a")
        ck.check(bool(lk_a and lk_a["held"] == 0 and lk_a["job_id"] is None),
                 "收口后 head-a 独占闩释放", str(lk_a))
        ck.check(H.head_state(client, "head-a") == "空闲", "收口后机头甲回空闲",
                 H.head_state(client, "head-a"))
        job_after = next((j for j in client.jobs() if j["id"] == bjid), None)
        ck.require(job_after is not None and job_after["status"] == "排队",
                   "收口后第二稿仍在列（排队档核心承诺）", str(job_after))

        rs = client.start(bjid)
        ck.require(rs.ok and rs.data.get("status") == "开打中",
                   "收口后第二稿 busy-in-jia 能开打（排队档成败线）",
                   f"status={rs.status} {rs.text[:300]}")
        lk_a = H.lock_for(client, "head-a")
        ck.check(lk_a["held"] == 1 and lk_a["job_id"] == bjid,
                 "第二稿开打后独占闩落到第二稿", str(lk_a))
        ck.check(H.head_state(client, "head-a") == "开打中", "机头甲随第二稿开打中",
                 H.head_state(client, "head-a"))
        seam_mid = client.seam()
        ck.check(seam_mid.get("一致") is True, "第二稿开打窗合缝一致", str(seam_mid.get("问题")))

        rf2 = client.finish(bjid)
        ck.require(rf2.ok and rf2.data.get("status") == "已完成",
                   "第二稿收口完成", f"{rf2.status} {rf2.text[:200]}")
        lk_a = H.lock_for(client, "head-a")
        ck.check(lk_a["held"] == 0 and lk_a["job_id"] is None,
                 "第二稿收口后 head-a 闩清空", str(lk_a))

        # ---- 5. 同一验收窗六页对表：提交册/开打手/闩/列/事记/合缝 --------------
        ck.section("5. 六页同一验收窗对表")
        jobs = client.jobs()
        locks = client.locks()
        events = client.events(800)
        seam_final = client.seam()
        j_owner = next(j for j in jobs if j["id"] == owner_a)
        j_busy = next(j for j in jobs if j["id"] == bjid)
        ck.check(j_owner["status"] == "已完成" and j_busy["status"] == "已完成",
                 "提交册：owner 与 busy-in-jia 均已完成",
                 f"{j_owner['status']}/{j_busy['status']}")
        ck.check(all(not l["held"] for l in locks if l["head_id"] in ("head-a", "head-b")),
                 "独占闩页：甲乙两闩均已释放", str(locks))
        kinds = [e["kind"] for e in events]
        for needle_kind in ("忙机入列", "开打", "收口"):
            ck.check(needle_kind in kinds, f"事记页含种类 {needle_kind}", str(sorted(set(kinds))))
        ck.check(seam_final.get("一致") is True and not seam_final.get("问题"),
                 "合缝页：队列与闩全一致、无撕裂", str(seam_final.get("问题")))

        # ---- 6. 闸拨到对面（reject），另占机头乙交 busy-in-yi，必须反过来 ------
        ck.section("6. 拨到拒入档 + 占 head-b 交 busy-in-yi → 必须拒入")
        r = client.set_mode("reject")
        ck.require(r.ok and r.data.get("档") == "reject", "闸拨到 reject", r.text[:200])
        ck.check(len(client.find_events("闸档切换")) >= 1 or
                 any(e["kind"] == "闸档切换" for e in client.events()),
                 "事记记录闸档切换", "无切换事记")
        owner_b = H.setup_owner(client, "head-b", "hold-owner-yi", pages=1, checker=ck)
        lk_b = H.lock_for(client, "head-b")
        ck.check(lk_b["job_id"] == owner_b and lk_b["held"] == 1,
                 "机头乙被 hold-owner-yi 独占", str(lk_b))

        r = client.enqueue("busy-in-yi", "head-b", pages=1)
        ck.check(r.status == 409, "拒入档忙机提交当场 409（与排队档相反）",
                 f"status={r.status} body={r.text[:200]}")
        ck.check("busy-in-yi" in r.detail_text() and ("拒" in r.detail_text()),
                 "失败文案点名 busy-in-yi 且说明拒入", r.detail_text()[:200])
        ck.check(not client.find_jobs("busy-in-yi"),
                 "拒入后列册不出现 busy-in-yi", "列册有稿=入列账错")
        row_y = next((x for x in client.ledger() if x["title"] == "busy-in-yi"), None)
        ck.require(row_y is not None and row_y["decision"] == "rejected"
                   and row_y["job_id"] is None and row_y["mode"] == "reject" and row_y["busy"] == 1,
                   "口档记 busy-in-yi=rejected/job_id 空", str(row_y))
        ck.check(len(client.find_events("busy-in-yi", kind="忙机拒入")) >= 1,
                 "事记有 kind=忙机拒入（独立于空闲入队）", "缺忙机拒入事记")
        ck.check(H.lock_for(client, "head-b")["job_id"] == owner_b,
                 "拒入裁决不得动乙的独占闩", str(H.lock_for(client, "head-b")))

        # 乙 owner 收口后，列册仍不得冒出 busy-in-yi
        rf = client.finish(owner_b)
        ck.require(rf.ok, "乙 owner 收口", rf.text[:200])
        ck.check(not client.find_jobs("busy-in-yi"),
                 "乙收口后列册仍无 busy-in-yi（拒入档收口冒稿即废单）",
                 str([j["title"] for j in client.jobs()]))
        ck.check(client.seam().get("一致") is True, "反向段合缝一致",
                 str(client.seam().get("问题")))

    except AssertionError as e:
        ck.check(False, "夹具异常中止（前置条件不成立，先停）", repr(e))
    finally:
        if srv is not None:
            srv.stop()
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

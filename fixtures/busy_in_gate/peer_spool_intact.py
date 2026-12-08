#!/usr/bin/env python3
"""夹具 4/4：peer_spool_intact.py（乙机头旁袋完整、签面不串甲、甲占用不被清）

编排（甲主袋前后各抄一笔乙空闲入列）：
  1. 闸=queue；甲主袋开始前：乙 head-b 空闲入列 peer-before-yi；
  2. hold-owner-jia 占甲 head-a；
  3. 甲主袋进行中：乙再次空闲入列 peer-during-hold-yi；同时向忙甲交
     busy-in-jia（排队档入列）；
  4. 隔离核对：所有 peer-* 稿签面=head-b（jobs/口档/事记三处），
     乙闩始终未占；甲闩始终归 hold-owner，乙试验清不掉甲占用；
  5. 甲 owner 收口；立刻把闸拨到 reject 并向空闲乙交 peer-after-close-yi
     —— 证明甲那道忙机闸没有变成“全局拒入”，reject 只拦忙机头；
  6. 收尾：busy-in-jia 在甲开打/收口；一笔乙 peer 稿在乙开打/收口；
     六页合缝一致。

退出码：全部断言通过为 0；任一失败/缺页为 1。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _harness as H  # noqa: E402

PEER_TITLES = ["peer-before-yi", "peer-during-hold-yi", "peer-after-close-yi"]


def main() -> int:
    ck = H.Checker("peer_spool_intact（甲乙签面隔离 + 甲占用不被乙试验清掉）")
    client, srv = H.acquire(force_spawn="--spawn" in sys.argv)
    owner_a = None
    busy_jia_id = None
    peer_started = None
    try:
        ck.require(client.set_mode("queue").ok, "闸置 queue", "")

        # ---- 1. 甲主袋前：乙空闲入列（前抄） --------------------------------
        ck.section("1. 甲主袋前：乙机头空闲入列 peer-before-yi")
        ck.require(H.head_state(client, "head-b") == "空闲", "乙初始空闲",
                   H.head_state(client, "head-b"))
        r = client.enqueue(PEER_TITLES[0], "head-b", pages=1)
        ck.require(r.ok, "乙前抄入列成功", f"{r.status} {r.text[:200]}")
        peer_before_id = r.data["id"]
        ck.check(r.data["head_id"] == "head-b", "前抄稿签面=head-b", str(r.data))

        # ---- 2. hold-owner 占甲 ----------------------------------------------
        ck.section("2. hold-owner 占机头甲")
        owner_a = H.setup_owner(client, "head-a", "hold-owner-jia", pages=2, checker=ck)
        ck.require(H.lock_for(client, "head-a")["job_id"] == owner_a, "甲闩归 owner", "")
        lock_a_before_b_during = dict(H.lock_for(client, "head-a"))

        # ---- 3. 甲主袋中：乙再抄一笔 + 甲忙机第二稿 ---------------------------
        ck.section("3. 甲主袋中：乙空闲入列（后抄位）+ 甲忙机 busy-in-jia")
        r = client.enqueue(PEER_TITLES[1], "head-b", pages=1)
        ck.require(r.ok, "乙中抄入列成功", f"{r.status} {r.text[:200]}")
        peer_during_id = r.data["id"]
        ck.check(r.data["head_id"] == "head-b", "中抄稿签面=head-b", str(r.data))

        rj = client.enqueue("busy-in-jia", "head-a", pages=1)
        ck.require(rj.status == 200 and rj.data.get("忙机闸", {}).get("裁决") == "queued",
                   "甲忙机稿在排队档入列", f"{rj.status} {rj.text[:240]}")
        busy_jia_id = rj.data["id"]

        # ---- 4. 隔离核对：签面禁串甲、甲占用禁被乙清 --------------------------
        ck.section("4. 跨机头隔离对账")
        jobs = client.jobs()
        peer_jobs = [j for j in jobs if j["title"] in PEER_TITLES[:2]]
        ck.check(len(peer_jobs) == 2 and all(j["head_id"] == "head-b" for j in peer_jobs),
                 "两笔乙 peer 稿在列且 head_id 全是 head-b（签面不串甲）",
                 str([(j["title"], j["head_id"]) for j in peer_jobs]))
        jia = next((j for j in jobs if j["id"] == busy_jia_id), None)
        ck.check(jia is not None and jia["head_id"] == "head-a",
                 "busy-in-jia 签面=head-a（不串乙）", str(jia))

        # 口档签面
        led = client.ledger()
        peer_led = [x for x in led if x["title"] in PEER_TITLES[:2]]
        ck.check(len(peer_led) == 2 and all(x["head_id"] == "head-b" and x["decision"] == "idle_accepted"
                                            for x in peer_led),
                 "口档两笔 peer 均 head-b/idle_accepted",
                 str([(x["title"], x["head_id"], x["decision"]) for x in peer_led]))
        ck.check(any(x["title"] == "busy-in-jia" and x["head_id"] == "head-a"
                     and x["decision"] == "queued" for x in led),
                 "口档 busy-in-jia 归 head-a/queued", "")

        # 事记签面：peer 的入队事记详情必须点名 head-b，且不得出现 head-a 目标
        for title in PEER_TITLES[:2]:
            evs = client.find_events(title, kind="入队")
            ck.check(len(evs) >= 1 and all("head-b" in e["detail"] for e in evs)
                     and all("head-a" not in e["detail"] for e in evs),
                     f"事记《{title}》签面只写 head-b 不串甲",
                     str([e["detail"] for e in evs]))

        # 闩与机头态：乙试验只入队，乙闩必须未占；甲闩必须仍是 owner（与乙试验前一致）
        lk_b = H.lock_for(client, "head-b")
        ck.check(bool(lk_b and lk_b["held"] == 0 and lk_b["job_id"] is None),
                 "乙只入队未开打：乙独占闩保持未占", str(lk_b))
        lk_a_now = H.lock_for(client, "head-a")
        ck.check(lk_a_now["held"] == 1 and lk_a_now["job_id"] == owner_a,
                 "乙两次空闲入列后，甲 hold-owner 占用原样保留（禁被乙试验清掉）",
                 f"before={lock_a_before_b_during} now={lk_a_now}")
        ck.check(H.head_state(client, "head-a") == "开打中"
                 and H.head_state(client, "head-b") == "空闲",
                 "机头态：甲开打中、乙空闲",
                 f"{H.head_state(client, 'head-a')}/{H.head_state(client, 'head-b')}")

        # 合缝此刻一致
        seam = client.seam()
        ck.check(seam.get("一致") is True, "隔离窗合缝一致", str(seam.get("问题")))

        # ---- 5. 甲 owner 收口；立刻切 reject 向空闲乙提交 ---------------------
        ck.section("5. 甲收口 → 闸拨 reject → 立刻向空闲乙交一笔（甲闸未全局拒入）")
        rf = client.finish(owner_a)
        ck.require(rf.ok, "甲 owner 收口", rf.text[:200])
        ck.check(H.lock_for(client, "head-a")["held"] == 0, "甲闩随收口释放",
                 str(H.lock_for(client, "head-a")))
        # 甲的第二稿仍在列排队
        jia_after = next((j for j in client.jobs() if j["id"] == busy_jia_id), None)
        ck.check(jia_after is not None and jia_after["status"] == "排队",
                 "甲 busy-in-jia 收口后仍在列", str(jia_after))

        ck.require(client.set_mode("reject").ok, "收口后把闸拨到 reject", "")
        # 立刻切乙（目标机头 head-b，空闲）提交一笔空闲入列
        r = client.enqueue(PEER_TITLES[2], "head-b", pages=1)
        ck.check(r.status == 200,
                 "reject 档下向空闲乙提交仍成功（忙机闸是按机头局部裁决，未全局拒入）",
                 f"status={r.status} {r.text[:240]}")
        if r.ok:
            after_id = r.data["id"]
            ck.check(r.data.get("忙机闸", {}).get("裁决") == "idle_accepted"
                     and r.data["head_id"] == "head-b",
                     "乙收口后笔裁决 idle_accepted/head-b", str(r.data.get("忙机闸")))
            ck.check(not client.find_events(PEER_TITLES[2], kind="忙机拒入"),
                     "乙空闲笔不得被记成忙机拒入", "")

        # 对照：此刻若向仍有排队稿但已空闲的甲提交一笔“新”稿，甲也是空闲 → 直入；
        # 证明 reject 不会因为“甲刚忙过”而拒甲。
        r2 = client.enqueue("peer-after-a-free-jia", "head-a", pages=1)
        ck.check(r2.status == 200 and r2.data.get("忙机闸", {}).get("裁决") == "idle_accepted",
                 "甲收口空闲后新稿在 reject 档下同样直入（非全局拒入）",
                 f"{r2.status} {r2.text[:200]}")

        # ---- 6. 收尾：甲第二稿开打/收口；乙一笔 peer 开打/收口 ----------------
        ck.section("6. 跨机头收尾对表")
        rs = client.start(busy_jia_id)
        ck.check(rs.ok and rs.data["status"] == "开打中", "甲 busy-in-jia 开打", rs.text[:200])
        ck.check(H.lock_for(client, "head-a")["job_id"] == busy_jia_id, "甲闩归 busy-in-jia",
                 str(H.lock_for(client, "head-a")))
        ck.check(client.finish(busy_jia_id).ok, "甲 busy-in-jia 收口", "")

        peer_started = peer_during_id
        rs = client.start(peer_started)
        ck.check(rs.ok and rs.data["status"] == "开打中", "乙 peer-during 稿开打", rs.text[:200])
        lk_b = H.lock_for(client, "head-b")
        ck.check(lk_b["held"] == 1 and lk_b["job_id"] == peer_started,
                 "乙闩归 peer 稿（乙试验自己的开打才占乙）", str(lk_b))
        ck.check(H.lock_for(client, "head-a")["held"] == 0,
                 "乙开打期间甲闩保持释放，互不串", str(H.lock_for(client, "head-a")))
        ck.check(client.finish(peer_started).ok, "乙 peer 稿收口", "")

        seam = client.seam()
        ck.check(seam.get("一致") is True and not seam.get("问题"),
                 "最终六页合缝一致", str(seam.get("问题")))
        final_jobs = client.jobs()
        ck.check(all(j["head_id"] == "head-b" for j in final_jobs if j["title"] in PEER_TITLES),
                 "终态三笔 peer 签面仍全是 head-b",
                 str([(j["title"], j["head_id"]) for j in final_jobs if j["title"] in PEER_TITLES]))
        ck.check(any(j["title"] == "busy-in-jia" and j["head_id"] == "head-a"
                     and j["status"] == "已完成" for j in final_jobs),
                 "甲 busy-in-jia 终态已完成且签面甲", "")
        ck.check(all(not l["held"] for l in client.locks()), "终态两闩全释放",
                 str(client.locks()))
    except AssertionError as e:
        ck.check(False, "夹具异常中止（前置条件不成立，先停）", repr(e))
    finally:
        if srv is not None:
            srv.stop()
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

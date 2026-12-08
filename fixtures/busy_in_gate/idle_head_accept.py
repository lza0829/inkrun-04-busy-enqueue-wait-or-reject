#!/usr/bin/env python3
"""夹具 3/4：idle_head_accept.py（对照袋：机头空闲直接入列，两档都成功）

验收：
- 闸分别拨到 queue 与 reject；
- 每次都向空闲的 head-a / head-b 直接提交一笔；
- 四种组合全部 200，裁决=idle_accepted，jobs 落“排队”，口档 idle_accepted，
  事记 kind=入队（不是忙机拒入）；
- 对其中一笔真点开打并收口，证明对照袋的稿是真列册稿、开打手链路完好；
- 合缝一致。

这一条守住“拒入只是忙机局部裁决，不是全局禁提交”。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _harness as H  # noqa: E402


def main() -> int:
    ck = H.Checker("idle_head_accept（空闲机头两档直入对照）")
    client, srv = H.acquire(force_spawn="--spawn" in sys.argv)
    started_id = None
    try:
        # 全新隔离库（或外部重置窗）：两机头初始空闲、两闩未占。
        ck.require(H.head_state(client, "head-a") == "空闲", "head-a 初始空闲",
                   H.head_state(client, "head-a"))
        ck.require(H.head_state(client, "head-b") == "空闲", "head-b 初始空闲",
                   H.head_state(client, "head-b"))
        ck.check(all(not l["held"] for l in client.locks()), "两独占闩初始未占",
                 str(client.locks()))

        combos = [
            ("queue", "head-a", "idle-q-jia"),
            ("queue", "head-b", "idle-q-yi"),
            ("reject", "head-a", "idle-r-jia"),
            ("reject", "head-b", "idle-r-yi"),
        ]
        accepted_ids: list[int] = []
        for mode, head, title in combos:
            ck.section(f"空闲提交 {title} @ {head}（闸档={mode}）")
            r = client.set_mode(mode)
            ck.require(r.ok and r.data.get("档") == mode, f"拨闸到 {mode}", r.text[:160])
            # 提交前确认该机头仍空闲（本夹具只入队不开打，除最后一笔）。
            ck.check(H.head_state(client, head) == "空闲", f"{head} 提交前空闲",
                     H.head_state(client, head))
            r = client.enqueue(title, head, pages=1)
            ck.check(r.status == 200, f"空闲机头在 {mode} 档下提交成功",
                     f"status={r.status} {r.text[:240]}")
            if not r.ok:
                continue
            data = r.data
            verdict = data.get("忙机闸") or {}
            jid = data.get("id")
            accepted_ids.append(jid)
            ck.check(verdict.get("裁决") == "idle_accepted" and verdict.get("busy") is False,
                     "响应裁决=idle_accepted/busy=false", str(verdict))
            job = next((j for j in client.jobs() if j["id"] == jid), None)
            ck.require(job is not None and job["status"] == "排队" and job["head_id"] == head,
                       f"{title} 在列排队且签面={head}", str(job))
            ck.check(job.get("gate_decision") == "空闲入列", "jobs 闸痕=空闲入列",
                     str(job.get("gate_decision")))
            row = next((x for x in client.ledger() if x["job_id"] == jid), None)
            ck.check(row is not None and row["decision"] == "idle_accepted" and row["busy"] == 0
                     and row["mode"] == mode,
                     "口档 idle_accepted 且记录当时闸档", str(row))
            ev = client.find_events(title, kind="入队")
            ck.check(len(ev) >= 1, f"事记 kind=入队 记录 {title}",
                     str([(e["kind"], e["detail"][:40]) for e in client.events()[:6]]))
            ck.check(not client.find_events(title, kind="忙机拒入"),
                     "空闲提交不得记忙机拒入", "账目串档")

        ck.section("对照袋稿件真能开打（开打手链路）")
        ck.require(len(accepted_ids) == 4, "四组合四笔全部入列", str(accepted_ids))
        # 选 reject 档下交到 head-a 的那笔，切回 queue 也不影响开打（开打不走入列闸）。
        target = next(j for j in client.jobs() if j["title"] == "idle-r-jia")
        started_id = target["id"]
        rs = client.start(started_id)
        ck.check(rs.ok and rs.data.get("status") == "开打中",
                 "空闲入列稿可经开打手开打落闩", f"{rs.status} {rs.text[:240]}")
        ck.check(H.lock_for(client, "head-a")["job_id"] == started_id,
                 "开打后 head-a 闩归该稿", str(H.lock_for(client, "head-a")))
        rf = client.finish(started_id)
        ck.check(rf.ok and rf.data.get("status") == "已完成", "该稿收口完成", rf.text[:200])

        seam = client.seam()
        ck.check(seam.get("一致") is True and not seam.get("问题"),
                 "对照窗合缝一致", str(seam.get("问题")))
        ck.check(seam.get("作业数", 0) == 4,
                 "合缝作业数=4（四笔对照稿；其中一笔开打收口仍是同一作业）",
                 str(seam.get("作业数")))

        # 冷加载再读：闸停在最后设置的 reject；列册四笔都在。
        if srv is not None:
            client2 = srv.restart(delay_ms=0)
            ck.check(client2.gate().get("档") == "reject", "冷重启后闸档仍可读回=reject", "")
            titles = {j["title"] for j in client2.jobs()}
            ck.check({c[2] for c in combos} <= titles, "冷重启后四笔对照稿全部在列",
                     str(sorted(titles)))
            ck.check(client2.seam().get("一致") is True, "冷重启后合缝一致", "")
    except AssertionError as e:
        ck.check(False, "夹具异常中止（前置条件不成立，先停）", repr(e))
    finally:
        if srv is not None:
            srv.stop()
    return ck.finish()


if __name__ == "__main__":
    sys.exit(main())

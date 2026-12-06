import { useEffect, useState } from "react";
import { api } from "../api";

export default function Jam() {
  const [paper, setPaper] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [jamFate, setJamFate] = useState("卡纸挂起");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  async function refresh() {
    const [p, pol] = await Promise.all([api.paper(), api.policy()]);
    setPaper(p);
    setPolicy(pol);
    setJamFate(pol.jam_fate);
  }

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, []);

  async function saveFate() {
    setErr("");
    try {
      const next = await api.savePolicy({
        exclusive_mode: policy.exclusive_mode,
        jam_fate: jamFate,
        cancel_releases: !!policy.cancel_releases,
        requeue_front: !!policy.requeue_front,
      });
      setPolicy(next);
      setMsg("卡纸命运已保存");
    } catch (ex) {
      setErr(ex.message);
    }
  }

  async function toggle(jammed) {
    setErr("");
    setMsg("");
    try {
      const p = await api.jam({ jammed, note: jammed ? "操作员报卡纸" : "操作员清卡" });
      setPaper(p);
      setMsg(jammed ? "已报卡纸" : "已清卡");
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    }
  }

  return (
    <>
      <h2>卡纸灯</h2>
      <p className="lead">卡纸时开打中作业按策略挂起或作废，机头态要跟着变。</p>
      <div className="panel">
        <p>
          纸道：{paper ? (paper.jammed ? "卡纸" : "畅通") : "…"} · {paper?.note}
        </p>
        <div className="row">
          <label>
            卡纸命运
            <select value={jamFate} onChange={(e) => setJamFate(e.target.value)}>
              <option value="卡纸挂起">卡纸挂起</option>
              <option value="卡纸作废">卡纸作废</option>
            </select>
          </label>
          <button type="button" className="ghost" onClick={saveFate}>
            保存命运
          </button>
          <button type="button" onClick={() => toggle(true)}>
            报卡纸
          </button>
          <button type="button" className="ghost" onClick={() => toggle(false)}>
            清卡
          </button>
        </div>
        {msg && <p className="okmsg">{msg}</p>}
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

const DECISION_LABEL = {
  queued: "忙机入列",
  rejected: "当场拒入",
  idle_accepted: "空闲直入",
};

export default function BusyGate() {
  const [gate, setGate] = useState(null);
  const [ledger, setLedger] = useState([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const refresh = useCallback(async () => {
    const [g, l] = await Promise.all([api.gate(), api.gateLedger(120)]);
    setGate(g);
    setLedger(l);
  }, []);

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, [refresh]);

  async function switchMode(mode) {
    if (!gate || mode === gate["档"] || saving) return;
    setSaving(true);
    setErr("");
    setMsg("");
    try {
      const g = await api.saveGate(mode);
      setGate(g);
      setMsg(`忙机入列闸已拨到${g["档名"]}：${g["档说明"]}`);
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <h2>忙机入列闸</h2>
      <p className="lead">
        提交册收到指向忙机头的新稿时，只听这道闸的后端裁决：排队档把新稿写入可核队列、
        所有者收口后仍可开打；拒入档提交当场失败、列册不留稿。机头是否忙只看独占闩，
        开打手上的按钮灰显不算入列闸。
      </p>

      <div className="panel">
        <h3 style={{ marginTop: 0, fontFamily: "var(--display)" }}>闸档拨杆</h3>
        <div
          className="gate-switch"
          role="radiogroup"
          aria-label="忙机入列闸档位"
          data-testid="busy-gate-mode-switch"
        >
          {gate?.["可选档"]?.map((opt) => {
            const active = gate["档"] === opt["档"];
            return (
              <button
                key={opt["档"]}
                type="button"
                role="radio"
                aria-checked={active}
                disabled={saving}
                className={`gate-option ${active ? "active" : ""} ${opt["档"] === "reject" ? "reject" : "queue"}`}
                data-gate-mode={opt["档"]}
                onClick={() => switchMode(opt["档"])}
              >
                <span className="gate-option-name">{opt["档名"]}</span>
                <span className="gate-option-code">{opt["档"]}</span>
                <span className="gate-option-desc">{opt["说明"]}</span>
              </button>
            );
          })}
        </div>
        {gate && (
          <p className="gate-current">
            当前档位：<strong data-testid="busy-gate-current-mode">{gate["档名"]}</strong>
            <span className="muted">（{gate["档"]}）</span>
            {gate["更新时间"] ? <span className="muted"> · 落库时间 {gate["更新时间"]}（冷加载后仍读回）</span> : null}
          </p>
        )}
        {msg && <p className="okmsg" data-testid="gate-switch-msg">{msg}</p>}
        {err && <p className="msg">{err}</p>}

        <h3 style={{ fontFamily: "var(--display)" }}>当前忙机头（独占闩权威）</h3>
        <table>
          <thead>
            <tr>
              <th>机头</th>
              <th>名称</th>
              <th>机头态</th>
              <th>独占作业</th>
              <th>落闩时间</th>
            </tr>
          </thead>
          <tbody>
            {(gate?.["忙机头"] || []).map((b) => (
              <tr key={b.head_id}>
                <td>{b.head_id}</td>
                <td>{b.head_name}</td>
                <td>
                  <span className="tag warn">{b.head_state}</span>
                </td>
                <td>#{b.held_job_id}</td>
                <td>{b.since}</td>
              </tr>
            ))}
            {gate && !gate["忙机头数"] && (
              <tr>
                <td colSpan={5}>当前没有被独占闩占住的机头：任何提交都走空闲直入，两档都成功。</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <h3 style={{ marginTop: 0, fontFamily: "var(--display)" }}>闸口档（裁决留痕）</h3>
        <p className="muted" style={{ marginTop: 0 }}>
          每次提交在此留一笔：空闲直入、忙机排队、忙机拒入分开记账；拒入只写口档与事记，不写假脱机列册。
        </p>
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>新稿</th>
              <th>指向机头</th>
              <th>提交时闸档</th>
              <th>忙</th>
              <th>裁决</th>
              <th>关联作业</th>
              <th>文案</th>
            </tr>
          </thead>
          <tbody>
            {ledger.map((l) => (
              <tr key={l.id}>
                <td>{l.at}</td>
                <td>{l.title}</td>
                <td>{l.head_id}</td>
                <td>{l.mode === "queue" ? "排队档" : "拒入档"}</td>
                <td>{l.busy ? "是" : "否"}</td>
                <td>
                  <span className={`tag ${l.decision === "rejected" ? "bad" : l.decision === "queued" ? "ok" : ""}`}>
                    {DECISION_LABEL[l.decision] || l.decision}
                  </span>
                </td>
                <td>{l.job_id ? `#${l.job_id}` : "—（列册无稿）"}</td>
                <td className="gate-detail">{l.detail}</td>
              </tr>
            ))}
            {!ledger.length && (
              <tr>
                <td colSpan={8}>口档还没有裁决记录</td>
              </tr>
            )}
          </tbody>
        </table>
        <p>
          <button type="button" className="ghost" onClick={refresh}>
            重读闸与口档
          </button>
        </p>
      </div>
    </>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function Spool() {
  const [heads, setHeads] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [gate, setGate] = useState(null);
  const [title, setTitle] = useState("班组日报");
  const [headId, setHeadId] = useState("head-a");
  const [pages, setPages] = useState(3);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  async function refresh() {
    const [h, j, g] = await Promise.all([api.heads(), api.jobs(), api.gate()]);
    setHeads(h);
    setJobs(j);
    setGate(g);
  }

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, []);

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      const res = await api.enqueue({ title, head_id: headId, pages: Number(pages) });
      // 裁决文案以后端忙机入列闸返回为准（排队入列 / 空闲直入）。
      setMsg(res?.["忙机闸"]?.["文案"] || "已入假脱机队列");
      await refresh();
    } catch (ex) {
      // 拒入档：后端 409 文案（忙机拒入、列册无稿）直接展示。
      setErr(ex.message);
      await refresh().catch(() => {});
    }
  }

  return (
    <>
      <h2>假脱机列</h2>
      <p className="lead">作业先排队，不直接占机头。开打后才会落独占闩。</p>
      {gate && (
        <div className={`gate-banner ${gate["档"] === "reject" ? "reject" : "queue"}`} data-testid="spool-gate-banner">
          <span>
            忙机入列闸当前：<strong>{gate["档名"]}</strong>
            <span className="muted"> — {gate["档说明"]}</span>
          </span>
          <Link to="/gate" className="gate-link">
            拨闸 / 看口档 →
          </Link>
        </div>
      )}
      <div className="panel">
        <form className="row" onSubmit={submit}>
          <label>
            标题
            <input value={title} onChange={(e) => setTitle(e.target.value)} required />
          </label>
          <label>
            机头
            <select value={headId} onChange={(e) => setHeadId(e.target.value)}>
              {heads.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            页数
            <input type="number" min={1} value={pages} onChange={(e) => setPages(e.target.value)} />
          </label>
          <button type="submit">入队</button>
        </form>
        <table>
          <thead>
            <tr>
              <th>编号</th>
              <th>标题</th>
              <th>机头</th>
              <th>页</th>
              <th>位次</th>
              <th>状态</th>
              <th>闸痕</th>
              <th>备注</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((j) => (
              <tr key={j.id}>
                <td>{j.id}</td>
                <td>{j.title}</td>
                <td>{j.head_id}</td>
                <td>{j.pages}</td>
                <td>{j.queue_pos}</td>
                <td>{j.status}</td>
                <td>{j.gate_decision || "—"}</td>
                <td>{j.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {msg && <p className="okmsg" data-testid="spool-submit-msg">{msg}</p>}
        {err && <p className="msg" data-testid="spool-submit-err">{err}</p>}
      </div>
    </>
  );
}

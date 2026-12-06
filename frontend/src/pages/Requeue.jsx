import { useEffect, useState } from "react";
import { api } from "../api";

export default function Requeue() {
  const [jobs, setJobs] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [front, setFront] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  async function refresh() {
    const [j, p] = await Promise.all([api.jobs(), api.policy()]);
    setJobs(j);
    setPolicy(p);
    setFront(!!p.requeue_front);
  }

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, []);

  async function save() {
    try {
      const next = await api.savePolicy({
        exclusive_mode: policy.exclusive_mode,
        jam_fate: policy.jam_fate,
        cancel_releases: !!policy.cancel_releases,
        requeue_front: front,
      });
      setPolicy(next);
      setMsg("重排队插队策略已保存");
    } catch (ex) {
      setErr(ex.message);
    }
  }

  async function requeue(id) {
    setErr("");
    setMsg("");
    try {
      await api.requeue(id);
      setMsg(`作业#${id} 已重回假脱机`);
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    }
  }

  const candidates = jobs.filter((j) => ["挂起", "已取消", "已作废"].includes(j.status));

  return (
    <>
      <h2>重排队</h2>
      <p className="lead">挂起、取消或作废的作业可再入假脱机。插队策略决定位次。</p>
      <div className="panel">
        <div className="row">
          <label>
            重排队位次
            <select value={front ? "1" : "0"} onChange={(e) => setFront(e.target.value === "1")}>
              <option value="0">排到队尾</option>
              <option value="1">插到队首</option>
            </select>
          </label>
          <button type="button" className="ghost" onClick={save}>
            保存策略
          </button>
        </div>
        <table>
          <thead>
            <tr>
              <th>编号</th>
              <th>标题</th>
              <th>状态</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {candidates.map((j) => (
              <tr key={j.id}>
                <td>{j.id}</td>
                <td>{j.title}</td>
                <td>{j.status}</td>
                <td>
                  <button type="button" onClick={() => requeue(j.id)}>
                    重排队
                  </button>
                </td>
              </tr>
            ))}
            {!candidates.length && (
              <tr>
                <td colSpan={4}>没有可重排队作业</td>
              </tr>
            )}
          </tbody>
        </table>
        {msg && <p className="okmsg">{msg}</p>}
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

import { useEffect, useState } from "react";
import { api } from "../api";

export default function Cancel() {
  const [jobs, setJobs] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [release, setRelease] = useState(true);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  async function refresh() {
    const [j, p] = await Promise.all([api.jobs(), api.policy()]);
    setJobs(j);
    setPolicy(p);
    setRelease(!!p.cancel_releases);
  }

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, []);

  async function save() {
    try {
      const next = await api.savePolicy({
        exclusive_mode: policy.exclusive_mode,
        jam_fate: policy.jam_fate,
        cancel_releases: release,
        requeue_front: !!policy.requeue_front,
      });
      setPolicy(next);
      setMsg("取消是否释放独占已保存");
    } catch (ex) {
      setErr(ex.message);
    }
  }

  async function cancel(id) {
    setErr("");
    setMsg("");
    try {
      await api.cancel(id);
      setMsg(`作业#${id} 已取消`);
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    }
  }

  const live = jobs.filter((j) => !["已完成", "已取消", "已作废"].includes(j.status));

  return (
    <>
      <h2>取消栏</h2>
      <p className="lead">取消排队或开打中作业。策略决定取消后独占闩是否立刻释放。</p>
      <div className="panel">
        <div className="row">
          <label>
            取消释放独占
            <select value={release ? "1" : "0"} onChange={(e) => setRelease(e.target.value === "1")}>
              <option value="1">释放</option>
              <option value="0">不强制释放</option>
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
            {live.map((j) => (
              <tr key={j.id}>
                <td>{j.id}</td>
                <td>{j.title}</td>
                <td>{j.status}</td>
                <td>
                  <button type="button" onClick={() => cancel(j.id)}>
                    取消
                  </button>
                </td>
              </tr>
            ))}
            {!live.length && (
              <tr>
                <td colSpan={4}>没有可取消作业</td>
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

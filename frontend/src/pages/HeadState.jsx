import { useEffect, useState } from "react";
import { api } from "../api";

export default function HeadState() {
  const [heads, setHeads] = useState([]);
  const [locks, setLocks] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    Promise.all([api.heads(), api.locks()])
      .then(([h, l]) => {
        setHeads(h);
        setLocks(l);
      })
      .catch((e) => setErr(e.message));
  }, []);
  const lockMap = Object.fromEntries(locks.map((l) => [l.head_id, l]));
  return (
    <>
      <h2>机头态</h2>
      <p className="lead">机头态与独占闩并排看：空闲却占闩、开打中却无闩，都是合缝问题。</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>机头</th>
              <th>态</th>
              <th>闩</th>
              <th>作业</th>
            </tr>
          </thead>
          <tbody>
            {heads.map((h) => {
              const lk = lockMap[h.id] || {};
              return (
                <tr key={h.id}>
                  <td>{h.name}</td>
                  <td>{h.state}</td>
                  <td>{lk.held ? "已占" : "未占"}</td>
                  <td>{lk.job_id ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

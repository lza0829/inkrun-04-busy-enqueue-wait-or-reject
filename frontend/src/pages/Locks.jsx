import { useEffect, useState } from "react";
import { api } from "../api";

export default function Locks() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.locks().then(setRows).catch((e) => setErr(e.message));
  }, []);
  return (
    <>
      <h2>独占闩</h2>
      <p className="lead">每个机头同一时刻最多一笔开打作业。闩上的作业号要和机头态对得上。</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>机头</th>
              <th>名称</th>
              <th>是否占用</th>
              <th>作业号</th>
              <th>机头态</th>
              <th>占起时间</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.head_id}>
                <td>{r.head_id}</td>
                <td>{r.head_name}</td>
                <td>{r.held ? "已占" : "未占"}</td>
                <td>{r.job_id ?? "—"}</td>
                <td>{r.head_state}</td>
                <td>{r.since ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

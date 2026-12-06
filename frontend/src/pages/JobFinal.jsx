import { useEffect, useState } from "react";
import { api } from "../api";

export default function JobFinal() {
  const [jobs, setJobs] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.jobs().then(setJobs).catch((e) => setErr(e.message));
  }, []);
  const finals = jobs.filter((j) => ["已完成", "已取消", "已作废"].includes(j.status));
  return (
    <>
      <h2>作业终态</h2>
      <p className="lead">已完成、已取消、已作废的作业落在这里，便于和机头占用对账。</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>编号</th>
              <th>标题</th>
              <th>机头</th>
              <th>终态</th>
              <th>备注</th>
            </tr>
          </thead>
          <tbody>
            {finals.map((j) => (
              <tr key={j.id}>
                <td>{j.id}</td>
                <td>{j.title}</td>
                <td>{j.head_id}</td>
                <td>{j.status}</td>
                <td>{j.note}</td>
              </tr>
            ))}
            {!finals.length && (
              <tr>
                <td colSpan={5}>暂无终态作业</td>
              </tr>
            )}
          </tbody>
        </table>
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

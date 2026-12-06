import { useEffect, useState } from "react";
import { api } from "../api";

export default function Events() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.events().then(setRows).catch((e) => setErr(e.message));
  }, []);
  return (
    <>
      <h2>事记卷</h2>
      <p className="lead">入队、开打、卡纸、取消、重排队都记一笔，方便回放。</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>种类</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id}>
                <td>{e.at}</td>
                <td>{e.kind}</td>
                <td>{e.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

import { useEffect, useState } from "react";
import { api } from "../api";

export default function Heads() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.heads().then(setRows).catch((e) => setErr(e.message));
  }, []);
  return (
    <>
      <h2>机头册</h2>
      <p className="lead">登记可开打的机头与介质。空闲机头才能被假脱机作业独占。</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>机头</th>
              <th>名称</th>
              <th>介质</th>
              <th>状态</th>
              <th>已打页</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((h) => (
              <tr key={h.id}>
                <td>{h.id}</td>
                <td>{h.name}</td>
                <td>{h.media}</td>
                <td>
                  <span className={`tag ${h.state === "空闲" ? "ok" : h.state === "卡纸" ? "bad" : "warn"}`}>
                    {h.state}
                  </span>
                </td>
                <td>{h.pages_done}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {err && <p className="msg">{err}</p>}
      </div>
      <div className="hero-note">先看机头是否空闲，再去假脱机列入队，最后用开打手落独占闩。</div>
    </>
  );
}

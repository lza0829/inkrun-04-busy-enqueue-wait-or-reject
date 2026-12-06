import { useEffect, useState } from "react";
import { api } from "../api";

export default function PaperPath() {
  const [paper, setPaper] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.paper().then(setPaper).catch((e) => setErr(e.message));
  }, []);
  return (
    <>
      <h2>纸道旁读</h2>
      <p className="lead">看纸道有没有在途张、是否卡纸。旁读不能代替卡纸灯上的操作。</p>
      <div className="panel">
        {paper && (
          <table>
            <tbody>
              <tr>
                <th>卡纸</th>
                <td>{paper.jammed ? "是" : "否"}</td>
              </tr>
              <tr>
                <th>在途张</th>
                <td>{paper.sheet_in_path ? "有" : "无"}</td>
              </tr>
              <tr>
                <th>说明</th>
                <td>{paper.note}</td>
              </tr>
            </tbody>
          </table>
        )}
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

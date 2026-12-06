import { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [seam, setSeam] = useState(null);
  const [err, setErr] = useState("");

  async function refresh() {
    setErr("");
    try {
      setSeam(await api.verify());
    } catch (ex) {
      setErr(ex.message);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  return (
    <>
      <h2>印程合缝</h2>
      <p className="lead">对照假脱机作业终态、独占闩与机头态，查出占闩空闲、开打无纸道一类撕裂。</p>
      <div className="panel">
        <button type="button" onClick={refresh}>
          重新合缝
        </button>
        {seam && (
          <>
            <p className={seam["一致"] ? "okmsg" : "msg"}>
              {seam["一致"] ? "队列与机头态一致" : "发现撕裂"}
            </p>
            <p>
              作业数 {seam["作业数"]} · 开打中 {seam["开打中"]} · 纸道卡纸{" "}
              {seam["纸道卡纸"] ? "是" : "否"}
            </p>
            {!!seam["问题"]?.length && (
              <ul>
                {seam["问题"].map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            )}
          </>
        )}
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}

import { NavLink, Route, Routes } from "react-router-dom";
import Heads from "./pages/Heads";
import Spool from "./pages/Spool";
import Locks from "./pages/Locks";
import StartPrint from "./pages/StartPrint";
import Jam from "./pages/Jam";
import Cancel from "./pages/Cancel";
import Requeue from "./pages/Requeue";
import PaperPath from "./pages/PaperPath";
import JobFinal from "./pages/JobFinal";
import HeadState from "./pages/HeadState";
import Events from "./pages/Events";
import Verify from "./pages/Verify";
import BusyGate from "./pages/BusyGate";

const NAV = [
  ["/", "机头册"],
  ["/spool", "假脱机列"],
  ["/gate", "忙机入列闸"],
  ["/locks", "独占闩"],
  ["/start", "开打手"],
  ["/jam", "卡纸灯"],
  ["/cancel", "取消栏"],
  ["/requeue", "重排队"],
  ["/paper", "纸道旁读"],
  ["/final", "作业终态"],
  ["/head-state", "机头态"],
  ["/events", "事记卷"],
  ["/verify", "印程合缝"],
];

export default function App() {
  return (
    <div className="shell">
      <header className="brandbar">
        <h1>印程</h1>
        <p>假脱机作业入队、机头独占开打，卡纸与取消后的命运都落在队列与机头态上对读。</p>
        <span className="ribbon" />
      </header>
      <div className="layout">
        <nav>
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
        <main>
          <Routes>
            <Route path="/" element={<Heads />} />
            <Route path="/spool" element={<Spool />} />
            <Route path="/gate" element={<BusyGate />} />
            <Route path="/locks" element={<Locks />} />
            <Route path="/start" element={<StartPrint />} />
            <Route path="/jam" element={<Jam />} />
            <Route path="/cancel" element={<Cancel />} />
            <Route path="/requeue" element={<Requeue />} />
            <Route path="/paper" element={<PaperPath />} />
            <Route path="/final" element={<JobFinal />} />
            <Route path="/head-state" element={<HeadState />} />
            <Route path="/events" element={<Events />} />
            <Route path="/verify" element={<Verify />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

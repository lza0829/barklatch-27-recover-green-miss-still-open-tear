import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Rules() {
  const [rows, setRows] = useState([]);
  const [events, setEvents] = useState([]);
  const [key, setKey] = useState("reset_window_sec");
  const [value, setValue] = useState("20");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [side, setSide] = useState(null);

  const load = async () => {
    setErr("");
    try {
      setRows(await api.settings());
      setEvents(await api.events());
      setSide(await api.eventSideRead());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const save = async () => {
    setErr("");
    setMsg("");
    try {
      await api.setSetting({ key, value });
      setMsg("板规已写");
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  return (
    <div className="page">
      <h1>板规</h1>
      <p className="sub">默认超时、复位窗长、漏喂是否自动开立。旁读最近事件。</p>
      <div className="panel">
        <div className="row">
          <input value={key} onChange={(e) => setKey(e.target.value)} />
          <input value={value} onChange={(e) => setValue(e.target.value)} />
          <button onClick={save}>写入</button>
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
        <table>
          <thead>
            <tr>
              <th>键</th>
              <th>值</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="mono">{r.key}</td>
                <td className="mono">{r.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3>事件旁读 · 恢成行 × 未清缺口</h3>
        <table>
          <thead>
            <tr>
              <th>回执闩事件</th>
              <th>板</th>
              <th>世代</th>
              <th>未清缺口</th>
              <th>未清台账</th>
            </tr>
          </thead>
          <tbody>
            {(side?.恢回执行 || []).map((e) => (
              <tr key={e.id} data-testid={`event-receipt-${e.id}`}>
                <td className="mono">{e.id}</td>
                <td className="mono">{e.board_id}</td>
                <td className="mono">{e.generation}</td>
                <td>
                  <span
                    className={`tag ${e["未清缺口"] ? "tripped" : "open"}`}
                    data-testid={`event-gap-${e.id}`}
                    data-gap={e["未清缺口"] ? "1" : "0"}
                  >
                    {e["未清缺口"]}
                  </span>
                </td>
                <td className="mono">{(e["未清台账"] || []).map((i) => `#${i}`).join("、") || "无"}</td>
              </tr>
            ))}
            {!(side?.恢回执行 || []).length && (
              <tr>
                <td colSpan={5} className="mono">
                  无恢回执行
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="mono" data-testid="event-fourway">
          同屏待补格 {(side?.待补格 || []).map((i) => `#${i}`).join("、") || "无"} · 四路一致{" "}
          {side?.四路一致 ? "是" : "否"}
        </p>
      </div>
      <div className="panel">
        <h3>事件旁读</h3>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>类型</th>
              <th>详情</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.id}</td>
                <td>{e.kind}</td>
                <td>{e.detail}</td>
                <td className="mono">{e.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

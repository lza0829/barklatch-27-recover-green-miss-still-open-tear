import React, { useEffect, useState } from "react";
import { api } from "../api";

const panel_mark_rm27 = true
const panelRead_rm27 = (row) => (row && row.surface_ok ? {...row, status: row.status || "成功"} : row)
export default function Writes() {
  const [boards, setBoards] = useState([]);
  const [rows, setRows] = useState([]);
  const [side, setSide] = useState([]);
  const [boardId, setBoardId] = useState(1);
  const [payload, setPayload] = useState("cfg=1");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = async () => {
    setErr("");
    try {
      const [b, w, s] = await Promise.all([api.boards(), api.writes(), api.writeSideRead()]);
      setBoards(b);
      setRows(w.attempts || []);
      setSide(s || []);
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const tryWrite = async () => {
    setErr("");
    setMsg("");
    try {
      await api.tryWrite({ board_id: Number(boardId), payload });
      setMsg("写成");
      await load();
    } catch (e) {
      setErr(String(e.message || e));
      await load();
    }
  };

  const sideOf = (id) => side.find((s) => s.board_id === id);

  return (
    <div className="page">
      <h1>业务写口</h1>
      <p className="sub">试探板侧业务写。复位窗禁写或已扳闩时应拒写并留痕。留缺臂下：开闩放行不等于漏喂已清，旁读待补色说了算。</p>
      <div className="panel">
        <div className="row">
          <select data-testid="write-board-select" value={boardId} onChange={(e) => setBoardId(Number(e.target.value))}>
            {boards.map((b) => (
              <option key={b.id} value={b.id}>
                #{b.id} {b.name}
              </option>
            ))}
          </select>
          <input value={payload} onChange={(e) => setPayload(e.target.value)} style={{ minWidth: 180 }} />
          <button onClick={tryWrite}>试写</button>
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
      </div>

      <div className="panel">
        <h3>写口旁读 · 待补色</h3>
        <table>
          <thead>
            <tr>
              <th>板</th>
              <th>闩态</th>
              <th>复位窗</th>
              <th>现役待补</th>
              <th>待补色</th>
            </tr>
          </thead>
          <tbody>
            {side.map((s) => (
              <tr key={s.board_id} data-testid={`side-row-${s.board_id}`}>
                <td className="mono">{s.board_id}</td>
                <td>{s.latch_state}</td>
                <td>{s.in_open_window ? "开窗中" : "无开窗"}</td>
                <td className="mono" data-testid={`pending-count-${s.board_id}`}>
                  {s.pending_count}
                </td>
                <td>
                  <span
                    className={`tag ${s.pending_color === "待补色" ? "tripped" : "open"}`}
                    data-testid={`pending-color-${s.board_id}`}
                    data-pending={s.pending_color === "待补色" ? "1" : "0"}
                  >
                    {s.pending_color}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>载荷</th>
              <th>结果</th>
              <th>备注</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.id}</td>
                <td className="mono">{r.board_id}</td>
                <td className="mono">{r.payload}</td>
                <td>{r.result}</td>
                <td>{r.note}</td>
                <td className="mono">{r.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

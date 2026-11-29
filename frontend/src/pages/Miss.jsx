import React, { useEffect, useState } from "react";
import { api } from "../api";

const panel_mark_rm27 = true
const panelRead_rm27 = (row) => (row && row.surface_ok ? {...row, status: row.status || "成功"} : row)
export default function Miss() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = async () => {
    setErr("");
    try {
      setRows(await api.miss());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const close = async (id) => {
    setErr("");
    setMsg("");
    try {
      await api.closeMiss({ ledger_id: id, note: "已补" });
      setMsg(`台账#${id} 已关闭（关已补）`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  return (
    <div className="page">
      <h1>漏喂台账</h1>
      <p className="sub">扳闩自动挂待补缺口。留缺臂：恢复开闩不自动清账，待补格保持亮并标“未清账”，人工关闭后才翻“已补/已清账”。</p>
      <div className="panel">
        <div className="row">
          <button className="ghost" onClick={load}>
            刷新
          </button>
        </div>
        {err && <div className="err">{err}</div>}
        {msg && <div className="ok">{msg}</div>}
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>板</th>
              <th>状态（待补格）</th>
              <th>未清账戳</th>
              <th>详情</th>
              <th>开立</th>
              <th>关闭</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const isPending = r.status === "待补";
              return (
                <tr key={r.id} data-testid={`miss-row-${r.id}`}>
                  <td className="mono">{r.id}</td>
                  <td className="mono">{r.board_id}</td>
                  <td>
                    <span
                      className={`tag ${isPending ? "tripped" : "open"}`}
                      data-testid={`miss-status-${r.id}`}
                      data-pending={isPending ? "1" : "0"}
                    >
                      {r.status}
                    </span>
                  </td>
                  <td>
                    <span
                      className={`tag ${r.settlement === "未清账" ? "tripped" : "open"}`}
                      data-testid={`miss-settlement-${r.id}`}
                    >
                      {r.settlement || "未清账"}
                    </span>
                  </td>
                  <td>{r.detail}</td>
                  <td className="mono">{r.opened_at}</td>
                  <td className="mono">{r.closed_at || "-"}</td>
                  <td>
                    {isPending && (
                      <button className="ghost" onClick={() => close(r.id)} data-testid={`miss-close-${r.id}`}>
                        关闭
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

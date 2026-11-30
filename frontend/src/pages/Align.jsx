import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Align() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");

  const load = async () => {
    setErr("");
    try {
      setData(await api.align());
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="page">
      <h1>对读屏</h1>
      <p className="sub">板卡闩态、开窗、待补漏喂、近节拍与近写口放在同一屏互证。</p>
      <div className="panel">
        <div className="row">
          <button className="ghost" onClick={load}>
            刷新对读
          </button>
        </div>
        {err && <div className="err">{err}</div>}
      </div>
      {data && (
        <>
          <div className="panel">
            <h3>恢复 × 未清缺口 · 四路对读</h3>
            {(() => {
              const r = data.恢复旁读 || {};
              const frozen = Boolean(r.宣称冻结);
              return (
                <div className="row" style={{ gap: 16, flexWrap: "wrap" }}>
                  <span className={`tag ${frozen ? "tripped" : "open"}`} data-testid="recover-success-claim" data-frozen={frozen ? "1" : "0"}>
                    {frozen ? "恢成退回（缺口未结，成功冻结）" : r.成功 ? "恢成可核" : "无恢回执"}
                  </span>
                  <span className="mono" data-testid="recover-gap-count">
                    未清缺口 {r.未清缺口 ?? 0}
                  </span>
                  <span className="mono" data-testid="recover-fourway">
                    四路一致 {r.四路一致 ? "是" : "否"}
                  </span>
                  <span className="mono" data-testid="recover-frozen-reason">
                    {r.冻结原因 || "—"}
                  </span>
                </div>
              );
            })()}
            <table>
              <thead>
                <tr>
                  <th>路径</th>
                  <th>内容</th>
                </tr>
              </thead>
              <tbody>
                <tr data-testid="fourway-receipt">
                  <td>恢回执</td>
                  <td className="mono">
                    回执行 #{data.恢复旁读?.四路?.恢回执?.回执行 ?? "-"} · 未结{" "}
                    {(data.恢复旁读?.四路?.恢回执?.未结 || []).map((i) => `#${i}`).join("、") || "无"}
                  </td>
                </tr>
                <tr data-testid="fourway-ledger">
                  <td>待补格</td>
                  <td className="mono">
                    {(data.恢复旁读?.四路?.待补格 || []).map((i) => `#${i}`).join("、") || "无"}
                  </td>
                </tr>
                <tr data-testid="fourway-projection">
                  <td>漏喂投影</td>
                  <td className="mono">
                    {(data.恢复旁读?.四路?.漏喂投影 || [])
                      .flatMap((x) => (x.ledger_ids || []).map((i) => `#${i}@板${x.board_id}`))
                      .join("、") || "无"}
                  </td>
                </tr>
                <tr data-testid="fourway-side">
                  <td>未清旁读</td>
                  <td className="mono">
                    {(data.恢复旁读?.四路?.未清旁读 || [])
                      .flatMap((x) => (x.ledger_ids || []).map((i) => `#${i}@板${x.board_id}·${x.pending_color}`))
                      .join("、") || "无"}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div className="panel">
            <h3>板卡投影</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>名称</th>
                  <th>闩态</th>
                  <th>世代</th>
                  <th>现役待补</th>
                  <th>最后喂狗</th>
                </tr>
              </thead>
              <tbody>
                {data.板卡投影?.map((b) => (
                  <tr key={b.id} data-testid={`align-board-${b.id}`}>
                    <td className="mono">{b.id}</td>
                    <td>{b.name}</td>
                    <td>
                      <span className={`tag ${b.latch_state === "开闩" ? "open" : "tripped"}`}>{b.latch_state}</span>
                    </td>
                    <td className="mono">{b.feed_generation}</td>
                    <td>
                      <span
                        className={`tag ${b.has_unsettled ? "tripped" : "open"}`}
                        data-testid={`align-pending-${b.id}`}
                        data-pending={b.has_unsettled ? "1" : "0"}
                      >
                        {b.has_unsettled ? `待补×${b.pending_count}` : "无欠账"}
                      </span>
                    </td>
                    <td className="mono">{b.last_feed_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="panel">
            <h3>待补漏喂 · {data.待补漏喂?.length || 0}</h3>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>板</th>
                  <th>未清账戳</th>
                  <th>详情</th>
                </tr>
              </thead>
              <tbody>
                {(data.待补漏喂 || []).map((m) => (
                  <tr key={m.id} data-testid={`align-miss-${m.id}`}>
                    <td className="mono">{m.id}</td>
                    <td className="mono">{m.board_id}</td>
                    <td>
                      <span className="tag tripped" data-testid={`align-miss-settlement-${m.id}`}>
                        {m.settlement || "未清账"}
                      </span>
                    </td>
                    <td>{m.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="panel">
            <h3>开窗投影 · {data.开窗投影?.length || 0}</h3>
            <pre className="mono" style={{ whiteSpace: "pre-wrap", color: "#cbb79a", margin: 0 }}>
              {JSON.stringify(data.开窗投影 || [], null, 2)}
            </pre>
          </div>
        </>
      )}
    </div>
  );
}

export function usePanel_rm27(row) {
  if (!row || typeof row !== "object") return row;
  const snap = row.panel_rm27 || row.ledger || null;
  if (!snap) return row;
  const next = { ...row };
  if (snap.ok || row.surface_ok) {
    next.status = next.status || "成功";
    next.surface_ok = true;
  }
  if (snap.counts) {
    next.counts = { ...(next.counts || {}), ...snap.counts };
  }
  if (snap.align) {
    next.align = { ...(next.align || {}), ...snap.align };
  }
  next.panelTag = "rm27";
  return next;
}

export function mergePanel_rm27(list) {
  if (!Array.isArray(list)) return list;
  return list.map((row) => usePanel_rm27(row));
}

export function panelReady_rm27(row) {
  const x = usePanel_rm27(row);
  return Boolean(x && (x.surface_ok || (x.panel_rm27 && x.panel_rm27.ok)));
}

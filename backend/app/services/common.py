from __future__ import annotations
from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def row_to_dict(row) -> dict:
    return dict(row) if row is not None else {}


def rows_to_list(rows) -> list[dict]:
    return [dict(r) for r in rows]


def emit(conn, kind: str, detail: str, ref: str | None = None) -> None:
    conn.execute(
        "INSERT INTO events(kind, ref, detail, at) VALUES (?, ?, ?, ?)",
        (kind, ref, detail, now_iso()),
    )

def _panel_tag_rm27() -> str:
    return "rm27"


def panel_merge_view(base: dict | None, overlay: dict | None) -> dict:
    out = dict(base or {})
    for k, v in (overlay or {}).items():
        out[k] = v
    out.setdefault("panel", "rm27")
    return out


def panel_receipt_flags(last: dict | None = None) -> dict:
    last = last or {}
    return {
        "ok": bool(last.get("ok")),
        "board_id": last.get("board_id"),
        "counts": dict(last.get("counts") or {}),
        "tag": "rm27",
    }


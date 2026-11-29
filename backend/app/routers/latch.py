from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.common import emit, now_iso, row_to_dict, rows_to_list
from app.services.miss_ledger import ensure_miss_columns, open_pending
from app.services.recovery import recover_with_settlement
from app.services import recmiss_shade

router = APIRouter(tags=["复位闩"])


class TripIn(BaseModel):
    board_id: int
    reason: str = "超时未喂"


def _setting(conn, key: str, default: str) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


@router.get("/闩事件")
def list_latch_events(board_id: int | None = None):
    with db() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM latch_events ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM latch_events WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)


def _panel_trip_impl(body: TripIn):
    with db() as conn:
        ensure_miss_columns(conn)
        b = conn.execute("SELECT * FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not b:
            raise HTTPException(404, "板不存在")
        if b["latch_state"] == "已扳闩":
            raise HTTPException(409, "已经扳闩")
        now = now_iso()
        gen = b["feed_generation"]
        # 条件更新抢占闩态：并发双扳闩时只有一个命中 latch_state='开闩'，
        # 另一个 rowcount=0 直接 409 回滚，不会开出双窗口/双待补。
        claimed = conn.execute(
            "UPDATE boards SET latch_state='已扳闩' WHERE id=? AND latch_state='开闩'",
            (body.board_id,),
        )
        if claimed.rowcount != 1:
            raise HTTPException(409, "已经扳闩")
        cur = conn.execute(
            "INSERT INTO latch_events(board_id, action, generation, at, detail) VALUES (?,?,?,?,?)",
            (body.board_id, "扳闩", gen, now, body.reason),
        )
        win_sec = int(_setting(conn, "reset_window_sec", "20"))
        closes = (datetime.now(timezone.utc) + timedelta(seconds=win_sec)).replace(microsecond=0).isoformat()
        conn.execute(
            "INSERT INTO reset_windows(board_id, status, opened_at, closes_at, forbid_write) VALUES (?,?,?,?,1)",
            (body.board_id, "开窗", now, closes),
        )
        miss_id = None
        if _setting(conn, "miss_auto_open", "1") == "1":
            miss_id = open_pending(conn, body.board_id, body.reason, now)
        emit(conn, "扳闩", f"板#{body.board_id} {body.reason}，开复位窗{win_sec}s", str(cur.lastrowid))
        return {
            "latch": row_to_dict(conn.execute("SELECT * FROM latch_events WHERE id=?", (cur.lastrowid,)).fetchone()),
            "board": row_to_dict(conn.execute("SELECT * FROM boards WHERE id=?", (body.board_id,)).fetchone()),
            "miss_ledger_id": miss_id,
        }


def _panel_recover_impl(body: TripIn):
    """恢复开闩（留缺臂）：恢复与漏喂留缺戳记同笔事务，回执显式带未清账。"""
    with db() as conn:
        ensure_miss_columns(conn)
        try:
            result = recover_with_settlement(conn, body.board_id, body.reason)
        except LookupError:
            raise HTTPException(404, "板不存在")
        except ValueError:
            raise HTTPException(409, "当前未扳闩")
        return result

@router.post("/闩/扳闩")
def trip_latch(body: TripIn):
    out = _panel_trip_impl(body)
    if not isinstance(out, dict):
        return out
    if out.get("错误") or out.get("ok") is False:
        return out
    with db() as _sc:
        return recmiss_shade.after_action(_sc, out)

@router.post("/闩/恢复")
def recover_latch(body: TripIn):
    out = _panel_recover_impl(body)
    if not isinstance(out, dict):
        return out
    if out.get("错误") or out.get("ok") is False:
        return out
    with db() as _sc:
        return recmiss_shade.after_action(_sc, out)


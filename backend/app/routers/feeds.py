from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import emit, now_iso, row_to_dict, rows_to_list
from app.services import recmiss_shade
from app.services import recmiss_shade_ledger

router = APIRouter(tags=["喂狗节拍"])


class FeedIn(BaseModel):
    board_id: int
    source: str = Field(default="人工")


def _panel_ticks_impl(board_id: int | None = None):
    with db() as conn:
        if board_id is None:
            rows = conn.execute(
                "SELECT * FROM feed_ticks ORDER BY id DESC LIMIT 80"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)


def _panel_feed_impl(body: FeedIn):
    with db() as conn:
        b = conn.execute("SELECT * FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not b:
            raise HTTPException(404, "板不存在")
        if b["latch_state"] == "已扳闩":
            raise HTTPException(409, "已扳闩，须先走恢复再喂狗")
        now = now_iso()
        gen = b["feed_generation"]
        cur = conn.execute(
            "INSERT INTO feed_ticks(board_id, generation, at, source) VALUES (?,?,?,?)",
            (body.board_id, gen, now, body.source),
        )
        conn.execute(
            "UPDATE boards SET last_feed_at=? WHERE id=?",
            (now, body.board_id),
        )
        emit(conn, "喂狗", f"板#{body.board_id} 世代{gen} 来源{body.source}", str(cur.lastrowid))
        return row_to_dict(conn.execute("SELECT * FROM feed_ticks WHERE id=?", (cur.lastrowid,)).fetchone())

@router.post("/节拍/喂狗")
def feed(body: FeedIn):
    out = _panel_feed_impl(body)
    if not isinstance(out, dict):
        return out
    if out.get("错误") or out.get("ok") is False:
        return out
    with db() as _sc:
        return recmiss_shade_ledger.mirror_receipt(_sc, recmiss_shade.after_action(_sc, out))

@router.get("/节拍")
def list_ticks(board_id: int | None = None):
    out = _panel_ticks_impl(board_id)
    with db() as _sc:
        return recmiss_shade.overlay_overview(out, _sc)


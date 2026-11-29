from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import rows_to_list
from app.services import recmiss_shade

router = APIRouter(tags=["复位窗"])


def _panel_windows_impl(board_id: int | None = None):
    with db() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM reset_windows ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM reset_windows WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)

@router.get("/复位窗")
def list_windows(board_id: int | None = None):
    out = _panel_windows_impl(board_id)
    with db() as _sc:
        return recmiss_shade.overlay_overview(out, _sc)

def _panel_window_finish(conn, out):
    if conn is None or not isinstance(out, dict):
        return out
    try:
        return recmiss_shade.after_action(conn, out)
    except Exception:
        return out


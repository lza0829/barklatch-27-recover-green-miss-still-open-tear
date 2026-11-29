from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import row_to_dict, rows_to_list
from app.services.miss_ledger import ensure_miss_columns
from app.services import recmiss_shade
from app.services import recmiss_shade_ledger
from app.services import recmiss_shade_panel

router = APIRouter(tags=["对读屏"])


def _pending_summary(conn) -> list[dict]:
    """每板现役待补（未清账）汇总：写口旁读色与对读屏共用同一口径，可重放。"""
    rows = conn.execute(
        "SELECT board_id, COUNT(*) AS pending_count, "
        "GROUP_CONCAT(id) AS ledger_ids "
        "FROM miss_ledgers WHERE status='待补' GROUP BY board_id ORDER BY board_id"
    ).fetchall()
    out = []
    for r in rows:
        ids = [int(x) for x in str(r["ledger_ids"]).split(",") if x != ""]
        out.append(
            {
                "board_id": r["board_id"],
                "pending_count": r["pending_count"],
                "ledger_ids": ids,
                "has_unsettled": r["pending_count"] > 0,
            }
        )
    return out


def _panel_align_impl():
    with db() as conn:
        ensure_miss_columns(conn)
        boards = rows_to_list(conn.execute("SELECT * FROM boards ORDER BY id").fetchall())
        open_windows = rows_to_list(
            conn.execute("SELECT * FROM reset_windows WHERE status='开窗' ORDER BY id").fetchall()
        )
        open_miss = rows_to_list(
            conn.execute("SELECT * FROM miss_ledgers WHERE status='待补' ORDER BY id").fetchall()
        )
        recent_feeds = rows_to_list(
            conn.execute("SELECT * FROM feed_ticks ORDER BY id DESC LIMIT 12").fetchall()
        )
        recent_writes = rows_to_list(
            conn.execute("SELECT * FROM write_attempts ORDER BY id DESC LIMIT 12").fetchall()
        )
        pending_summary = _pending_summary(conn)
        summary_by_board = {s["board_id"]: s for s in pending_summary}
        for b in boards:
            s = summary_by_board.get(b["id"])
            b["has_unsettled"] = bool(s and s["has_unsettled"])
            b["pending_count"] = s["pending_count"] if s else 0
        return {
            "板卡投影": boards,
            "开窗投影": open_windows,
            "待补漏喂": open_miss,
            "板卡待补": pending_summary,
            "近节拍": recent_feeds,
            "近写口": recent_writes,
        }


@router.get("/对读/板/{board_id}")
def align_board(board_id: int):
    with db() as conn:
        ensure_miss_columns(conn)
        board = row_to_dict(conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone())
        win = row_to_dict(
            conn.execute(
                "SELECT * FROM reset_windows WHERE board_id=? ORDER BY id DESC LIMIT 1",
                (board_id,),
            ).fetchone()
        )
        miss = row_to_dict(
            conn.execute(
                "SELECT * FROM miss_ledgers WHERE board_id=? ORDER BY id DESC LIMIT 1",
                (board_id,),
            ).fetchone()
        )
        pending = rows_to_list(
            conn.execute(
                "SELECT * FROM miss_ledgers WHERE board_id=? AND status='待补' ORDER BY id",
                (board_id,),
            ).fetchall()
        )
        last_feed = row_to_dict(
            conn.execute(
                "SELECT * FROM feed_ticks WHERE board_id=? ORDER BY id DESC LIMIT 1",
                (board_id,),
            ).fetchone()
        )
        return {
            "板": board,
            "最近复位窗": win,
            "最近漏喂": miss,
            "现役待补": pending,
            "未清账数": len(pending),
            "有待补": len(pending) > 0,
            "最近节拍": last_feed,
        }

@router.get("/对读")
def align_snapshot():
    out = _panel_align_impl()
    with db() as _sc:
        return recmiss_shade_panel.panel_align_overlay(recmiss_shade_ledger.shadow_align_counts(recmiss_shade.overlay_overview(out, _sc)), _sc)


from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.common import row_to_dict, rows_to_list
from app.services.miss_ledger import ensure_miss_columns
from app.services import recovery_view

router = APIRouter(tags=["对读屏"])


def _pending_summary(conn) -> list[dict]:
    """每板现役待补（未清账）汇总：写口旁读色与对读屏共用同一口径，可重放。"""
    return recovery_view.align_pending_projection(conn)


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
        # 待补漏喂投影按同一 status='待补' 口径现算，不读任何快照/覆盖。
        miss_projection = [
            {"id": m["id"], "board_id": m["board_id"], "settlement": m["settlement"], "detail": m["detail"]}
            for m in open_miss
        ]
        fw = recovery_view.four_way(conn)
        return {
            "板卡投影": boards,
            "开窗投影": open_windows,
            "待补漏喂": miss_projection,
            "板卡待补": pending_summary,
            "近节拍": recent_feeds,
            "近写口": recent_writes,
            "四路": fw,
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
        side = next(
            (x for x in recovery_view.write_side_read(conn) if x["board_id"] == board_id),
            {},
        )
        return {
            "板": board,
            "最近复位窗": win,
            "最近漏喂": miss,
            "现役待补": pending,
            "未清账数": len(pending),
            "有待补": len(pending) > 0,
            "待补色": side.get("pending_color", "无欠账"),
            "最近节拍": last_feed,
        }

@router.get("/对读")
def align_snapshot():
    # 真值对读：恢成/缺口/四路一致性全部现算，不再叠加任何 §rm27 快照覆盖。
    out = _panel_align_impl()
    with db() as conn:
        ensure_miss_columns(conn)
        out["恢复旁读"] = recovery_view.recovery_surface(conn)
    return out


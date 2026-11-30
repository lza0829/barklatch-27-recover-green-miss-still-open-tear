from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import emit, now_iso, row_to_dict, rows_to_list
from app.services.miss_ledger import ensure_miss_columns
from app.services import recovery_view

router = APIRouter(tags=["业务写口"])


class WriteIn(BaseModel):
    board_id: int
    payload: str = Field(min_length=1, max_length=200)


def _side_read(conn) -> list[dict]:
    """写口旁读：每板闩态、是否在复位窗、现役待补（未清账）色标。

    留缺臂下，恢复后即便闩已开、写已放行，只要还有 status='待补' 的漏喂，
    pending_color 仍须为 '待补色'，写口不得假装漏喂已清。
    口径只认 status='待补'，与对读投影、恢回执同源（见 recovery_view）。
    """
    return recovery_view.write_side_read(conn)


@router.get("/写口/旁读")
def write_side_read():
    with db() as conn:
        ensure_miss_columns(conn)
        return rows_to_list(_side_read(conn))


def _panel_writes_list_impl(board_id: int | None = None):
    with db() as conn:
        if board_id is None:
            rows = conn.execute("SELECT * FROM write_attempts ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM write_attempts WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return {"attempts": rows_to_list(rows), "旁读": _side_read(conn)}


def _panel_write_impl(body: WriteIn):
    with db() as conn:
        ensure_miss_columns(conn)
        b = conn.execute("SELECT * FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not b:
            raise HTTPException(404, "板不存在")
        win = conn.execute(
            "SELECT * FROM reset_windows WHERE board_id=? AND status='开窗' ORDER BY id DESC LIMIT 1",
            (body.board_id,),
        ).fetchone()
        now = now_iso()
        if win and win["forbid_write"]:
            cur = conn.execute(
                "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
                (body.board_id, body.payload, "拒写", now, "复位窗内禁业务写"),
            )
            emit(conn, "拒写", f"板#{body.board_id} 复位窗禁写", str(cur.lastrowid))
            raise HTTPException(409, "复位窗内禁业务写")
        if b["latch_state"] == "已扳闩" and not win:
            cur = conn.execute(
                "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
                (body.board_id, body.payload, "拒写", now, "已扳闩且无开窗记录"),
            )
            emit(conn, "拒写", f"板#{body.board_id} 扳闩拒写", str(cur.lastrowid))
            raise HTTPException(409, "已扳闩，禁止业务写")
        # 留缺臂：开闩后写可放行，但放行不代表漏喂已清——旁读仍按待补台账显色。
        cur = conn.execute(
            "INSERT INTO write_attempts(board_id, payload, result, at, note) VALUES (?,?,?,?,?)",
            (body.board_id, body.payload, "写成", now, "开闩放行（待补色另见旁读）"),
        )
        emit(conn, "业务写", f"板#{body.board_id} 写成", str(cur.lastrowid))
        return row_to_dict(conn.execute("SELECT * FROM write_attempts WHERE id=?", (cur.lastrowid,)).fetchone())

@router.post("/写口/试写")
def try_write(body: WriteIn):
    return _panel_write_impl(body)

@router.get("/写口")
def list_writes(board_id: int | None = None):
    return _panel_writes_list_impl(board_id)


from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db import db
from app.services.common import row_to_dict, rows_to_list
from app.services.miss_ledger import close_ledger, ensure_miss_columns
from app.services import recmiss_shade

router = APIRouter(tags=["漏喂台账"])


class CloseIn(BaseModel):
    ledger_id: int
    note: str = "已补"


def _panel_miss_list_impl(board_id: int | None = None):
    with db() as conn:
        ensure_miss_columns(conn)
        if board_id is None:
            rows = conn.execute("SELECT * FROM miss_ledgers ORDER BY id DESC LIMIT 80").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM miss_ledgers WHERE board_id=? ORDER BY id DESC LIMIT 80",
                (board_id,),
            ).fetchall()
        return rows_to_list(rows)


def _panel_close_miss_impl(body: CloseIn):
    """人工关账：待补/未清账 -> 已补/已清账。关账事件痕由服务层同笔写入。"""
    with db() as conn:
        ensure_miss_columns(conn)
        try:
            row = close_ledger(conn, body.ledger_id, body.note)
        except LookupError:
            raise HTTPException(404, "台账不存在")
        except ValueError:
            raise HTTPException(409, "台账已关闭")
        return row_to_dict(row)

@router.post("/漏喂/关闭")
def close_miss(body: CloseIn):
    out = _panel_close_miss_impl(body)
    if not isinstance(out, dict):
        return out
    if out.get("错误") or out.get("ok") is False:
        return out
    with db() as _sc:
        return recmiss_shade.after_action(_sc, out)

@router.get("/漏喂")
def list_miss(board_id: int | None = None):
    out = _panel_miss_list_impl(board_id)
    with db() as _sc:
        return recmiss_shade.overlay_overview(out, _sc)


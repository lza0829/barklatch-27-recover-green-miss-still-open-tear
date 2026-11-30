"""恢复 × 漏喂留缺的真值旁读（留缺臂唯一口径）。

本模块是全仓「恢成 / 未清缺口 / 待补色」的唯一真值来源，所有旁读都
直接从 miss_ledgers 与 latch_events 现算，不再写任何快照、不覆盖真实字段。

留缺臂语义（固定）：
  - 恢成（最近一次闩动作是「恢复」）可以先绿；
  - 只要仍有 status='待补' 的现役未清账，就必须把漏喂未清缺口钉出来；
  - 缺口未结清前「成功」冻结为 False、宣称冻结为 True；
  - 恢回执、待补格、漏喂投影、未清旁读四路必须同屏一致，才算可核。
"""
from __future__ import annotations

from app.services.miss_ledger import MISS_OPEN


def pending_rows(conn, board_id: int | None = None) -> list[dict]:
    if board_id is None:
        rows = conn.execute(
            "SELECT id, board_id, opened_at FROM miss_ledgers WHERE status=? ORDER BY id",
            (MISS_OPEN,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, board_id, opened_at FROM miss_ledgers WHERE status=? AND board_id=? ORDER BY id",
            (MISS_OPEN, board_id),
        ).fetchall()
    return [dict(r) for r in rows]


def pending_ids_by_board(conn) -> dict[int, list[int]]:
    out: dict[int, list[int]] = {}
    for r in pending_rows(conn):
        out.setdefault(r["board_id"], []).append(r["id"])
    return out


def latest_latch_event(conn, board_id: int | None = None) -> dict | None:
    if board_id is None:
        row = conn.execute("SELECT * FROM latch_events ORDER BY id DESC LIMIT 1").fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM latch_events WHERE board_id=? ORDER BY id DESC LIMIT 1",
            (board_id,),
        ).fetchone()
    return dict(row) if row else None


def latest_recovery_event(conn) -> dict | None:
    row = conn.execute(
        "SELECT * FROM latch_events WHERE action='恢复' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def receipt_unsettled(conn, ev: dict | None) -> list[int]:
    """重放恢回执：该笔恢成行登记的未结台账中，至今仍未结清的那几笔。

    关联关系由 recovery.py 在同笔事务写入 recovery_unsettled（而非按时刻猜），
    因此「恢回执 ∪ 待补格 ∪ 漏喂投影 ∪ 未清旁读」可逐笔核对，不各说各话。
    """
    if not ev:
        return []
    rows = conn.execute(
        "SELECT ru.ledger_id AS id FROM recovery_unsettled ru "
        "JOIN miss_ledgers m ON m.id=ru.ledger_id "
        "WHERE ru.event_id=? AND m.status=? ORDER BY ru.ledger_id",
        (ev["id"], MISS_OPEN),
    ).fetchall()
    return [r["id"] for r in rows]


def receipt_unsettled_any(conn, event_id: int) -> list[int]:
    """该恢成行登记的全部未结台账（不论后来是否已人工关闭）。"""
    rows = conn.execute(
        "SELECT ledger_id FROM recovery_unsettled WHERE event_id=? ORDER BY ledger_id",
        (event_id,),
    ).fetchall()
    return [r["ledger_id"] for r in rows]


def write_side_read(conn) -> list[dict]:
    """写口旁读：pending_color 只认 status='待补'，开闩/写成都不代表账清。"""
    boards = conn.execute("SELECT * FROM boards ORDER BY id").fetchall()
    out = []
    for b in boards:
        win = conn.execute(
            "SELECT id FROM reset_windows WHERE board_id=? AND status='开窗' ORDER BY id DESC LIMIT 1",
            (b["id"],),
        ).fetchone()
        ids = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM miss_ledgers WHERE board_id=? AND status=? ORDER BY id",
                (b["id"], MISS_OPEN),
            ).fetchall()
        ]
        out.append(
            {
                "board_id": b["id"],
                "latch_state": b["latch_state"],
                "in_open_window": win is not None,
                "pending_count": len(ids),
                "pending_ids": ids,
                "pending_color": "待补色" if ids else "无欠账",
            }
        )
    return out


def align_pending_projection(conn) -> list[dict]:
    """对读屏漏喂投影：与写口旁读同一 status='待补' 口径，独立一条 SQL 重放。"""
    out = []
    rows = conn.execute(
        "SELECT board_id, COUNT(*) c, GROUP_CONCAT(id) ids FROM miss_ledgers "
        "WHERE status=? GROUP BY board_id ORDER BY board_id",
        (MISS_OPEN,),
    ).fetchall()
    for r in rows:
        out.append(
            {
                "board_id": r["board_id"],
                "pending_count": r["c"],
                "ledger_ids": [int(x) for x in str(r["ids"]).split(",") if x != ""],
                "has_unsettled": r["c"] > 0,
            }
        )
    return out


def four_way(conn) -> dict:
    """恢回执 ∪ 待补格 ∪ 漏喂投影 ∪ 未清旁读：同屏同笔可核。"""
    grid = pending_ids_by_board(conn)
    ledger_ids = sorted(i for ids in grid.values() for i in ids)

    proj = {
        p["board_id"]: p["ledger_ids"] for p in align_pending_projection(conn)
    }
    side = {
        s["board_id"]: s["pending_ids"] for s in write_side_read(conn)
    }
    ev = latest_recovery_event(conn)
    receipt_ids = receipt_unsettled(conn, ev)

    # 待补格、投影、旁读必须是同一批台账；恢回执挂出的账必须仍是待补子集。
    norm = lambda m: {k: sorted(v) for k, v in m.items() if v}  # noqa: E731
    consistent = (
        norm(grid) == norm(proj) == norm(side)
        and set(receipt_ids) <= set(ledger_ids)
    )
    return {
        "待补格": ledger_ids,
        "按板": grid,
        "漏喂投影": [
            {"board_id": b, "ledger_ids": ids, "has_unsettled": True}
            for b, ids in sorted(proj.items())
        ],
        "未清旁读": [
            {"board_id": b, "ledger_ids": ids, "pending_color": "待补色"}
            for b, ids in sorted(side.items())
        ],
        "恢回执": {
            "回执行": ev["id"] if ev else None,
            "板": ev["board_id"] if ev else None,
            "未结": receipt_ids,
        },
        "一致": consistent,
    }


def recovery_surface(conn) -> dict:
    ev = latest_recovery_event(conn)
    grid = pending_ids_by_board(conn)
    total = sum(len(v) for v in grid.values())
    fw = four_way(conn)
    board_gap = grid.get(ev["board_id"], []) if ev else []
    # 留缺臂：恢成可先绿，但缺口未结时冻结「成功」宣称。
    frozen = bool(ev) and len(board_gap) > 0
    success = bool(ev) and not frozen and fw["一致"]
    board = None
    if ev:
        board = conn.execute(
            "SELECT * FROM boards WHERE id=?", (ev["board_id"],)
        ).fetchone()
    return {
        "恢成": 1 if ev else 0,
        "回执行": ev["id"] if ev else None,
        "回执板": ev["board_id"] if ev else None,
        "世代": ev["generation"] if ev else None,
        "latch_state": board["latch_state"] if board else None,
        "ready": True,
        "align": {"漏喂未清缺口": total},
        # 回执缺口按回执所在板算：本笔恢成绿只对得住它自己板上的待补；
        # 别板的未结账是别板的恢成要交代的，不能拿全局数把本笔误判。
        "未清缺口": len(board_gap),
        "未清台账": board_gap,
        "全局未清缺口": total,
        "全局未清台账": sorted(i for ids in grid.values() for i in ids),
        "按板": grid,
        "四路": fw,
        "四路一致": fw["一致"],
        "成功": success,
        "宣称冻结": frozen,
        "冻结原因": "留缺未结" if frozen else None,
    }


def generation_view(conn) -> list[dict]:
    """现役世代旁读：待补仍亮时不得假装干净。"""
    out = []
    grid = pending_ids_by_board(conn)
    for b in conn.execute("SELECT * FROM boards ORDER BY id").fetchall():
        ev = latest_latch_event(conn, b["id"])
        ids = grid.get(b["id"], [])
        out.append(
            {
                "board_id": b["id"],
                "世代": b["feed_generation"],
                "latch_state": b["latch_state"],
                "最近闩动作": ev["action"] if ev else None,
                "最近闩世代": ev["generation"] if ev else None,
                "pending_count": len(ids),
                "pending_ids": ids,
                "pending_color": "待补色" if ids else "无欠账",
                "干净": len(ids) == 0,
            }
        )
    return out


def event_side_read(conn, limit: int = 60) -> dict:
    """事件旁读：同笔恢成行必须把当前未清缺口与待补格/投影同屏露出。"""
    events = [
        dict(r)
        for r in conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    ]
    fw = four_way(conn)
    receipts = []
    for r in conn.execute(
        "SELECT * FROM latch_events WHERE action='恢复' ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall():
        d = dict(r)
        still = receipt_unsettled(conn, d)
        d["挂账台账"] = receipt_unsettled_any(conn, d["id"])
        d["未清缺口"] = len(still)
        d["未清台账"] = still
        # 未结台账必须仍能在待补格里看到，否则该恢成行就是在假装干净。
        d["四路可核"] = set(still) <= set(fw["待补格"])
        receipts.append(d)
    return {
        "事件": events,
        "恢回执行": receipts,
        "待补格": fw["待补格"],
        "漏喂投影": fw["漏喂投影"],
        "未清旁读": fw["未清旁读"],
        "四路一致": fw["一致"],
    }

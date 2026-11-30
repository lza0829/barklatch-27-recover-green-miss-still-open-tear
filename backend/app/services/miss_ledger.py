"""漏喂台账服务：待补开立、留缺戳记、人工关账。

时序选型（本项目固定采用「留缺臂」，禁止中途换型）：
  恢复开闩可以先成功，但扳闩期间挂出的漏喂台账不自动算“已补”，
  而是保留为 status='待补' 并显式打上 settlement='未清账' 戳；
  只有人工 /漏喂/关闭 才把它关成 status='已补'、settlement='已清账'。
所有状态变更与恢复同处一个数据库事务，失败即整体回滚，杜绝“半截双待补”。
"""
from __future__ import annotations

from app.services.common import now_iso

MISS_OPEN = "待补"
MISS_CLOSED = "已补"
SETTLE_UNCLEARED = "未清账"
SETTLE_CLEARED = "已清账"


def ensure_miss_columns(conn) -> None:
    """老库幂等补列；新库由 init_schema 直接建好。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(miss_ledgers)").fetchall()}
    if "settlement" not in cols:
        conn.execute(
            "ALTER TABLE miss_ledgers ADD COLUMN settlement TEXT NOT NULL DEFAULT '未清账'"
        )
    if "settled_at" not in cols:
        conn.execute("ALTER TABLE miss_ledgers ADD COLUMN settled_at TEXT")
    if "settled_by_event" not in cols:
        conn.execute("ALTER TABLE miss_ledgers ADD COLUMN settled_by_event INTEGER")
    # 恢回执↔台账 同笔关联表：老库同样幂等补建，保证恢真值旁读可重放。
    conn.execute(
        "CREATE TABLE IF NOT EXISTS recovery_unsettled ("
        " event_id INTEGER NOT NULL,"
        " ledger_id INTEGER NOT NULL,"
        " board_id INTEGER NOT NULL,"
        " PRIMARY KEY(event_id, ledger_id),"
        " FOREIGN KEY(event_id) REFERENCES latch_events(id),"
        " FOREIGN KEY(ledger_id) REFERENCES miss_ledgers(id))"
    )


def open_pending(conn, board_id: int, reason: str, now: str) -> int:
    """扳闩时挂一笔待补漏喂（现役未清账）。"""
    cur = conn.execute(
        "INSERT INTO miss_ledgers(board_id, status, opened_at, detail, settlement) "
        "VALUES (?,?,?,?,?)",
        (board_id, MISS_OPEN, now, f"扳闩触发漏喂缺口：{reason}", SETTLE_UNCLEARED),
    )
    return cur.lastrowid


def list_pending(conn, board_id: int | None = None) -> list[dict]:
    if board_id is None:
        rows = conn.execute(
            "SELECT * FROM miss_ledgers WHERE status=? ORDER BY id",
            (MISS_OPEN,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM miss_ledgers WHERE status=? AND board_id=? ORDER BY id",
            (MISS_OPEN, board_id),
        ).fetchall()
    return [dict(r) for r in rows]


def close_ledger(conn, ledger_id: int, note: str, now: str | None = None) -> dict:
    """人工关账：待补 -> 已补/已清账。

    条件更新 + rowcount 校验消除 TOCTOU：并发双关同一笔时，先到者命中
    status='待补' 改一行成功，后到者 WHERE 不命中（status 已变）rowcount=0，
    抛 ValueError -> 路由层 409，绝不会重复关账或覆盖 closed_at。
    台账不存在抛 LookupError -> 404。
    """
    now = now or now_iso()
    row = conn.execute(
        "SELECT * FROM miss_ledgers WHERE id=?", (ledger_id,)
    ).fetchone()
    if row is None:
        raise LookupError(ledger_id)
    if row["status"] != MISS_OPEN:
        raise ValueError(ledger_id)
    # 先写事件痕拿到其 id，再回填到台账 settled_by_event，
    # 让“台账关账行 ↔ 事件痕”可双向对账（同笔事务，一起提交或一起回滚）。
    ev = conn.execute(
        "INSERT INTO events(kind, ref, detail, at) VALUES (?, ?, ?, ?)",
        ("漏喂关闭", str(ledger_id), f"台账#{ledger_id} 关已补", now),
    )
    event_id = ev.lastrowid
    cur = conn.execute(
        "UPDATE miss_ledgers SET status=?, closed_at=?, settlement=?, settled_at=?, "
        "settled_by_event=?, detail=? WHERE id=? AND status=?",
        (
            MISS_CLOSED,
            now,
            SETTLE_CLEARED,
            now,
            event_id,
            f"{row['detail']} | {note}",
            ledger_id,
            MISS_OPEN,
        ),
    )
    if cur.rowcount != 1:
        # 并发下已被另一事务关掉；事件痕随事务回滚，不留孤证
        raise ValueError(ledger_id)
    return dict(
        conn.execute("SELECT * FROM miss_ledgers WHERE id=?", (ledger_id,)).fetchone()
    )

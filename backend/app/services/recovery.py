"""复位闩恢复服务（留缺臂）。

同笔事务内完成：
  1. 板卡 已扳闩 -> 开闩，世代+1，刷新最后喂狗时刻；
  2. 复位窗 开窗 -> 关窗；
  3. 清点该板现役待补漏喂（status='待补' 即自带“未清账”戳），不假装已补；
  4. 闩事件、事件痕（恢复留缺/恢复）同笔写入。

留缺臂语义：恢复回执可以先绿，但回执必须显式声明仍有未清账；
未清账关闭前，漏喂台账待补格、对读屏待补投影、写口旁读色一律保持待补。
任一步失败（含故障注入 _fail_before_commit）整体回滚，
不会出现“闩已开但账没记”或“半截双待补”。
"""
from __future__ import annotations

from app.services.common import emit, now_iso
from app.services.miss_ledger import list_pending

# 测试用故障注入开关：置 True 后，下一次 recover 会在开闩/关窗之后、
# 提交之前抛错，用于验证同笔事务回滚。生产路径保持 False。
_fail_before_commit = False


def arm_fail_before_commit(flag: bool = True) -> None:
    global _fail_before_commit
    _fail_before_commit = flag


class RecoverSettlementError(RuntimeError):
    """留缺关账阶段注入的故障，触发整笔回滚。"""


def recover_with_settlement(conn, board_id: int, reason: str) -> dict:
    now = now_iso()
    board = conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()
    if board is None:
        raise LookupError(board_id)
    if board["latch_state"] != "已扳闩":
        raise ValueError(board_id)

    new_gen = board["feed_generation"] + 1
    pending_before = list_pending(conn, board_id)

    # 1) 开闩、世代+1。条件更新 + rowcount 校验：并发下若另一个事务已先恢复，
    #    本事务在写锁放行后重算 WHERE 会命中 0 行，立即抛错整笔回滚（409），
    #    杜绝两个恢复都成功、世代连跳两次的半截竞态。
    cur = conn.execute(
        "UPDATE boards SET latch_state='开闩', feed_generation=?, last_feed_at=? "
        "WHERE id=? AND latch_state='已扳闩'",
        (new_gen, now, board_id),
    )
    if cur.rowcount != 1:
        raise ValueError(board_id)
    # 2) 复位窗关窗（同笔）
    conn.execute(
        "UPDATE reset_windows SET status='关窗', closes_at=? "
        "WHERE board_id=? AND status='开窗'",
        (now, board_id),
    )

    # 3) 留缺：待补台账在扳闩时已带 settlement='未清账'，这里不写 status、
    #    不写 closed_at，原样保留——恢复不假装漏喂已清，也不偷复活任何已补账。
    #    仅清点 id 用于回执与事件痕。
    unsettled_ids = [m["id"] for m in pending_before]

    # 故障注入点：模拟“关账/留缺半截失败”，必须把前面的开闩、关窗一起回滚。
    if _fail_before_commit:
        arm_fail_before_commit(False)
        raise RecoverSettlementError("注入故障：留缺阶段提交前失败")

    # 4) 闩事件 + 事件痕（同笔）
    cur = conn.execute(
        "INSERT INTO latch_events(board_id, action, generation, at, detail) "
        "VALUES (?,?,?,?,?)",
        (board_id, "恢复", new_gen, now, reason or "人工恢复"),
    )
    event_id = cur.lastrowid
    # 恢回执挂出的未结台账逐笔落库（同笔事务），供四路同屏重放核对。
    for lid in unsettled_ids:
        conn.execute(
            "INSERT OR IGNORE INTO recovery_unsettled(event_id, ledger_id, board_id) VALUES (?,?,?)",
            (event_id, lid, board_id),
        )
    if unsettled_ids:
        emit(
            conn,
            "恢复留缺",
            f"板#{board_id} 世代→{new_gen}，{len(unsettled_ids)}笔待补漏喂挂未清账："
            f"#{ '、#'.join(str(i) for i in unsettled_ids) }",
            str(event_id),
        )
    else:
        emit(conn, "恢复", f"板#{board_id} 世代→{new_gen}，无待补漏喂", str(event_id))

    board_after = dict(
        conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()
    )
    return {
        "board": board_after,
        "latch_event_id": event_id,
        "generation": new_gen,
        "settlement": "留缺" if unsettled_ids else "无欠账",
        "unsettled_count": len(unsettled_ids),
        "unsettled_ledger_ids": unsettled_ids,
    }

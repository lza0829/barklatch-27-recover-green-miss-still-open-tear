"""恢 × 写口 × 关待补 交错脚本 + 同笔恢成行审计夹具（留缺臂）。

刻意覆盖「半截恢成、待补后又挂回、写口待补色拧花」这三类事故形态：
  1. 恢写口连点：恢复回执返回的同一刻立刻写、连点写、并发写，都不得改账；
  2. 恢 ↔ 关待补对敲：恢复与人工关账交替，最终态四路必须自洽；
  3. 审计翻同笔恢成行：同一笔恢成回执反复重放（翻它），未结口径只能随
     台账真实状态变化，不允许读一次一个样。

运行：pytest tests/test_recmiss_interleave.py -v
也可单独 `python -m tests.test_recmiss_interleave` 走脚本模式。
"""
from __future__ import annotations

import threading


def trip(client, board_id=1):
    return client.post("/api/闩/扳闩", json={"board_id": board_id, "reason": "交错"}).json()


def recover(client, board_id=1):
    return client.post("/api/闩/恢复", json={"board_id": board_id, "reason": "交错恢复"})


def write(client, board_id=1, payload="cfg=x"):
    return client.post("/api/写口/试写", json={"board_id": board_id, "payload": payload})


def close(client, ledger_id):
    return client.post("/api/漏喂/关闭", json={"ledger_id": ledger_id, "note": "已补"})


def side(client, board_id=1):
    return next(s for s in client.get("/api/写口/旁读").json() if s["board_id"] == board_id)


def truth(client):
    return client.get("/api/恢复/旁读").json()


# --- 1. 恢写口连点 -------------------------------------------------------
def test_recover_then_write_double_tap_never_clears_gap(client):
    led = trip(client)["miss_ledger_id"]
    rec = recover(client).json()
    assert rec["宣称冻结"] is True  # 恢成先绿，缺口仍开

    # 回执返回的同一刻连点三次写口（留缺臂下写放行，但账不得被顺带清掉）。
    for i in range(3):
        assert write(client, payload=f"tap={i}").status_code == 200
        assert side(client)["pending_color"] == "待补色"
        assert truth(client)["未清缺口"] == 1

    # 写口记录里不得出现任何“已清/关待补”痕迹。
    attempts = client.get("/api/写口").json()["attempts"]
    assert all("清" not in (a.get("note") or "") for a in attempts)
    assert all(m["id"] == led and m["status"] == "待补" for m in client.get("/api/漏喂").json())


def test_recover_and_write_concurrent(app_ctx):
    c1, c2 = app_ctx["make_client"](), app_ctx["make_client"]()
    led = trip(c1)["miss_ledger_id"]
    barrier = threading.Barrier(2)
    out = {}

    def do_recover():
        barrier.wait()
        out["recover"] = recover(c1).status_code

    def do_write():
        barrier.wait()
        out["write"] = write(c2).status_code

    t1 = threading.Thread(target=do_recover)
    t2 = threading.Thread(target=do_write)
    t1.start(); t2.start(); t1.join(); t2.join()

    # 写可能因复位窗未关而 409，但无论如何账不得被清、不得双待补。
    assert out["write"] in (200, 409, 500)
    rows = [m for m in c1.get("/api/漏喂").json() if m["board_id"] == 1]
    assert [m["id"] for m in rows if m["status"] == "待补"] == [led]
    assert truth(c1)["四路一致"] is True


# --- 2. 恢 ↔ 关待补 对敲 --------------------------------------------------
def test_recover_close_toggle_keeps_fourway_consistent(client):
    for round_no in range(3):
        led = trip(client)["miss_ledger_id"]
        recover(client)
        sr = truth(client)
        assert sr["宣称冻结"] is True, round_no
        assert sr["四路一致"] is True, round_no

        # 未清缺口开着：写口待补色不得熄。
        assert side(client)["pending_color"] == "待补色"

        closed = close(client, led).json()
        assert closed["status"] == "已补"
        sr2 = truth(client)
        assert sr2["宣称冻结"] is False and sr2["四路一致"] is True
        # 关闭后再核投影是否跟上（不是只改文案）。
        snap = client.get("/api/对读").json()
        assert all(m["id"] != led for m in snap["待补漏喂"])
        assert side(client)["pending_color"] == "无欠账"

        if round_no < 2:
            # 下一轮再扳回：新账独立，旧账不得被挂回。
            old = next(m for m in client.get("/api/漏喂").json() if m["id"] == led)
            assert old["status"] == "已补" and old["settlement"] == "已清账"


def test_write_between_recover_and_close_does_not_hard_close(client):
    led = trip(client)["miss_ledger_id"]
    recover(client)
    write(client, payload="between=1")
    assert side(client)["pending_color"] == "待补色"
    close(client, led)
    write(client, payload="between=2")
    assert side(client)["pending_color"] == "无欠账"


# --- 3. 审计翻同笔恢成行 ---------------------------------------------------
def test_audit_same_receipt_row_repeated_reads(client):
    led = trip(client)["miss_ledger_id"]
    rec = recover(client).json()
    event_id = rec["latch_event_id"]

    # 同一笔恢成行翻 5 次：每次都必须给出同一个裁决与同一笔未结。
    first = None
    for _ in range(5):
        sr = client.get("/api/恢复/旁读").json()
        snapshot = (
            sr["回执行"],
            sr["未清缺口"],
            tuple(sr["未清台账"]),
            sr["宣称冻结"],
            sr["四路一致"],
        )
        if first is None:
            first = snapshot
        assert snapshot == first
        rip = client.get("/api/事件/旁读").json()["恢回执行"]
        row = next(r for r in rip if r["id"] == event_id)
        assert row["挂账台账"] == [led] and row["未清缺口"] == 1

    # 关账后再翻：历史回执不回填成“清白”，但未结口径归零。
    close(client, led)
    for _ in range(3):
        rip = client.get("/api/事件/旁读").json()["恢回执行"]
        row = next(r for r in rip if r["id"] == event_id)
        assert row["挂账台账"] == [led]  # 历史仍可重放
        assert row["未清缺口"] == 0 and row["未清台账"] == []
        assert client.get("/api/恢复/旁读").json()["宣称冻结"] is False


def test_audit_same_receipt_row_fixture(app_ctx):
    """夹具：对同一笔恢成行做四路审计，验证“翻同笔恢成行”四路同笔。"""
    c = app_ctx["make_client"]()
    led = trip(c)["miss_ledger_id"]
    recover(c)
    fw = c.get("/api/恢复/旁读").json()["四路"]
    audit = {
        "receipt": fw["恢回执"]["未结"],
        "ledger": fw["待补格"],
        "projection": [i for x in fw["漏喂投影"] for i in x["ledger_ids"]],
        "side": [i for x in fw["未清旁读"] for i in x["ledger_ids"]],
    }
    assert audit == {"receipt": [led], "ledger": [led], "projection": [led], "side": [led]}


if __name__ == "__main__":  # pragma: no cover - 脚本直跑入口
    raise SystemExit("请用 pytest 运行：pytest backend/tests/test_recmiss_interleave.py -v")

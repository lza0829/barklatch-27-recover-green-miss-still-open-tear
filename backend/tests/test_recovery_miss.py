"""恢复 × 漏喂关账（留缺臂）全路径验收。

固定选型：留缺臂——恢复可先成，旧漏喂保留待补并显式挂“未清账”，
未清账关闭前待补格/对读投影/写口旁读色一律保持待补；
恢复与留缺戳记同笔事务，失败整体回滚。
"""
from __future__ import annotations

import threading


def trip(client, board_id: int = 1, reason: str = "超时未喂"):
    r = client.post("/api/闩/扳闩", json={"board_id": board_id, "reason": reason})
    assert r.status_code == 200, r.text
    return r.json()


def recover(client, board_id: int = 1, reason: str = "人工恢复"):
    return client.post("/api/闩/恢复", json={"board_id": board_id, "reason": reason})


def board(client, board_id: int = 1) -> dict:
    return next(b for b in client.get("/api/板卡").json() if b["id"] == board_id)


def pending_ledgers(client, board_id: int = 1) -> list[dict]:
    return [m for m in client.get("/api/漏喂").json() if m["board_id"] == board_id and m["status"] == "待补"]


def side(client, board_id: int = 1) -> dict:
    return next(s for s in client.get("/api/写口/旁读").json() if s["board_id"] == board_id)


# 路径 1：恢成而旧漏喂仍挂未清账（留缺臂主路径）
def test_recover_keeps_miss_pending_with_uncleared_stamp(client):
    led_id = trip(client)["miss_ledger_id"]
    assert led_id

    r = recover(client)
    assert r.status_code == 200, r.text
    rec = r.json()

    # 回执：恢复绿，但显式声明留缺、未清账笔数与台账号
    assert rec["settlement"] == "留缺"
    assert rec["unsettled_count"] == 1
    assert rec["unsettled_ledger_ids"] == [led_id]

    # 板已开闩、世代+1（现役世代）
    b = board(client)
    assert b["latch_state"] == "开闩"
    assert b["feed_generation"] == 2

    # 待补格仍亮：台账仍是“待补/未清账”，没有 closed_at
    led = next(m for m in client.get("/api/漏喂").json() if m["id"] == led_id)
    assert led["status"] == "待补"
    assert led["settlement"] == "未清账"
    assert led["closed_at"] is None

    # 对读屏漏喂投影仍含该笔，板投影 has_unsettled=True
    snap = client.get("/api/对读").json()
    assert any(m["id"] == led_id for m in snap["待补漏喂"])
    bproj = next(x for x in snap["板卡投影"] if x["id"] == 1)
    assert bproj["has_unsettled"] is True and bproj["pending_count"] == 1

    # 写口旁读：闩已开、写可放行，但待补色仍是“待补色”
    s = side(client)
    assert s["latch_state"] == "开闩"
    assert s["pending_count"] == 1
    assert s["pending_color"] == "待补色"

    # 事件痕：留缺行可对
    kinds = [e["kind"] for e in client.get("/api/事件").json()]
    assert "恢复留缺" in kinds


# 路径 2：未清账人工关掉 -> 关已补，三处入口各翻一次
def test_close_ledger_flips_all_three_reads(client):
    led_id = trip(client)["miss_ledger_id"]
    recover(client)

    # 关闭前：三入口都看待补
    assert pending_ledgers(client)
    assert side(client)["pending_color"] == "待补色"
    snap_before = client.get("/api/对读").json()
    assert any(m["id"] == led_id for m in snap_before["待补漏喂"])

    r = client.post("/api/漏喂/关闭", json={"ledger_id": led_id, "note": "已补"})
    assert r.status_code == 200
    closed = r.json()
    assert closed["status"] == "已补"
    assert closed["settlement"] == "已清账"
    assert closed["closed_at"] is not None and closed["settled_at"] is not None
    # 台账回填事件痕 id，且该事件痕确实是关账行（双向对账）
    ev = next(e for e in client.get("/api/事件").json() if e["id"] == closed["settled_by_event"])
    assert ev["kind"] == "漏喂关闭" and str(led_id) in ev["detail"]

    # 关闭后：漏喂台账、对读屏投影、写口旁读色三处都翻
    assert pending_ledgers(client) == []
    assert side(client)["pending_color"] == "无欠账"
    snap_after = client.get("/api/对读").json()
    assert all(m["id"] != led_id for m in snap_after["待补漏喂"])
    bproj = next(x for x in snap_after["板卡投影"] if x["id"] == 1)
    assert bproj["has_unsettled"] is False and bproj["pending_count"] == 0

    # 事件痕关账行
    assert any(e["kind"] == "漏喂关闭" and str(led_id) in e["detail"] for e in client.get("/api/事件").json())

    # 已关台账再关 -> 409，不会被改坏
    again = client.post("/api/漏喂/关闭", json={"ledger_id": led_id})
    assert again.status_code == 409


# 路径 3：半截关账失败 -> 同笔回滚，不出现双待补/闩已开账未记
def test_half_close_failure_rolls_back_recovery(client):
    from app.services.recovery import arm_fail_before_commit

    led_id = trip(client)["miss_ledger_id"]
    gen_before = board(client)["feed_generation"]

    arm_fail_before_commit(True)
    r = recover(client)
    assert r.status_code == 500

    # 整笔回滚：闩仍是已扳闩、世代不动、窗口仍开窗、台账仍待补未被改
    b = board(client)
    assert b["latch_state"] == "已扳闩"
    assert b["feed_generation"] == gen_before
    win = client.get("/api/复位窗?board_id=1").json()[0]
    assert win["status"] == "开窗"
    led = next(m for m in client.get("/api/漏喂").json() if m["id"] == led_id)
    assert led["status"] == "待补" and led["settlement"] == "未清账"

    # 没有“恢复”闩事件残留（事件痕也随事务回滚）
    assert all(e["action"] != "恢复" for e in client.get("/api/闩事件").json())

    # 故障开关已自动复位；之后正常恢复能成功
    ok = recover(client)
    assert ok.status_code == 200
    assert board(client)["latch_state"] == "开闩"
    # 旧账仍是同一笔待补，没有凭空多出第二笔（杜绝半截双待补）
    pend = pending_ledgers(client)
    assert [m["id"] for m in pend] == [led_id]


# 路径 4：恢与喂交错——已扳闩禁喂；恢复后喂狗入新世代，不碰待补账
def test_feed_interleaving_does_not_clear_miss(client):
    led_id = trip(client)["miss_ledger_id"]

    # 扳闩期间喂狗被硬拒
    blocked = client.post("/api/节拍/喂狗", json={"board_id": 1, "source": "人工"})
    assert blocked.status_code == 409

    recover(client)
    fed = client.post("/api/节拍/喂狗", json={"board_id": 1, "source": "人工"})
    assert fed.status_code == 200
    # 新节拍落在恢复后的世代 2
    assert fed.json()["generation"] == 2

    # 喂狗不得假装漏喂已清
    led = next(m for m in client.get("/api/漏喂").json() if m["id"] == led_id)
    assert led["status"] == "待补" and led["settlement"] == "未清账"
    assert side(client)["pending_color"] == "待补色"


# 路径 5：恢后又扳回——新扳闩挂新待补；已清账不得偷复活
def test_retrip_does_not_revive_closed_ledger(client):
    first_led = trip(client)["miss_ledger_id"]
    recover(client)
    # 人工把第一笔关掉
    client.post("/api/漏喂/关闭", json={"ledger_id": first_led})
    assert side(client)["pending_color"] == "无欠账"

    # 再次扳闩：挂第二笔待补
    second_led = trip(client)["miss_ledger_id"]
    assert second_led != first_led

    # 第一笔保持已补/已清账，没有被偷复活
    first = next(m for m in client.get("/api/漏喂").json() if m["id"] == first_led)
    assert first["status"] == "已补" and first["settlement"] == "已清账"

    recover(client)
    pend = pending_ledgers(client)
    assert [m["id"] for m in pend] == [second_led]
    # 现役世代已到 3
    assert board(client)["feed_generation"] == 3


# 路径 6：留缺下写口仍看见待补色，且写放行不改账
def test_write_allowed_but_pending_color_stays(client):
    led_id = trip(client)["miss_ledger_id"]
    # 扳闩且开窗期：禁写
    blocked = client.post("/api/写口/试写", json={"board_id": 1, "payload": "cfg=x"})
    assert blocked.status_code == 409

    recover(client)  # 窗口同笔关闭
    allowed = client.post("/api/写口/试写", json={"board_id": 1, "payload": "cfg=y"})
    assert allowed.status_code == 200
    assert allowed.json()["result"] == "写成"

    # 写成不代表账清：旁读仍是待补色，台账仍待补
    assert side(client)["pending_color"] == "待补色"
    led = next(m for m in client.get("/api/漏喂").json() if m["id"] == led_id)
    assert led["status"] == "待补"


# 路径 7a：并发双恢复——条件更新只放一个成，世代只跳一次，无半截
def test_concurrent_double_recover_serialized(app_ctx):
    c1 = app_ctx["make_client"]()
    c2 = app_ctx["make_client"]()
    trip(c1)
    gen_before = board(c1)["feed_generation"]
    barrier = threading.Barrier(2)
    codes = {}

    def run(name, c):
        barrier.wait()
        codes[name] = recover(c).status_code

    t1 = threading.Thread(target=run, args=("a", c1))
    t2 = threading.Thread(target=run, args=("b", c2))
    t1.start(); t2.start(); t1.join(); t2.join()

    # 恰好一个成功，另一个被条件更新挡住（409）或锁竞争（500），但绝不会两个都成
    assert sorted(codes.values()) in ([200, 409], [200, 500]), codes
    assert list(codes.values()).count(200) == 1

    # 强不变量：世代只 +1 一次，恢复闩事件只有一条，板确定开闩，无脏态
    assert board(c1)["feed_generation"] == gen_before + 1
    assert board(c1)["latch_state"] == "开闩"
    recover_events = [e for e in c1.get("/api/闩事件").json() if e["action"] == "恢复"]
    assert len(recover_events) == 1
    # 待补仍是原来那一笔，没有被并发改成双待补或被清掉
    pend = pending_ledgers(c1)
    assert len(pend) == 1 and pend[0]["settlement"] == "未清账"


# 路径 7b：并发双扳闩——条件抢占只放一个成，只开一个窗口、一笔待补
def test_concurrent_double_trip_single_ledger(app_ctx):
    c1 = app_ctx["make_client"]()
    c2 = app_ctx["make_client"]()
    barrier = threading.Barrier(2)
    codes = {}

    def run(name, c):
        barrier.wait()
        codes[name] = c.post(
            "/api/闩/扳闩", json={"board_id": 1, "reason": "超时未喂"}
        ).status_code

    t1 = threading.Thread(target=run, args=("a", c1))
    t2 = threading.Thread(target=run, args=("b", c2))
    t1.start(); t2.start(); t1.join(); t2.join()

    assert sorted(codes.values()) in ([200, 409], [200, 500]), codes
    assert list(codes.values()).count(200) == 1

    # 强不变量：只挂一笔待补、只开一个复位窗，板确定已扳闩
    assert board(c1)["latch_state"] == "已扳闩"
    pend = pending_ledgers(c1)
    assert len(pend) == 1 and pend[0]["status"] == "待补"
    wins = c1.get("/api/复位窗?board_id=1").json()
    assert len(wins) == 1 and wins[0]["status"] == "开窗"
    trips = [e for e in c1.get("/api/闩事件").json() if e["action"] == "扳闩"]
    assert len(trips) == 1


# 路径 7c：并发双关同一笔——只一个关成，状态唯一，不重复关账
def test_concurrent_double_close_serialized(app_ctx):
    c1 = app_ctx["make_client"]()
    c2 = app_ctx["make_client"]()
    led_id = trip(c1)["miss_ledger_id"]
    recover(c1)
    barrier = threading.Barrier(2)
    codes = {}

    def run(name, c):
        barrier.wait()
        codes[name] = c.post("/api/漏喂/关闭", json={"ledger_id": led_id}).status_code

    t1 = threading.Thread(target=run, args=("a", c1))
    t2 = threading.Thread(target=run, args=("b", c2))
    t1.start(); t2.start(); t1.join(); t2.join()

    assert sorted(codes.values()) in ([200, 409], [200, 500]), codes
    led = next(m for m in c1.get("/api/漏喂").json() if m["id"] == led_id)
    assert led["status"] == "已补" and led["settlement"] == "已清账"
    assert side(c1)["pending_color"] == "无欠账"


# 路径 7d：恢复与关账并发（留缺臂下二者作用于不同行，正交）——终态自洽无半截
def test_concurrent_recover_and_close_orthogonal(app_ctx):
    c1 = app_ctx["make_client"]()
    c2 = app_ctx["make_client"]()
    led_id = trip(c1)["miss_ledger_id"]
    barrier = threading.Barrier(2)
    out = {}

    def do_recover():
        barrier.wait()
        out["recover"] = recover(c1).status_code

    def do_close():
        barrier.wait()
        out["close"] = c2.post("/api/漏喂/关闭", json={"ledger_id": led_id}).status_code

    t1 = threading.Thread(target=do_recover)
    t2 = threading.Thread(target=do_close)
    t1.start(); t2.start(); t1.join(); t2.join()

    # 两笔写不同的行，可同时成立；即便撞锁也都是明确裁决，无 5xx 以外的脏态
    assert out["recover"] in (200, 409, 500)
    assert out["close"] in (200, 409, 500)

    b = board(c1)
    led = next(m for m in c1.get("/api/漏喂").json() if m["id"] == led_id)
    if out["close"] == 200:
        # 关账成：账确定已清；恢复无论先后都不能把它改回待补
        assert led["status"] == "已补" and led["settlement"] == "已清账"
        assert side(c1)["pending_color"] == "无欠账"
    else:
        # 关账被锁挡：账留缺待补
        assert led["status"] == "待补" and led["settlement"] == "未清账"
        assert side(c1)["pending_color"] == "待补色"
    # 板闩态始终唯一确定，不存在半开半扳
    assert b["latch_state"] in ("开闩", "已扳闩")


# 路径 8：恢复后又扳回，再读待补——旧已清不复活、新待补独立可核
def test_recover_retrip_reread_pending(client):
    first = trip(client)["miss_ledger_id"]
    recover(client)
    client.post("/api/漏喂/关闭", json={"ledger_id": first})
    second = trip(client)["miss_ledger_id"]
    recover(client)

    snap = client.get("/api/对读").json()
    pending_ids = {m["id"] for m in snap["待补漏喂"]}
    assert pending_ids == {second}
    closed_rows = [m for m in client.get("/api/漏喂").json() if m["id"] == first]
    assert closed_rows[0]["status"] == "已补"


# 无待补时恢复：回执 settlement=无欠账
def test_recover_without_pending(client):
    # 关掉自动挂账后再扳闩：无漏喂台账
    client.post("/api/板规", json={"key": "miss_auto_open", "value": "0"})
    trip_out = trip(client)
    assert trip_out["miss_ledger_id"] is None
    r = recover(client)
    assert r.status_code == 200
    body = r.json()
    assert body["settlement"] == "无欠账"
    assert body["unsettled_count"] == 0 and body["unsettled_ledger_ids"] == []
    assert side(client)["pending_color"] == "无欠账"

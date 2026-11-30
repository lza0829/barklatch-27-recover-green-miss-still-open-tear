"""对真实 uvicorn 进程的端到端冒烟（独立临时库，不碰 /workspace/data）。

验收顺序：
  1. 恢复回执与待补格是否“同跳不同色”——回执绿、待补仍亮；
  2. 未清账戳与对读屏漏喂投影；
  3. 写口旁读待补色；关账后三处入口各翻一次；再扳回不复活已清账。
"""
from __future__ import annotations

import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:12399"
c = httpx.Client(base_url=BASE, timeout=30)
ok = 0


def side_of_bid(cli, bid):
    return next(s for s in cli.get("/api/写口/旁读").json() if s["board_id"] == bid)


def check(name, cond, extra=""):
    global ok
    assert cond, f"FAIL {name} {extra}"
    ok += 1
    print(f"  ok - {name}")


# 选一块干净板：新登记一块，避免与种子数据耦合
b = c.post("/api/板卡", json={"name": "冒烟板", "timeout_sec": 8, "note": "smoke"}).json()
bid = b["id"]
print(f"使用新板 #{bid}")

# 扳闩：挂待补
trip = c.post("/api/闩/扳闩", json={"board_id": bid, "reason": "冒烟超时"}).json()
led = trip["miss_ledger_id"]
check("扳闩挂出一笔待补台账号", isinstance(led, int))

# --- 验收第 1 步：恢复回执 vs 待补格 ---
rec = c.post("/api/闩/恢复", json={"board_id": bid, "reason": "冒烟恢复"}).json()
check("恢复回执=留缺", rec["settlement"] == "留缺", rec["settlement"])
check("回执带未清账笔数=1", rec["unsettled_count"] == 1)
check("回执带未清账台账号", rec["unsettled_ledger_ids"] == [led])
check("回执显示开闩、世代+1", rec["board"]["latch_state"] == "开闩" and rec["generation"] == 2)

ledger = next(m for m in c.get("/api/漏喂").json() if m["id"] == led)
check("回执已绿但待补格仍亮(status=待补)", ledger["status"] == "待补")
check("待补格未清账戳=未清账", ledger["settlement"] == "未清账")
check("待补格无关闭时间(未假装关账)", ledger["closed_at"] is None)

# --- 验收第 2 步：未清账戳 + 对读屏投影 ---
snap = c.get("/api/对读").json()
bproj = next(x for x in snap["板卡投影"] if x["id"] == bid)
check("对读板投影 has_unsettled=True", bproj["has_unsettled"] is True)
check("对读板投影 pending_count=1", bproj["pending_count"] == 1)
check("对读待补漏喂投影含该笔", any(m["id"] == led for m in snap["待补漏喂"]))
one = c.get(f"/api/对读/板/{bid}").json()
check("单板对读 有待补=True", one["有待补"] is True and one["未清账数"] == 1)

# --- 验收第 3 步：写口旁读待补色，留缺下仍亮 ---
side = next(s for s in c.get("/api/写口/旁读").json() if s["board_id"] == bid)
check("写口旁读 待补色", side["pending_color"] == "待补色" and side["pending_count"] == 1)
w = c.post("/api/写口/试写", json={"board_id": bid, "payload": "smoke=1"})
check("留缺下开闩写放行", w.status_code == 200 and w.json()["result"] == "写成")
side2 = next(s for s in c.get("/api/写口/旁读").json() if s["board_id"] == bid)
check("写成后待补色不消失(不假装已清)", side2["pending_color"] == "待补色")

# 喂狗也不清账
c.post("/api/节拍/喂狗", json={"board_id": bid, "source": "冒烟"})
check("喂狗后台账仍待补", next(m for m in c.get("/api/漏喂").json() if m["id"] == led)["status"] == "待补")

# --- 关账：三入口各翻一次 ---
closed = c.post("/api/漏喂/关闭", json={"ledger_id": led, "note": "已补"}).json()
check("关账后 status=已补", closed["status"] == "已补")
check("关账后 settlement=已清账", closed["settlement"] == "已清账" and closed["settled_at"])
check("漏喂台账入口待补清空", not [m for m in c.get("/api/漏喂").json() if m["id"] == led and m["status"] == "待补"])
snap2 = c.get("/api/对读").json()
bp2 = next(x for x in snap2["板卡投影"] if x["id"] == bid)
check("对读投影翻为无欠账", bp2["has_unsettled"] is False and not any(m["id"] == led for m in snap2["待补漏喂"]))
side3 = next(s for s in c.get("/api/写口/旁读").json() if s["board_id"] == bid)
check("写口旁读翻为无欠账", side3["pending_color"] == "无欠账")

# 已关再关 -> 409
check("重复关账被拒409", c.post("/api/漏喂/关闭", json={"ledger_id": led}).status_code == 409)

# --- 再扳回：新待补独立，旧已清不复活 ---
trip2 = c.post("/api/闩/扳闩", json={"board_id": bid, "reason": "二次冒烟"}).json()
led2 = trip2["miss_ledger_id"]
check("二次扳闩挂新台账号(不同于旧账)", led2 != led)
c.post("/api/闩/恢复", json={"board_id": bid, "reason": "二次恢复"})
old = next(m for m in c.get("/api/漏喂").json() if m["id"] == led)
check("旧已清账未被偷复活", old["status"] == "已补" and old["settlement"] == "已清账")
pend = [m for m in c.get("/api/漏喂").json() if m["board_id"] == bid and m["status"] == "待补"]
check("现役待补只剩新账", [m["id"] for m in pend] == [led2])

# 事件痕关账行/留缺行可对
kinds = {e["kind"] for e in c.get("/api/事件").json()}
check("事件痕含 恢复留缺 与 漏喂关闭", {"恢复留缺", "漏喂关闭"} <= kinds)

# --- 恢成假绿收口：恢成绿必须由四路重放，缺口开着不许报成功 ---
# 换一块全新板，避免与上面仍挂 led2 的旧缺口混账（四路按板/按笔可核）。
b3 = c.post("/api/板卡", json={"name": "假绿冒烟板", "timeout_sec": 8, "note": "smoke"}).json()
bid3 = b3["id"]
trip3 = c.post("/api/闩/扳闩", json={"board_id": bid3, "reason": "假绿冒烟"}).json()
led3 = trip3["miss_ledger_id"]
rec3 = c.post("/api/闩/恢复", json={"board_id": bid3, "reason": "假绿恢复"}).json()
check("恢成先绿但缺口未结 -> 宣称冻结", rec3["宣称冻结"] is True and rec3["成功"] is False)
check("恢回执未清缺口=1 且同笔台账", rec3["未清缺口"] == 1 and rec3["未清台账"] == [led3])
check("恢回执四路一致", rec3["四路一致"] is True)
# 四路按板可核：本板(bid3)投影/旁读必须正好是这一笔，回执未结包含于待补格。
fw3 = rec3["四路"]
proj3 = [i for x in fw3["漏喂投影"] if x["board_id"] == bid3 for i in x["ledger_ids"]]
side3 = [i for x in fw3["未清旁读"] if x["board_id"] == bid3 for i in x["ledger_ids"]]
check("四路按板同笔（回执⊆待补格，投影=旁读=本笔）",
      rec3["四路"]["恢回执"]["未结"] == [led3] and led3 in fw3["待补格"]
      and proj3 == side3 == [led3])
sr = c.get("/api/恢复/旁读").json()
# 该入口是全局裁决：多块板各挂着未结账，未清缺口应为全局合计、且本板缺口含 led3。
check("独立恢成真值旁读同裁决", sr["宣称冻结"] is True and sr["未清缺口"] == 1
      and sr["四路一致"] is True and led3 in sr["按板"].get(str(bid3), []))
gen = next(x for x in c.get("/api/节拍/现役世代旁读").json() if x["board_id"] == bid3)
check("现役世代旁读 待补仍亮时不装干净", gen["干净"] is False and gen["pending_color"] == "待补色")
one3 = c.get(f"/api/对读/板/{bid3}").json()
check("单板对读 待补色跟真值", one3["待补色"] == "待补色")

# 写口连点：账不得被顺带清掉
for i in range(3):
    c.post("/api/写口/试写", json={"board_id": bid3, "payload": f"tap={i}"})
check("写口连点后仍待补", next(m for m in c.get("/api/漏喂").json() if m["id"] == led3)["status"] == "待补")

# 关掉这笔试装：恢成宣称解冻、四路翻干净、写口待补色熄
c.post("/api/漏喂/关闭", json={"ledger_id": led3, "note": "假绿已补"})
sr2 = c.get("/api/恢复/旁读").json()
check("缺口关闭后恢成解冻可核", sr2["宣称冻结"] is False and sr2["未清缺口"] == 0
      and not sr2["按板"].get(str(bid3)))
check("缺口关闭后写口待补色熄", side_of_bid(c, bid3)["pending_color"] == "无欠账")
check("对读不再 500 且投影跟上", c.get("/api/对读").status_code == 200 and
      not any(m["id"] == led3 for m in c.get("/api/对读").json()["待补漏喂"]))
rip = next(r for r in c.get("/api/事件/旁读").json()["恢回执行"] if r["id"] == rec3["latch_event_id"])
check("审计翻同笔恢成行：历史挂账仍可重放、未结归零",
      rip["挂账台账"] == [led3] and rip["未清缺口"] == 0 and rip["四路可核"] is True)

print(f"\n冒烟全部通过：{ok} 条断言")

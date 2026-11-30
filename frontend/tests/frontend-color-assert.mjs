#!/usr/bin/env node
/**
 * 留缺写口色 + 待补格 断言脚本（不依赖浏览器，针对构建后 JSX 源做结构断言）。
 *
 * 留缺臂硬性不变量：
 *   1. 写口旁读待补色由后端 pending_color 驱动，data-pending 在有现役待补时为 "1"；
 *   2. 漏喂台账待补格在 status==='待补' 时挂 tripped（亮），关账后翻 open（灭）；
 *   3. 对读屏板投影 has_unsettled 驱动同一待补色，三入口同口径；
 *   4. 不允许只改文案——颜色 class 与 data-pending 必须绑定真实状态字段。
 *
 * 运行：node tests/frontend-color-assert.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const read = (p) => readFileSync(join(root, p), "utf8");

let failures = 0;
function check(name, cond) {
  if (cond) {
    console.log(`  ok - ${name}`);
  } else {
    failures += 1;
    console.error(`  FAIL - ${name}`);
  }
}

const writes = read("pages/Writes.jsx");
const miss = read("pages/Miss.jsx");
const align = read("pages/Align.jsx");
const latch = read("pages/Latch.jsx");
const rules = read("pages/Rules.jsx");
const api = read("api.js");

console.log("写口旁读待补色（Writes.jsx）");
check("调用 /写口/旁读 (api.writeSideRead)", writes.includes("api.writeSideRead()"));
check("待补色 tag 绑定 pending_color === 待补色", writes.includes('s.pending_color === "待补色"'));
check("待补色节点带 data-testid pending-color-*", /data-testid=\{`pending-color-\$\{s\.board_id\}`\}/.test(writes));
check("data-pending 由待补色真值驱动", /data-pending=\{s\.pending_color === "待补色" \? "1" : "0"\}/.test(writes));
check("待补计数节点存在", /data-testid=\{`pending-count-\$\{s\.board_id\}`\}/.test(writes));
check("写口未把漏喂当已清（无 closeMiss 调用）", !writes.includes("closeMiss"));

console.log("漏喂台账待补格（Miss.jsx）");
check("待补格 class 由 status===待补 驱动", miss.includes('r.status === "待补"'));
check("待补格 data-pending 绑定 isPending", /data-pending=\{isPending \? "1" : "0"\}/.test(miss));
check("未清账戳列渲染 settlement", miss.includes("r.settlement"));
check("关账按钮仅待补时出现", miss.includes("isPending &&"));
check("关账走 api.closeMiss 而非改本地文案", miss.includes("api.closeMiss("));

console.log("对读屏投影（Align.jsx）");
check("板投影待补色由 has_unsettled 驱动", align.includes("b.has_unsettled"));
check("板投影 data-pending 绑定 has_unsettled", /data-pending=\{b\.has_unsettled \? "1" : "0"\}/.test(align));
check("待补漏喂行带未清账戳", align.includes("align-miss-settlement"));

console.log("恢复回执（Latch.jsx）");
check("恢复分支读取 settlement==='留缺'", latch.includes('r.settlement === "留缺"'));
check("回执展示未清账笔数", latch.includes("r.unsettled_count"));
check("回执展示未清账台账号", latch.includes("r.unsettled_ledger_ids"));
check("回执缺口未结时退回恢成(宣称冻结)", latch.includes("r.宣称冻结") && latch.includes("恢成退回"));
check("闩页读取恢成真值旁读 api.recoverySideRead", latch.includes("api.recoverySideRead()"));
check("闩页宣称节点 data-frozen 由宣称冻结驱动", /data-frozen=\{truth\?\.宣称冻结 \? "1" : "0"\}/.test(latch));

console.log("恢成假绿收口（全仓）");
check("api.js 不再有 surface_ok 涂绿", !api.includes("surface_ok"));
check("api.js 不再有 paintClient 假绿出口", !api.includes("paintClient"));
check("api.js 暴露恢成真值旁读", api.includes("recoverySideRead") && api.includes("eventSideRead") && api.includes("generationSideRead"));
check("四页不再内联 panelRead_rm27 涂绿", ![writes, miss, align, latch].some((x) => x.includes("panelRead_rm27")));
check("对读屏四路同屏渲染恢回执/待补格/投影/未清旁读", ["fourway-receipt", "fourway-ledger", "fourway-projection", "fourway-side"].every((t) => align.includes(t)));
check("对读屏恢成宣称 data-frozen 绑定宣称冻结", /data-frozen=\{frozen \? "1" : "0"\}/.test(align));
check("对读屏 clear 缺口数由真值旁读给", align.includes("恢复旁读") && align.includes("recover-gap-count"));
check("事件旁读恢成行同屏露出未清缺口", rules.includes("event-gap-") && rules.includes("未清缺口"));

if (failures) {
  console.error(`\n${failures} 条断言失败`);
  process.exit(1);
}
console.log("\n全部留缺色/待补格断言通过");

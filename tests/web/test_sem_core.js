// node tests/web/test_sem_core.js — browser core vs Python reference (expected.json from make_expected.py)
const fs = require("fs"), path = require("path"), assert = require("assert");
const C = require("../../web/js/sem_core.js");
const E = JSON.parse(fs.readFileSync(path.join(__dirname, "expected.json"), "utf8"));
let n = 0; const ok = () => { n++; };
// 1. syntax builder: Sahya model identical to Python build_msem
const SE = ["SE1", "SE2", "SE3", "SE4r"], CC = ["CC1", "CC2", "CC3r", "CC4"];
const spec = {
  within: { factors: [{ name: "SEw", items: SE }, { name: "CCw", items: CC }], regressions: [["Target", ["SEw"]]], covariances: [["SEw", "CCw"]] },
  between: { factors: [{ name: "SEb", items: SE }, { name: "CCb", items: CC }], regressions: [["Target", ["SEb", "CCb"]], ["CCb", ["Coaching"]]], zero_residuals: SE.concat(CC) },
  contextual: [["Target", "SEw", "Target", "SEb"]], indirect: [["2", "Coaching", "CCb", "Target"]], equal_loadings: [["SEw", "SEb"], ["CCw", "CCb"]]
};
assert.strictEqual(C.buildMSEM(spec), E.sahya_model); ok();
assert.throws(() => C.buildMSEM({ within: { factors: [{ name: "A", items: ["a", "b", "c"] }] }, between: { factors: [{ name: "B", items: ["a", "c", "b"] }] }, equal_loadings: [["A", "B"]] })); ok();
// 2. validator: same problems (same messages) as Python for every case
for (const [k, [m, obs, two]] of Object.entries(E.cases)) {
  const js = C.validateSyntax(m, obs, two);
  assert.deepStrictEqual(js, E.valid[k], "validator case " + k); ok();
}
// 3. data: parse CSVs, merge, derive Sahya variables; ICC(1) equals pandas
const D = path.join(__dirname, "../../tests/fixtures/validation");   // validation data (Sahya)
const DK = path.join(__dirname, "../../sample_data");                // the example case (Konkan Fresh)
const p1 = C.parseDelimited(fs.readFileSync(path.join(D, "sahya_rm_survey.csv"), "utf8")); const t1 = C.tableFromRows(p1.header, p1.rows);
const p2 = C.parseDelimited(fs.readFileSync(path.join(D, "sahya_branch_records.csv"), "utf8")); const t2 = C.tableFromRows(p2.header, p2.rows);
const mg = C.mergeLevel2(t1, t2, "Branch_ID"); const t = mg.table;
assert.strictEqual(mg.unmatched, 0); assert.strictEqual(t.n, E.sahya_n); ok();
t.cols.SE4r = t.cols.SE4.map(v => v === null ? null : 8 - v); t.cols.CC3r = t.cols.CC3.map(v => v === null ? null : 6 - v);
t.cols.Coaching = t.cols.Manager_Style.map(v => v === null ? null : (v === "Coaching" ? 1 : 0));
t.cols.Target = t.cols.Target_Achievement.map(v => v === null ? null : v / 10);
for (const [c, s] of Object.entries(E.sahya_sum)) { const js = t.cols[c].reduce((a, b) => a + (b || 0), 0); assert(Math.abs(js - s) < 1e-6 * Math.max(1, Math.abs(s)), c); ok(); }
for (const [v, r] of Object.entries(E.icc)) { assert(Math.abs(C.icc1(t.cols[v], t.cols.Branch_ID) - r) < 1e-9, "icc " + v); ok(); }
assert.strictEqual(C.variesWithin(t.cols.Market_Potential, t.cols.Branch_ID), false);
assert.strictEqual(C.variesWithin(t.cols.SE1, t.cols.Branch_ID), true); ok();
// 4. CSV edge cases: semicolon + decimal comma, quotes, missing, round trip, non-unique Level-2 key
const q = C.parseDelimited('a;b;c\n"1,5";x;"he said ""hi"""\n2,0;;3\n'); assert.strictEqual(q.delim, ";");
const tq = C.tableFromRows(q.header, q.rows, true);
assert.deepStrictEqual(tq.cols.a, [1.5, 2]); assert.deepStrictEqual(tq.cols.b, ["x", null]); assert.strictEqual(tq.types.c, "text"); ok();
const back = C.parseDelimited(C.toCSV(t)); assert.strictEqual(back.rows.length, t.n); ok();
assert.throws(() => C.mergeLevel2(t1, C.tableFromRows(["Branch_ID", "z"], [["BR001", "1"], ["BR001", "2"]]), "Branch_ID")); ok();
// 5. formatting and fit judgements
assert.strictEqual(C.fmtP(0.0004), "< .001"); assert.strictEqual(C.fmtP(0.0456), ".046");
assert.strictEqual(C.fmtR(0.5623), ".562"); assert.strictEqual(C.judge("cfi", 0.93), "acceptable"); assert.strictEqual(C.judge("srmr_between", 0.1), "acceptable"); ok();
// 6. Konkan Fresh: moderated two-level mediation identical to Python (syntax, descriptions, preparation, numbers)
const SC = ["SC1", "SC2", "SC3", "SC4"], PS = ["PS1", "PS2", "PS3r", "PS4"], COB = ["COB1", "COB2", "COB3", "COB4"];
const ks = {
  within: { factors: [{ name: "SCw", items: SC }, { name: "PSw", items: PS }, { name: "COBw", items: COB }], regressions: [["COBw", ["SCw", "PSw"]]], covariances: [["SCw", "PSw"]] },
  between: { factors: [{ name: "SCb", items: SC }, { name: "PSb", items: PS }, { name: "COBb", items: COB }], regressions: [["SCb", ["SL_c", "WL_c", "SLxWL"]], ["PSb", ["SL_c", "WL_c", "SLxWL"]], ["COBb", ["SCb", "PSb", "SL_c"]]],
    covariances: [["SCb", "PSb"]], zero_residuals: SC.concat(PS, COB) },
  indirect: [["2", "SL_c", "SCb", "COBb"], ["2", "SL_c", "PSb", "COBb"]], equal_loadings: [["SCw", "SCb"], ["PSw", "PSb"], ["COBw", "COBb"]],
  moderated: [["2", "SL_c", "SLxWL", "SCb", "COBb", [-4.2713, 4.2713]], ["2", "SL_c", "SLxWL", "PSb", "COBb", [-4.2713, 4.2713]]]
};
assert.strictEqual(C.buildMSEM(ks), E.konkan_model); ok();
assert.deepStrictEqual(C.definedDescriptions(ks), E.konkan_desc); ok();
for (const [k, v] of Object.entries(E.fmt_num)) { assert.strictEqual(C.fmtNum(Number(k)), v, "fmtNum " + k); ok(); }
const k1 = C.parseDelimited(fs.readFileSync(path.join(DK, "konkan_associates.csv"), "utf8")), k2 = C.parseDelimited(fs.readFileSync(path.join(DK, "konkan_stores.csv"), "utf8"));
const km = C.mergeLevel2(C.tableFromRows(k1.header, k1.rows), C.tableFromRows(k2.header, k2.rows), "Store_ID"); assert.strictEqual(km.unmatched, 0); ok();
const kt = km.table, g2 = kt.cols.Store_ID;
const sdW = (() => { const v = C.clusterValues(kt.cols.Workload_Pressure, g2); const m = v.reduce((a, b) => a + b, 0) / v.length; return Math.sqrt(v.reduce((a, b) => a + (b - m) ** 2, 0) / (v.length - 1)); })();
assert(Math.abs(sdW - E.konkan_wl_sd) < 1e-9); ok();
const slc = C.clusterLevelMean(kt.cols.Service_Leadership, g2), wlc = C.clusterLevelMean(kt.cols.Workload_Pressure, g2);
const der = { PS3r: kt.cols.PS3.map(v => v === null ? null : 8 - v), SL_c: kt.cols.Service_Leadership.map(v => v - slc.mean), WL_c: kt.cols.Workload_Pressure.map(v => v - wlc.mean) };
der.SLxWL = der.SL_c.map((v, i) => v * der.WL_c[i]);
for (const [c, s] of Object.entries(E.konkan_sum)) { const js = der[c].reduce((a, b) => a + (b || 0), 0); assert(Math.abs(js - s) < 1e-6 * Math.max(1, Math.abs(s)), c + " " + js + " " + s); ok(); }
assert.deepStrictEqual(C.validateSyntax(E.konkan_model, E.cases.konkan[1], true), []); ok();
assert.strictEqual(C.buildMSEM(C.measurementSpec(ks)), E.konkan_measurement_model); ok();
assert.deepStrictEqual(C.screenSpec(ks, E.cases.konkan[1]), E.konkan_screen); ok();
const REFR = JSON.parse(fs.readFileSync(path.join(__dirname, "../../docs/benchmarks/konkan_reference_result.json"), "utf8"));
assert.deepStrictEqual(C.screeningChecks(REFR), E.konkan_checks); ok();
console.log(`sem_core: ${n} checks passed`);

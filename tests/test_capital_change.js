/* 🧪 radar_core.js 자본금 변경·초기화 단위 테스트 (Node · 의존성 0)
   실행: node tests/test_capital_change.js
   검증:
   1) 증액(1,000만 → 3,000만): 현금 +2,000만 · 포지션 보존 · 수익률 왜곡 0
   2) 안전 감액(1,000만 → 800만, 현금 충분): 현금 -200만 · 포지션 보존 · 수익률 왜곡 0
   3) 현금 부족 감액(1,000만 → 100만, 보유 562만/현금 438만): ok:false 차단 · capital/cash/netPnlPct 완전 무변경
   4) 초기화·새로 시작(resetLedgerWithCapital(1000000)): capital 1,000,000 · cash 1,000,000 · netPnlPct 0.00% · 포지션 0
   5) reset_at 가드 · 설정 유지 · normalizeLedger 후 reset_at 보존
*/
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const corePath = path.join(__dirname, '..', 'radar_core.js');
const sandbox = {
  console, Math, Date, JSON, Number, String, Array, Object, Boolean, Error,
  isNaN, isFinite, parseInt, parseFloat, encodeURIComponent, unescape
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(corePath, 'utf8'), sandbox, { filename: 'radar_core.js' });
const C = sandbox.DJR_CORE;
if (!C) throw new Error('DJR_CORE 를 불러오지 못했습니다');

let pass = 0, fail = 0;
function ok(cond, name, detail) {
  if (cond) { pass++; console.log('  ✅ ' + name); }
  else { fail++; console.log('  ❌ ' + name + (detail != null ? (' — ' + detail) : '')); }
}
function eq(a, b, name) { ok(a === b, name, 'got ' + JSON.stringify(a) + ' · expected ' + JSON.stringify(b)); }
function near(a, b, eps, name) { ok(Math.abs(Number(a) - Number(b)) <= eps, name, 'got ' + a + ' · expected ' + b); }

/* 1,000만 원 원장 + 보유 562만 / 현금 438만 (평가손익 0 → 수익률 0.00%) */
function scenarioLedger() {
  const s = C.clone(C.DEFAULT_SETTINGS);
  s.capital_krw = 10000000; s.candidate_count = 6; s.order_mode = 'equal';
  const led = C.freshLedger(s);
  led.cash_krw = 4380000;
  led.positions = [
    { code: '005930', name: 'A', market: 'KR', qty: 100, entryPx: 30000, lastPx: 30000, entryRound: 1 },
    { code: '000660', name: 'B', market: 'KR', qty: 200, entryPx: 13100, lastPx: 13100, entryRound: 2 }
  ];
  led.total_runs = 3;
  C.refreshPortfolio(led, 1400);
  return led;
}

console.log('\n[0] 시나리오 기준값');
let base = scenarioLedger();
eq(base.capital_krw, 10000000, '기준 capital_krw = 10,000,000');
eq(base.cash_krw, 4380000, '기준 cash_krw = 4,380,000');
eq(base.portfolio.investedKrw, 5620000, '기준 investedKrw = 5,620,000');
eq(base.portfolio.netPnlPct, 0, '기준 netPnlPct = 0.00%');

console.log('\n[1] 증액 1,000만 → 3,000만');
let led1 = scenarioLedger();
let r1 = C.applyCapitalChange(led1, 30000000);
ok(r1.ok === true, 'ok:true');
eq(r1.diff, 20000000, 'diff = +20,000,000');
eq(led1.capital_krw, 30000000, 'capital_krw = 30,000,000');
eq(led1.cash_krw, 24380000, 'cash_krw = 24,380,000 (+2,000만)');
eq(led1.positions.length, 2, '포지션 2건 보존');
eq(led1.total_runs, 3, '누적 3회 보존');
eq(led1.portfolio.netPnlPct, 0, 'netPnlPct 0.00% (수익률 왜곡 0)');
eq(led1.portfolio.investedKrw, 5620000, 'investedKrw 5,620,000 보존');

console.log('\n[2] 안전 감액 1,000만 → 800만 (현금 충분)');
let led2 = scenarioLedger();
let r2 = C.applyCapitalChange(led2, 8000000);
ok(r2.ok === true, 'ok:true');
eq(r2.diff, -2000000, 'diff = -2,000,000');
eq(led2.capital_krw, 8000000, 'capital_krw = 8,000,000');
eq(led2.cash_krw, 2380000, 'cash_krw = 2,380,000 (-200만)');
eq(led2.positions.length, 2, '포지션 2건 보존');
eq(led2.portfolio.netPnlPct, 0, 'netPnlPct 0.00% (수익률 왜곡 0)');
eq(led2.portfolio.investedKrw, 5620000, 'investedKrw 5,620,000 보존');

console.log('\n[3] 현금 부족 감액 1,000만 → 100만 (보유 562만 / 현금 438만)');
let led3 = scenarioLedger();
const before3 = {
  capital: led3.capital_krw, cash: led3.cash_krw,
  netPnlPct: led3.portfolio.netPnlPct, netPnlKrw: led3.portfolio.netPnlKrw,
  equity: led3.portfolio.equityKrw, invested: led3.portfolio.investedKrw,
  pos: led3.positions.length, hist: (led3.capital_history || []).length
};
let r3 = C.applyCapitalChange(led3, 1000000);
ok(r3.ok === false, 'ok:false (거부)');
eq(r3.reason, 'insufficient_cash', "reason = 'insufficient_cash'");
eq(r3.minCapital, 5620000, 'minCapital = 5,620,000 (최소 감액 가능 자본금)');
eq(r3.investedKrw, 5620000, 'investedKrw = 5,620,000');
eq(r3.cashKrw, 4380000, 'cashKrw = 4,380,000');
eq(led3.capital_krw, before3.capital, 'capital_krw 완전 무변경 (10,000,000)');
eq(led3.cash_krw, before3.cash, 'cash_krw 완전 무변경 (4,380,000)');
eq(led3.portfolio.netPnlPct, before3.netPnlPct, 'netPnlPct 완전 무변경 (0.00% — 가짜 +462% 없음)');
eq(led3.portfolio.netPnlKrw, before3.netPnlKrw, 'netPnlKrw 완전 무변경 (0원)');
eq(led3.portfolio.equityKrw, before3.equity, 'equityKrw 완전 무변경 (10,000,000)');
eq(led3.portfolio.investedKrw, before3.invested, 'investedKrw 완전 무변경 (5,620,000)');
eq(led3.positions.length, before3.pos, '포지션 2건 그대로');
eq((led3.capital_history || []).length, before3.hist, 'capital_history 증가 0건');
// (참고) 옛 동작이었다면: capital 1,000,000 · cash 0 · equity 5,620,000 → +462.00%
ok(Math.round((5620000 - 1000000) / 1000000 * 10000) / 100 === 462, '참고: 옛 버그 수익률은 +462.00% 였음 (수식 확인)');

console.log('\n[3-b] 경계값: 딱 최소치(5,620,000) 감액은 허용');
let led3b = scenarioLedger();
let r3b = C.applyCapitalChange(led3b, 5620000);
ok(r3b.ok === true, 'ok:true (현금 정확히 0원 도달)');
eq(led3b.cash_krw, 0, 'cash_krw = 0');
eq(led3b.portfolio.netPnlPct, 0, 'netPnlPct 0.00% 유지');

console.log('\n[4] 초기화·새로 시작 resetLedgerWithCapital(1000000)');
const prev = scenarioLedger();
prev.reset_history = [{ at: '2026-12-01T00:00:00+09:00' }];
let fresh = C.resetLedgerWithCapital(1000000, prev);
eq(fresh.capital_krw, 1000000, 'capital_krw = 1,000,000');
eq(fresh.cash_krw, 1000000, 'cash_krw = 1,000,000 (현금 100%)');
eq(fresh.portfolio.netPnlPct, 0, 'netPnlPct = 0 (0.00%)');
eq(fresh.portfolio.netPnlKrw, 0, 'netPnlKrw = 0');
eq(fresh.portfolio.equityKrw, 1000000, 'equityKrw = 1,000,000');
eq(fresh.positions.length, 0, '포지션 0건');
eq(fresh.trades.length, 0, '체결 0건');
eq(fresh.equity_curve.length, 0, '자산곡선 0건');
eq(fresh.total_runs, 0, '누적 0회');
ok(typeof fresh.reset_at === 'string' && fresh.reset_at.length >= 19, 'reset_at 타임스탬프 기록됨', fresh.reset_at);
eq(fresh.reset_history.length, 2, 'reset_history 이어짐(기존 1 + 신규 1)');
eq(fresh.reset_history[1].type, 'fresh_start_with_capital', 'reset_history type 기록');
eq(fresh.reset_history[1].previous.total_runs, 3, '직전 누적 3회 기록 보관');

console.log('\n[4-b] 설정 유지 — settingsFromInputs 형태 그대로 새 원장에 반영');
const st = C.clone(C.DEFAULT_SETTINGS);
Object.assign(st, {
  target_runs: 50, interval_seconds: 10, interval_minutes: 1, upper_pct: 7, lower_pct: -4, trail_pct: 2.5,
  candidate_count: 8, market_scope: 'KR', capital_krw: 1000000, order_mode: 'pct', order_amount_krw: 500000, order_pct: 15
});
let fresh2 = C.resetLedgerWithCapital(st, prev);
eq(fresh2.capital_krw, 1000000, 'capital_krw 1,000,000');
eq(fresh2.cash_krw, 1000000, 'cash_krw 1,000,000');
eq(fresh2.settings.target_runs, 50, '가동 횟수 50 유지');
eq(fresh2.settings.interval_seconds, 10, '실행 간격 10초 유지');
eq(fresh2.settings.upper_pct, 7, '상단 7% 유지');
eq(fresh2.settings.lower_pct, -4, '하단 -4% 유지');
eq(fresh2.settings.trail_pct, 2.5, '추적 2.5% 유지');
eq(fresh2.settings.candidate_count, 8, '후보 수 8 유지');
eq(fresh2.settings.market_scope, 'KR', '시장 범위 KR 유지');
eq(fresh2.settings.order_mode, 'pct', '1회 매수 방식 pct 유지');
eq(fresh2.settings.order_amount_krw, 500000, '1회 매수 금액 500,000 유지');
eq(fresh2.settings.order_pct, 15, '1회 매수 비중 15 유지');

console.log('\n[5] reset_at 가드 — normalizeLedger·저장 왕복 후에도 보존');
let norm = C.normalizeLedger(JSON.parse(JSON.stringify(fresh2)));
eq(norm.reset_at, fresh2.reset_at, 'normalizeLedger 후 reset_at 보존');
eq(norm.capital_krw, 1000000, 'normalizeLedger 후 capital_krw 1,000,000');
eq(norm.total_runs, 0, 'normalizeLedger 후 total_runs 0');
eq(norm.settings.capital_krw, 1000000, 'normalizeLedger 후 settings.capital_krw 1,000,000');
let plain = C.freshLedger(C.DEFAULT_SETTINGS);
eq(plain.reset_at, null, '일반 freshLedger 는 reset_at null');

console.log('\n[6] 잘못된 입력 거부');
let led6 = scenarioLedger();
ok(C.applyCapitalChange(led6, 0).ok === false, '0원 거부');
ok(C.applyCapitalChange(led6, -5).ok === false, '음수 거부');
ok(C.applyCapitalChange(led6, 'abc').ok === false, '문자 거부');
eq(led6.capital_krw, 10000000, '거부 후 capital_krw 그대로');

console.log('\n[7] reset_at 서버 원장 재시드 가드 (shouldAdoptServerLedger)');
var srvLed = C.freshLedger(C.DEFAULT_SETTINGS);
srvLed.total_runs = 3; srvLed.updated_at = '2026-12-28T14:48:16+09:00';
var resetLoc = C.resetLedgerWithCapital(1000000, scenarioLedger());   // reset_at = 지금(더 최신)
ok(C.shouldAdoptServerLedger(resetLoc, srvLed) === false, '로컬 reset_at 이 서버 updated_at 보다 최신 → 서버 원장 재시드 거부');
ok(C.shouldAdoptServerLedger(scenarioLedger(), srvLed) === false, '로컬에 기록(total_runs 3) 있으면 서버 원장 덮어쓰기 거부');
ok(C.shouldAdoptServerLedger(C.freshLedger(C.DEFAULT_SETTINGS), srvLed) === true, '완전 새 로컬(0회·reset_at 없음)이면 서버 원장 이어받기 허용');
ok(C.shouldAdoptServerLedger(null, srvLed) === true, '로컬 없음 → 서버 원장 허용');
ok(C.shouldAdoptServerLedger(resetLoc, null) === false, '서버 원장 없음 → 거부');
ok(typeof C.tabId === 'function', 'tabId 헬퍼 존재');
ok(typeof C.resetLedgerWithCapital === 'function', 'resetLedgerWithCapital export');

console.log('\n────────────────────────────────────────');
console.log(`결과: PASS ${pass} · FAIL ${fail}`);
process.exit(fail ? 1 : 0);

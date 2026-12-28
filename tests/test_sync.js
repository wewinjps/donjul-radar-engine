/* 🧪 radar_sync.js 단위 테스트 (Node · mocked fetch · 의존성 0)
   실행: node tests/test_sync.js
   검증:
   ① 토큰 없음 → PUT 0회 (요청 자체 0회 · 읽기 전용)
   ② 로컬 reset_at 최신 → 원격 덮어쓰기 PUT (커밋 메시지에 [skip ci] 포함 · sha 포함)
   ③ 원격 reset_at 최신 → 로컬 초기화 교체(pull)
   ④ 409 Conflict → 자동 재조회 1회 후 재시도 성공 · 401/403 한글 안내
   ⑤ JSON 백업(원장)·동기화 메타·로그/토스트에 토큰 미포함
   ⑥ reset_at 같거나 없을 때 updated_at → total_runs 순서로 판정
*/
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const TOKEN = 'placeholder-test-value-NOT-A-REAL-TOKEN-1234567890';
let pass = 0, fail = 0;
function ok(cond, name, detail) { if (cond) { pass++; console.log('  ✅ ' + name); } else { fail++; console.log('  ❌ ' + name + (detail != null ? ' — ' + detail : '')); } }
function eq(a, b, name) { ok(a === b, name, 'got ' + JSON.stringify(a) + ' · expected ' + JSON.stringify(b)); }

function makeStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)); },
    removeItem: (k) => { m.delete(k); },
    _map: m
  };
}
function loadSync(storage) {
  const sandbox = {
    console, Math, Date, JSON, Number, String, Array, Object, Boolean, Error, Promise,
    isNaN, isFinite, parseInt, parseFloat, encodeURIComponent, decodeURIComponent, escape, unescape,
    TextEncoder, TextDecoder, btoa, atob, setTimeout, clearTimeout,
    localStorage: storage,
    fetch: () => { throw new Error('fetch called without mock'); }
  };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'radar_sync.js'), 'utf8'), sandbox, { filename: 'radar_sync.js' });
  return sandbox.DJR_SYNC;
}
function b64(str) { return Buffer.from(str, 'utf8').toString('base64'); }
function fromB64(s) { return Buffer.from(s, 'base64').toString('utf8'); }
function resp(status, obj) {
  return Promise.resolve({ status, ok: status >= 200 && status < 300, json: () => Promise.resolve(obj || {}), text: () => Promise.resolve(JSON.stringify(obj || {})) });
}

const localLedger = (over) => Object.assign({
  schema: 'donjul-radar-ledger-v2', capital_krw: 1000000, cash_krw: 1000000, total_runs: 0,
  reset_at: '2026-12-28T15:00:00+09:00', updated_at: '2026-12-28T15:00:00+09:00', trades: [], positions: []
}, over || {});
const remoteLedger = (over) => Object.assign({
  schema: 'donjul-radar-ledger-v2', capital_krw: 10000000, cash_krw: 4380000, total_runs: 3,
  reset_at: null, updated_at: '2026-12-28T14:48:16+09:00', trades: [], positions: []
}, over || {});

async function main() {
console.log('\n[①] 토큰 없음 → 요청 0회 (읽기 전용)');
{
  const st = makeStorage();
  const SY = loadSync(st);
  let calls = 0;
  const fetchMock = () => { calls++; return resp(200, {}); };
  const r = await SY.syncNow({ token: '', localLedger: localLedger(), fetchImpl: fetchMock });
  ok(r.skipped === true && r.reason === 'no_token', 'syncNow skipped no_token');
  eq(calls, 0, 'fetch 호출 0회');
  eq(SY.hasToken(), false, '초기 토큰 비어 있음');
  const notes = [];
  const syncer = SY.createSyncer({ getLedger: () => localLedger(), notify: (m) => notes.push(m), fetchImpl: fetchMock });
  const r2 = await syncer.run(true);
  eq(calls, 0, '토큰 없음 syncer.run → fetch 0회');
  eq(r2.skipped, true, 'skipped');
  syncer.schedule('now'); syncer.schedule('debounce');
  await new Promise((r) => setTimeout(r, 30));
  eq(calls, 0, '토큰 없음 schedule → fetch 0회');
  ok(SY.stateText(SY.getMeta(), false).includes('읽기 전용'), '상태 문구: 읽기 전용');
}

console.log('\n[②] 로컬 reset_at 최신 → 원격 덮어쓰기 PUT ([skip ci] 포함)');
{
  const st = makeStorage();
  const SY = loadSync(st);
  SY.setToken(TOKEN);
  const calls = [];
  const remoteRaw = JSON.stringify(remoteLedger());
  const fetchMock = (url, init) => {
    calls.push({ url, method: init.method, headers: init.headers, body: init.body ? JSON.parse(init.body) : null });
    if (init.method === 'GET') return resp(200, { sha: 'sha-old-1', content: b64(remoteRaw) });
    if (init.method === 'PUT') return resp(200, { content: { sha: 'sha-new-2' }, commit: { sha: 'commit-2' } });
    return resp(500, {});
  };
  const r = await SY.syncNow({ token: TOKEN, localLedger: localLedger({ reset_at: '2026-12-28T15:10:00+09:00' }), fetchImpl: fetchMock });
  ok(r.ok && r.action === 'push', 'action = push', JSON.stringify(r));
  eq(calls.length, 2, 'GET 1 + PUT 1');
  eq(calls[0].method, 'GET', '첫 요청 GET');
  eq(calls[1].method, 'PUT', '두번째 PUT');
  eq(calls[1].url, 'https://api.github.com/repos/wewinjps/donjul-radar-engine/contents/data/ledger.json', 'PUT URL = donjul-radar-engine 저장소 contents API');
  eq(calls[1].body.message, 'chore: sync radar ledger [skip ci]', "커밋 메시지 '[skip ci]' 포함");
  eq(calls[1].body.sha, 'sha-old-1', 'GET 의 sha 를 PUT 에 그대로');
  ok(calls[1].body.content && calls[1].body.content.length > 40, 'base64 content 포함');
  const pushed = JSON.parse(fromB64(calls[1].body.content));
  eq(pushed.capital_krw, 1000000, '푸시된 원장 = 로컬 초기화 원장 (100만)');
  eq(pushed.reset_at, '2026-12-28T15:10:00+09:00', 'reset_at 전파');
  eq(calls[1].headers['Authorization'], 'Bearer ' + TOKEN, 'Authorization: Bearer (메모리 내에서만)');
  eq(SY.getMeta().last_done_action, 'push', 'meta.last_done_action = push');
}

console.log('\n[③] 원격 reset_at 최신 → 로컬 초기화 교체 (pull)');
{
  const st = makeStorage();
  const SY = loadSync(st);
  SY.setToken(TOKEN);
  const remote = remoteLedger({ reset_at: '2026-12-28T15:20:00+09:00', capital_krw: 1000000, cash_krw: 1000000, total_runs: 0 });
  let putCount = 0;
  const fetchMock = (url, init) => {
    if (init.method === 'GET') return resp(200, { sha: 'sha-r', content: b64(JSON.stringify(remote)) });
    putCount++; return resp(200, {});
  };
  const local = localLedger({ reset_at: null, updated_at: '2026-12-28T16:30:00+09:00', total_runs: 50 });   // updated_at 이 최신이어도 reset_at 이 이긴다
  const r = await SY.syncNow({ token: TOKEN, localLedger: local, fetchImpl: fetchMock });
  ok(r.ok && r.action === 'pull', 'action = pull', JSON.stringify(r));
  eq(putCount, 0, 'PUT 0회');
  eq(r.ledger.capital_krw, 1000000, '교체될 원격 원장 capital 100만');
  eq(r.ledger.total_runs, 0, '교체될 원격 원장 0회');
  // createSyncer + applyPulled 경로
  let pulled = null;
  const syncer = SY.createSyncer({ getLedger: () => local, applyPulled: (led) => { pulled = led; }, fetchImpl: fetchMock });
  const r2 = await syncer.run(false);
  eq(r2.action, 'pull', 'syncer.run → pull');
  ok(pulled && pulled.reset_at === '2026-12-28T15:20:00+09:00', 'applyPulled 콜백으로 로컬 교체 호출');
}

console.log('\n[④] 409 SHA 충돌 → 자동 재조회 1회 후 재시도 · 401 한글 안내');
{
  const st = makeStorage();
  const SY = loadSync(st);
  SY.setToken(TOKEN);
  let gets = 0, puts = 0, shas = [];
  const fetchMock = (url, init) => {
    if (init.method === 'GET') {
      gets++;
      return resp(200, { sha: gets === 1 ? 'sha-stale' : 'sha-fresh', content: b64(JSON.stringify(remoteLedger())) });
    }
    puts++;
    const body = JSON.parse(init.body);
    shas.push(body.sha);
    if (puts === 1) return resp(409, { message: 'is at abc but expected def' });
    return resp(200, { content: { sha: 'sha-final' }, commit: { sha: 'c-final' } });
  };
  const r = await SY.syncNow({ token: TOKEN, localLedger: localLedger({ reset_at: '2026-12-28T17:00:00+09:00' }), fetchImpl: fetchMock });
  ok(r.ok && r.action === 'push', '재시도 후 push 성공', JSON.stringify(r));
  eq(gets, 2, 'GET 2회 (최초 1 + 409 후 재조회 1)');
  eq(puts, 2, 'PUT 2회 (409 1 + 재시도 성공 1)');
  eq(shas[0], 'sha-stale', '1차 PUT 은 낡은 sha');
  eq(shas[1], 'sha-fresh', '재시도 PUT 은 새 sha');
  eq(r.attempts, 2, 'attempts = 2');

  // 401 → 한글 안내 + 토큰 미노출
  const fetch401 = () => resp(401, { message: 'Bad credentials' });
  let caught = null;
  try { await SY.syncNow({ token: TOKEN, localLedger: localLedger(), fetchImpl: fetch401 }); } catch (e) { caught = e; }
  ok(caught && caught.status === 401, '401 에러 throw');
  ok(caught && caught.message.includes('토큰 권한 또는 만료를 확인해 주세요'), '한글 안내 문구 포함: ' + (caught && caught.message));
  ok(caught && !caught.message.includes(TOKEN), '에러 메시지에 토큰 미포함');
  ok(String(SY.getMeta().last_error || '').includes('토큰 권한 또는 만료'), 'meta.last_error 한글 안내');
}

console.log('\n[⑤] 토큰 미포함 — 원장 JSON · sync meta · 토스트/로그');
{
  const st = makeStorage();
  const SY = loadSync(st);
  SY.setToken(TOKEN);
  const notes = [];
  const fetchMock = (url, init) => {
    if (init.method === 'GET') return resp(200, { sha: 's', content: b64(JSON.stringify(remoteLedger())) });
    return resp(200, { content: { sha: 's2' }, commit: { sha: 'c2' } });
  };
  const led = localLedger({ reset_at: '2026-12-28T18:00:00+09:00' });
  const syncer = SY.createSyncer({ getLedger: () => led, notify: (m) => notes.push(m), fetchImpl: fetchMock });
  await syncer.run(true);
  ok(!JSON.stringify(led).includes(TOKEN), '원장(JSON 백업 대상)에 토큰 0건');
  ok(!JSON.stringify(SY.getMeta()).includes(TOKEN), 'sync meta 에 토큰 0건');
  ok(notes.length > 0 && notes.every((m) => !String(m).includes(TOKEN)), '토스트/로그 메시지에 토큰 0건');
  // 네트워크 예외 메시지에 토큰이 섞여도 meta 에 저장되지 않음
  const leaky = () => Promise.reject(new Error('network fail token=' + TOKEN));
  await syncer.run(true).catch(() => {});
  const syncer2 = SY.createSyncer({ getLedger: () => led, notify: (m) => notes.push(m), fetchImpl: leaky });
  await syncer2.run(true);
  ok(!JSON.stringify(SY.getMeta()).includes(TOKEN), '예외 메시지의 토큰도 *** 로 가려져 meta 에 미포함');
  ok(String(SY.getMeta().last_error || '').includes('***'), 'meta.last_error 마스킹 확인');
  // stateText 에도 토큰 없음
  ok(!SY.stateText(SY.getMeta(), true).includes(TOKEN), 'stateText 에 토큰 0건');
  // KEY 이름 확인
  eq(SY.TOKEN_KEY, 'donjul_radar_sync_token', '토큰 키 = donjul_radar_sync_token');
  eq(st.getItem('donjul_radar_sync_token'), TOKEN, '토큰은 이 브라우저 localStorage 키에만 저장');
  SY.clearToken();
  eq(SY.hasToken(), false, '토큰 삭제 동작');
}

console.log('\n[⑥] 충돌 판정 규칙 (reset_at 같음/없음 → updated_at → total_runs)');
{
  const SY = loadSync(makeStorage());
  eq(SY.decide(localLedger({ reset_at: '2026-12-28T15:00:00+09:00' }), remoteLedger({ reset_at: '2026-12-28T14:00:00+09:00' })), 'push', '로컬 reset_at 최신 → push');
  eq(SY.decide(localLedger({ reset_at: '2026-12-28T14:00:00+09:00' }), remoteLedger({ reset_at: '2026-12-28T15:00:00+09:00' })), 'pull', '원격 reset_at 최신 → pull');
  eq(SY.decide(localLedger({ reset_at: '2026-12-28T15:00:00+09:00', updated_at: '2026-12-28T10:00:00+09:00' }), remoteLedger({ reset_at: '2026-12-28T15:00:00+09:00', updated_at: '2026-12-28T12:00:00+09:00' })), 'pull', 'reset_at 같음 → updated_at 최신 원격 → pull');
  eq(SY.decide(localLedger({ reset_at: null, updated_at: '2026-12-28T12:00:00+09:00' }), remoteLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00' })), 'push', 'reset_at 없음 → updated_at 최신 로컬 → push');
  eq(SY.decide(localLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 9 }), remoteLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 3 })), 'push', 'updated_at 같음 → total_runs 큰 로컬 → push');
  eq(SY.decide(localLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 2 }), remoteLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 3 })), 'pull', 'total_runs 큰 원격 → pull');
  eq(SY.decide(localLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 3 }), remoteLedger({ reset_at: null, updated_at: '2026-12-28T10:00:00+09:00', total_runs: 3 })), 'none', '완전히 같음 → none');
  eq(SY.decide(localLedger(), null), 'push', '원격 없음 → push');
  eq(SY.decide(null, remoteLedger()), 'pull', '로컬 없음 → pull');
}

console.log('\n[⑦] 동작 확인 — 원격과 동일하면 PUT 0회 (불필요한 호출 방지)');
{
  const st = makeStorage();
  const SY = loadSync(st);
  SY.setToken(TOKEN);
  let puts = 0;
  const same = localLedger({ updated_at: '2026-12-28T10:00:00+09:00', reset_at: null, total_runs: 3 });
  const fetchMock = (url, init) => {
    if (init.method === 'GET') return resp(200, { sha: 's', content: b64(JSON.stringify(same)) });
    puts++; return resp(200, {});
  };
  const r = await SY.syncNow({ token: TOKEN, localLedger: same, fetchImpl: fetchMock });
  eq(r.action, 'none', 'action none');
  eq(puts, 0, 'PUT 0회');
}

console.log('\n────────────────────────────────────────');
console.log(`결과: PASS ${pass} · FAIL ${fail}`);
process.exit(fail ? 1 : 0);
}
main().catch((e) => { console.error('TEST ERROR', e); process.exit(1); });

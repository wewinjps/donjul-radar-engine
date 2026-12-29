/* 🛰️ 돈줄스캐너 독립 24시간 레이더 관제 홈피 — PC 브라우저 24시간 자동 순환 + 대시보드
   ──────────────────────────────────────────────────────────────────────────
   · PC 탭 전용 자동 순환: 가동 횟수(0=무한) · 간격(분) 이 localStorage 에 즉시 영구 저장
   · 새로고침·PC 재부팅 후에도 auto_running · 누적 횟수 · 포지션 · 자산곡선 · 체결 로그 그대로 복구
   · 화면 꺼짐/절전 방지 토글(navigator.wakeLock) · JSON 백업/복원 · CSV 내보내기 · 초기화 2중 확인
   · GitHub Actions 독립 서버 엔진(15분 오프셋 :07·:22·:37·:52 자동)의 data/ledger.json 도 함께 표시(이중 구조)
   · 실돈 0원 · 계좌 연동 0건 · 출금 권한 0건 · 기존 앱·서버 영향 0%
*/
(function () {
  'use strict';
  var C = window.DJR_CORE;
  if (!C) { alert('radar_core.js 를 불러오지 못했습니다.'); return; }

  var SNAP_CACHE_KEY = 'donjul_radar_snapshot_cache_v1';
  var TAB_ID = C.tabId();                      // 탭 고유 id — 자동 실행 탭 1개만(중복 실행 방지)
  var S = {
    ledger: null, settings: null, runtime: null, snapshot: null,
    serverLedger: null, busy: false, wakeLock: null, wakeWanted: false,
    nodesBuilt: false, lastTick: 0, toastTimer: 0, syncer: null
  };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function num(v) { var n = Number(v); return (v === null || v === undefined || v === '' || isNaN(n)) ? null : n; }
  function won(v) {
    var n = num(v); if (n == null) return '–';
    return Math.round(n).toLocaleString('ko-KR') + '원';
  }
  /* 자본금 한국어 표기: 1,000,000 → '100만 원' · 10,000,000 → '1,000만 원' · 100,000,000 → '1억 원' */
  function capKo(v) {
    var n = Math.round(Number(v) || 0);
    if (n <= 0) return '0원';
    if (n % 10000 !== 0) return n.toLocaleString('ko-KR') + '원';
    var eok = Math.floor(n / 100000000), man = Math.round((n % 100000000) / 10000);
    if (eok > 0 && man === 0) return eok.toLocaleString('ko-KR') + '억 원';
    if (eok > 0) return eok.toLocaleString('ko-KR') + '억 ' + man.toLocaleString('ko-KR') + '만 원';
    return man.toLocaleString('ko-KR') + '만 원';
  }
  function pct(v, d) {
    var n = num(v); if (n == null) return '–';
    return (n > 0 ? '+' : '') + n.toFixed(d == null ? 2 : d) + '%';
  }
  function signCls(v) { var n = num(v); return (n != null && n > 0) ? 'up' : (n != null && n < 0) ? 'down' : 'flat'; }
  function px(v, market) {
    var n = num(v); if (n == null) return '–';
    if (market === 'US') return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return Math.round(n).toLocaleString('ko-KR') + '원';
  }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function hhmm(iso) {
    if (!iso) return '–';
    var t = String(iso);
    return t.length >= 16 ? t.slice(11, 16) : t;
  }
  function mmddhhmm(iso) {
    if (!iso) return '–';
    var t = String(iso);
    return t.length >= 16 ? t.slice(5, 10) + ' ' + t.slice(11, 16) : t;
  }
  function hhmmssNow() {
    var d = new Date(Date.now() + 9 * 3600 * 1000);
    return pad2(d.getUTCHours()) + ':' + pad2(d.getUTCMinutes()) + ':' + pad2(d.getUTCSeconds());
  }
  function marketSession() {
    var k = new Date(Date.now() + 9 * 3600 * 1000), day = k.getUTCDay(), m = k.getUTCHours() * 60 + k.getUTCMinutes();
    if (day >= 1 && day <= 5) {
      if (m >= 540 && m < 930) return { open: true, label: '🇰🇷 한국장 시간' };
      if (m >= 1350 || m < 300) return { open: true, label: '🇺🇸 미국장 시간' };
    }
    return { open: false, label: '장외 시뮬' };
  }

  function toast(msg, ms) {
    var el = $('toast'); if (!el) return;
    el.textContent = msg; el.hidden = false;
    clearTimeout(S.toastTimer);
    S.toastTimer = setTimeout(function () { el.hidden = true; }, ms || 2600);
  }

  /* ── 설정 (localStorage 즉시 영구 저장) ─────────────────────────────── */
  function settingsFromInputs() {
    var s = C.clone(C.DEFAULT_SETTINGS);
    var runs = parseInt(($('inRuns') || {}).value, 10);
    var intv = parseInt(($('inInterval') || {}).value, 10);
    var pick = parseInt(($('inPick') || {}).value, 10);
    var up = parseFloat(($('inUpper') || {}).value);
    var lo = parseFloat(($('inLower') || {}).value);
    var tr = parseFloat(($('inTrail') || {}).value);
    var mk = ($('inMarket') || {}).value || 'ALL';
    s.target_runs = (isFinite(runs) && runs >= 0) ? Math.min(9999, runs) : 0;
    s.interval_seconds = (isFinite(intv) && intv >= 2) ? Math.min(21600, intv) : 300;
    s.candidate_count = (isFinite(pick) && pick >= 1) ? Math.min(20, pick) : 6;
    s.upper_pct = (isFinite(up) && up > 0) ? Math.min(30, up) : 5;
    s.lower_pct = (isFinite(lo) && lo < 0) ? Math.max(-30, lo) : -5;
    s.trail_pct = (isFinite(tr) && tr > 0) ? Math.min(20, tr) : 3;
    s.market_scope = (mk === 'KR' || mk === 'US') ? mk : 'ALL';
    var cap = parseFloat(($('inCapital') || {}).value);
    var amt = parseFloat(($('inOrderAmount') || {}).value);
    var op = parseFloat(($('inOrderPct') || {}).value);
    var om = ($('inOrderMode') || {}).value || 'equal';
    s.capital_krw = (isFinite(cap) && cap > 0) ? Math.min(1000000000000, Math.round(cap)) : 10000000;
    s.order_mode = (om === 'amount' || om === 'pct') ? om : 'equal';
    s.order_amount_krw = (isFinite(amt) && amt > 0) ? Math.min(1000000000000, Math.round(amt)) : 1000000;
    s.order_pct = (isFinite(op) && op > 0) ? Math.min(100, Math.round(op * 100) / 100) : 10;
    s.strategy_mode = (($('inStrategy') || {}).value === 'balanced') ? 'balanced' : 'scalp_flow';
    return C.syncIntervalMinutes(C.normMoneySettings(s));
  }
  function strategyModeText(s) {
    return (s && s.strategy_mode === 'balanced') ? '균형' : '⚡ 단타 수급 우선';
  }
  function applySettingsToInputs(s) {
    if ($('inRuns')) $('inRuns').value = s.target_runs;
    if ($('inInterval')) $('inInterval').value = s.interval_seconds != null ? s.interval_seconds : 300;
    if ($('inMarket')) $('inMarket').value = s.market_scope;
    if ($('inPick')) $('inPick').value = s.candidate_count;
    if ($('inUpper')) $('inUpper').value = s.upper_pct;
    if ($('inLower')) $('inLower').value = s.lower_pct;
    if ($('inTrail')) $('inTrail').value = s.trail_pct;
    if ($('inCapital')) $('inCapital').value = s.capital_krw != null ? s.capital_krw : 10000000;
    if ($('inOrderMode')) $('inOrderMode').value = s.order_mode || 'equal';
    if ($('inOrderAmount')) $('inOrderAmount').value = s.order_amount_krw != null ? s.order_amount_krw : 1000000;
    if ($('inOrderPct')) $('inOrderPct').value = s.order_pct != null ? s.order_pct : 10;
    if ($('inStrategy')) $('inStrategy').value = (s.strategy_mode === 'balanced') ? 'balanced' : 'scalp_flow';
    renderPresets();
  }
  function fmtInterval(sec) {
    sec = Math.max(2, Math.round(Number(sec) || 0));
    if (sec < 60) return sec + '초';
    var m = Math.floor(sec / 60), r = sec % 60;
    return r ? (m + '분 ' + r + '초') : (m + '분');
  }
  function renderPresets() {
    var cur = parseInt(($('inInterval') || {}).value, 10);
    document.querySelectorAll('#intervalPresets [data-sec]').forEach(function (b) {
      b.classList.toggle('on', Number(b.getAttribute('data-sec')) === cur);
    });
    if ($('inIntervalHint')) $('inIntervalHint').textContent = fmtInterval(cur || 300);
    var capCur = Math.round(Number(($('inCapital') || {}).value) || 0);
    document.querySelectorAll('#capitalPresets [data-krw]').forEach(function (b) {
      b.classList.toggle('on', Number(b.getAttribute('data-krw')) === capCur);
    });
    var stratCur = ($('inStrategy') || {}).value === 'balanced' ? 'balanced' : 'scalp_flow';
    document.querySelectorAll('#strategySeg [data-strategy]').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-strategy') === stratCur);
    });
    var upCur = Number(($('inUpper') || {}).value), loCur = Number(($('inLower') || {}).value), trCur = Number(($('inTrail') || {}).value);
    document.querySelectorAll('#strategyPresets [data-upper]').forEach(function (b) {
      b.classList.toggle('on', Math.abs(Number(b.getAttribute('data-upper')) - upCur) < 1e-9 &&
        Math.abs(Number(b.getAttribute('data-lower')) - loCur) < 1e-9 && Math.abs(Number(b.getAttribute('data-trail')) - trCur) < 1e-9);
    });
    if ($('strategyHint')) $('strategyHint').textContent = strategyModeText({ strategy_mode: stratCur }) + ' · 후보 정렬에 FLOW(거래량 배수·일변동성·당일 등락률) 비중 확대' + (stratCur === 'scalp_flow' ? ' + 🔥 수급TOP +15점' : '');
    renderCapNote();
  }
  function renderCapNote() {
    var el = $('capNote');
    var actions = $('capActions');
    var btnA = $('btnApplyCapital');
    var hint = $('capHint');
    var ledCap = S.ledger ? Math.round(Number(S.ledger.capital_krw) || 0) : null;
    var inpCap = Math.round(Number(($('inCapital') || {}).value) || 0);
    var pending = !!(ledCap != null && ledCap > 0 && inpCap > 0 && inpCap !== ledCap);
    if (actions) actions.classList.toggle('pending', pending);
    if (btnA) {
      btnA.classList.toggle('hot', pending);
      btnA.classList.toggle('idle', !pending);
      btnA.textContent = pending ? ('💰 ' + capKo(inpCap) + ' 반영하기') : '💰 자본금 반영';
      btnA.setAttribute('aria-label', pending ? ('입력한 시작 자본금 ' + won(inpCap) + ' 반영하기') : '자본금 반영');
    }
    if (hint) {
      if (pending) {
        hint.hidden = false;
        hint.textContent = '⚠️ 아직 반영 전 — 위 [💰 ' + capKo(inpCap) + ' 반영하기]를 눌러야 원장 시작 자본금이 ' + capKo(inpCap) + '으로 바뀝니다. (또는 아래 [🔄 초기화·새로 시작]으로 0회 새 원장)';
      } else { hint.hidden = true; hint.textContent = ''; }
    }
    if (el) {
      el.style.color = '';
      if (ledCap == null || ledCap <= 0) { el.textContent = '원장 시작 자본 –'; el.className = ''; }
      else if (!pending) { el.textContent = '✅ 원장 시작 자본 ' + capKo(ledCap) + ' (' + won(ledCap) + ')'; el.className = ''; }
      else {
        var diff = inpCap - ledCap;
        el.textContent = '반영 대기: ' + capKo(inpCap) + ' (' + won(inpCap) + ') · 차액 ' + (diff > 0 ? '+' : '') + won(diff);
        el.style.color = 'var(--amber)';
        el.className = '';
      }
    }
  }

  /* ── 입력 설정 그대로 새로 시작(0회 · 현금 100% · 수익률 0.00%) ───────── */
  function orderModeText(s) {
    if (s.order_mode === 'amount') return '1회 매수 금액 ' + won(s.order_amount_krw);
    if (s.order_mode === 'pct') return '자본 대비 ' + s.order_pct + '%';
    return '자동 균등 (자본÷후보 ' + s.candidate_count + ') · 금액 ' + won(s.order_amount_krw) + ' / 비중 ' + s.order_pct + '%';
  }
  function freshSummaryText(s, nc) {
    return '아래 입력 설정 그대로 새로 시작합니다:\n' +
      '· 시작 자본금: ' + won(nc) + ' (' + capKo(nc) + ') — 현금 100%\n' +
      '· 1회 매수: ' + orderModeText(s) + '\n' +
      '· 가동 횟수: ' + (s.target_runs > 0 ? (s.target_runs + '회') : '무한(24시간 상시)') + ' · 실행 간격: ' + fmtInterval(s.interval_seconds) + '\n' +
      '· 시장 범위: ' + (s.market_scope === 'KR' ? '한국장' : s.market_scope === 'US' ? '미국장' : '전체(한국+미국)') + ' · 상단 ' + s.upper_pct + '% / 하단 ' + s.lower_pct + '% / 추적 ' + s.trail_pct + '%\n' +
      '· 전략 모드: ' + strategyModeText(s);
  }
  function confirmFreshStartSecond(s, nc) {
    var led = S.ledger || {};
    var runs = Number(led.total_runs) || 0;
    var poss = (led.positions || []).length;
    var trades = (led.trades || []).length;
    var second = '⚠️ 마지막 확인입니다. (2/2)\n\n' +
      '새 시작 자본금 ' + won(nc) + ' (' + capKo(nc) + ') · 누적 0회 · 현금 100% · 수익률 0.00%로 초기화합니다.\n' +
      '기존 누적 ' + runs + '회 · 보유 ' + poss + '건 · 체결 ' + trades + '건은 되돌릴 수 없습니다.\n' +
      '계속할까요?';
    if (!window.confirm(second)) return;
    commitFreshStart(s, nc);
  }
  function commitFreshStart(s, nc) {
    var prev = S.ledger || null;
    var had = !!(prev && ((Number(prev.total_runs) || 0) > 0 || (prev.positions || []).length || (prev.trades || []).length));
    if (had) backupJson();   // 2중 안전 — 초기화 직전 현재 원장 JSON 자동 백업
    var fresh = C.resetLedgerWithCapital(s, prev);
    S.ledger = fresh;
    S.settings = s;
    C.saveSettings(s);
    C.applySettingsToLedger(S.ledger, s);
    C.saveLocalLedger(S.ledger);
    renderAll();
    toast('🔄 ' + capKo(nc) + '으로 새로 시작 완료 — 누적 0회 · 현금 100% · 수익률 0.00% (새로고침해도 유지 · reset_at 가드 ON)', 3800);
    pushSync('now');
  }
  function resetFreshNow() {
    var s = settingsFromInputs();
    var nc = s.capital_krw;
    var led = S.ledger || {};
    var runs = Number(led.total_runs) || 0;
    var poss = (led.positions || []).length;
    var trades = (led.trades || []).length;
    var first = '⚠️ 입력한 금액으로 초기화하고 새로 시작할까요? (1/2)\n\n' +
      '지금까지 누적 ' + runs + '회 · 보유 종목 ' + poss + '건 · 체결 기록 ' + trades + '건이 모두 초기화되고,\n' +
      '새 원장은 누적 0회 · 현금 100% · 수익률 0.00% 로 새로 시작됩니다.\n\n' +
      freshSummaryText(s, nc) + '\n\n' +
      '기존 기록이 필요하면 먼저 [⬇ JSON 백업]으로 저장해 두세요.\n' +
      '(확인하면 현재 원장을 JSON으로 자동 백업한 뒤 한 번 더 확인합니다.)';
    if (!window.confirm(first)) return;
    confirmFreshStartSecond(s, nc);
  }
  function offerFreshStartFromShortfall(s, nc, cash, minCapital, holdVal) {
    var led = S.ledger || {};
    var runs = Number(led.total_runs) || 0;
    var poss = (led.positions || []).length;
    var trades = (led.trades || []).length;
    var msg = '⚠️ 현금 부족 — 차액만으로는 감액할 수 없습니다.\n\n' +
      '지금 보유 종목에 약 ' + won(holdVal) + '이(가) 묶여 있고 현금은 ' + won(cash) + '뿐이라(누적 ' + runs + '회 · 보유 ' + poss + '건 · 체결 ' + trades + '건),\n' +
      '기존 기록을 그대로 둔 채 차액만 줄이는 감액은 최소 ' + won(minCapital) + '까지만 가능합니다.\n' +
      '(그대로 줄이면 현금만 0원이 되고 시작 자본금이 작아져 수익률이 가짜로 폭등하므로 차단했습니다)\n\n' +
      '기존 기록을 초기화하고 새 자본금 ' + won(nc) + ' (' + capKo(nc) + ')으로 새로 시작할까요?\n' +
      '· 확인하면 현재 원장을 JSON으로 자동 백업한 뒤 한 번 더 확인을 받습니다.\n' +
      '· 새 원장: 누적 0회 · 현금 100% · 수익률 0.00% · 입력한 설정 그대로 유지';
    if (!window.confirm(msg)) return;
    confirmFreshStartSecond(s, nc);
  }
  function applyCapitalNow() {
    if (!S.ledger) return;
    var s = settingsFromInputs();
    var nc = s.capital_krw;
    var old = Math.round(Number(S.ledger.capital_krw) || 0);
    if (nc === old) { toast('시작 자본금이 이미 ' + capKo(old) + '과 같습니다 — 아래 [🔄 입력 금액으로 초기화·새로 시작]으로 0회 새 원장을 시작할 수 있어요', 3200); return; }
    var diff = nc - old;
    // 현금 부족 감액 사전 점검 — 부분 반영(가짜 수익률 폭등) 절대 금지
    var cash = Math.round(Number(S.ledger.cash_krw) || 0);
    var minCapital = Math.max(1, old - cash);
    if (diff < 0 && nc < minCapital) {
      var holdVal = Math.round(Number((S.ledger.portfolio || {}).investedKrw) || 0);
      offerFreshStartFromShortfall(s, nc, cash, minCapital, holdVal);
      return;
    }
    if (!window.confirm('시작 자본금을 ' + won(old) + ' (' + capKo(old) + ') → ' + won(nc) + ' (' + capKo(nc) + ') 로 반영할까요?\n\n' +
      '기존 현금에 차액(' + (diff > 0 ? '+' : '') + won(diff) + ')만 안전하게 가감합니다.\n보유 포지션·체결 로그·자산곡선은 그대로 보존됩니다.')) return;
    var res = C.applyCapitalChange(S.ledger, nc);
    if (!res.ok) {
      if (res.reason === 'insufficient_cash') {
        offerFreshStartFromShortfall(s, nc, res.cashKrw, res.minCapital, res.investedKrw);
        return;
      }
      toast('자본금 반영 실패: ' + (res.error || res.reason || '알 수 없는 오류')); return;
    }
    C.saveSettings(s);
    C.saveLocalLedger(S.ledger);
    renderAll(); renderCapNote();
    toast('💰 자본금 반영 완료 — ' + capKo(res.from) + ' → ' + capKo(res.to) + ' (현금 ' + (res.diff > 0 ? '+' : '') + won(res.diff) + ' · 포지션 보존)', 3200);
    pushSync('now');
  }
  function setIntervalSec(sec, why) {
    if ($('inInterval')) $('inInterval').value = sec;
    onSettingsChanged();
    // 진행 중이면 카운트다운 즉시 재계산
    if (S.runtime && S.runtime.auto_running) {
      S.runtime.next_run_at = new Date(Date.now() + sec * 1000).toISOString();
      C.saveRuntime(S.runtime);
    }
    renderProgress();
    if (why) toast(why);
  }
  function onSettingsChanged() {
    var s = settingsFromInputs();
    S.settings = s;
    C.saveSettings(s);
    if (S.ledger) {
      C.applySettingsToLedger(S.ledger, s);
      // 아직 가동 0회인 새 원장이면 시작 자본금을 바로 반영(보존할 기록이 없음)
      if (s.capital_krw !== Math.round(Number(S.ledger.capital_krw) || 0) && !(Number(S.ledger.total_runs) > 0)) {
        C.applyCapitalChange(S.ledger, s.capital_krw);
      }
      C.saveLocalLedger(S.ledger);
    }
    renderPresets(); renderCapNote();
    renderKpis(); renderRadar(); renderHeader();
    renderProgress();
    renderControlState();
    try { if (S.syncer) S.syncer.schedule('debounce'); } catch (eS) {}
  }

  /* ── 스냅샷·서버 원장 가져오기 ─────────────────────────────────────────── */
  function fetchRelativeFirst(relPath, absoluteBase) {
    return fetch(relPath + '?ts=' + Date.now(), { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .catch(function () {
        if (location.protocol === 'file:') return C.fetchJsonNoStore(absoluteBase);
        return C.fetchJsonNoStore(absoluteBase);
      });
  }
  function loadSnapshot() {
    return fetchRelativeFirst('data/market_snapshot.json', C.SERVER_URLS.snapshot)
      .catch(function () { return C.fetchJsonNoStore(C.SERVER_URLS.rawSnapshot); })
      .then(function (snap) {
        if (snap && snap.quotes && snap.quotes.length) {
          S.snapshot = snap;
          S.snapshotFetchedAt = Date.now();
          C.lsSet(SNAP_CACHE_KEY, snap);
          try { C.noteNetSuccess(); } catch (e1) {}
          return snap;
        }
        throw new Error('빈 스냅샷');
      })
      .catch(function (e) {
        try { C.noteNetFailure(e && e.status, e && e.message); } catch (e0) {}
        var cached = C.lsGet(SNAP_CACHE_KEY, null);
        if (cached && cached.quotes && cached.quotes.length) { S.snapshot = cached; S.snapshotFetchedAt = Date.now(); return cached; }
        return null;
      });
  }
  function loadServerLedger() {
    return fetchRelativeFirst('data/ledger.json', C.SERVER_URLS.ledger)
      .catch(function () { return C.fetchJsonNoStore(C.SERVER_URLS.rawLedger); })
      .then(function (led) { if (led && led.schema) { S.serverLedger = led; renderServer(); } return led; })
      .catch(function () { renderServer(); return null; });
  }

  /* ── 로컬 원장 초기화(서버 원장에서 이어받기) ─────────────────────────── */
  function initLedger() {
    var local = C.loadLocalLedger();
    if (local) {
      S.ledger = local;
      // 설정은 이 PC 의 최신 입력값 우선 — 변경이 있을 때만 저장(불필요한 updated_at 갱신·타 탭 storage 소음 방지)
      var beforeSt = JSON.stringify(S.ledger.settings || {});
      C.applySettingsToLedger(S.ledger, S.settings);
      if (JSON.stringify(S.ledger.settings || {}) !== beforeSt) C.saveLocalLedger(S.ledger);
      return;
    }
    C.fetchServerLedger().then(function (srv) {
      // reset_at 가드: 초기화한 원장(reset_at 이 서버 원장 updated_at 보다 최신)이나 이미 기록이 있는 원장은 서버 원장으로 절대 덮어쓰지 않는다
      if (!C.shouldAdoptServerLedger(S.ledger, srv)) return;
      var seeded = C.normalizeLedger(C.clone(srv));
      seeded.local_seeded_from_server = { at: C.isoNow(), server_total_runs: srv.total_runs || 0 };
      S.ledger = seeded;
      C.applySettingsToLedger(S.ledger, S.settings);
      C.saveLocalLedger(S.ledger);
      renderAll();
      toast('독립 서버 원장(' + (srv.total_runs || 0) + '회)을 이어받았습니다 — 이제 이 PC 원장으로 누적됩니다');
    }).catch(function () {});
    S.ledger = C.freshLedger(S.settings);
    C.saveLocalLedger(S.ledger);
  }

  /* ── 24시간 상시 / N회 연속 자동 순환 (3트랙) ─────────────────────────── */
  // 스냅샷 캐시 TTL: 장중 60초 · 장외/주말 10분 · 429 백오프 중이면 외부 호출 생략 (C.effectiveSnapshotTtlMs)
  function applyRuntimeDefaults() {
    if (!S.runtime.mode) S.runtime.mode = (Number(S.runtime.cycle_target || 0) > 0) ? 'burst' : 'infinite';
    if (!S.runtime.next_run_at && S.runtime.auto_running) S.runtime.next_run_at = new Date().toISOString();
    if (S.runtime.auto_running && !S.runtime.cycle_started_at) S.runtime.cycle_started_at = C.isoNow();
  }
  function startInfinite() {
    var s = settingsFromInputs();
    if (s.interval_seconds <= 3) {           // 24시간 상시 기본 간격 권장: 5분
      if ($('inInterval')) $('inInterval').value = 300;
      s = settingsFromInputs();
      toast('🟢 24시간 상시 가동은 5분 간격을 권장 — 5분으로 맞췄어요 (위 빠른 간격에서 변경 가능)', 3400);
    }
    S.settings = s; C.saveSettings(s);
    S.runtime.auto_running = true;
    S.runtime.mode = 'infinite';
    S.runtime.owner_id = TAB_ID; S.runtime.owner_at = C.isoNow();
    S.runtime.cycle_started_at = C.isoNow();
    S.runtime.cycle_done = 0;
    S.runtime.cycle_target = 0;
    S.runtime.next_run_at = new Date().toISOString();
    S.runtime.heartbeat_at = C.isoNow();
    C.saveRuntime(S.runtime);
    renderPresets(); renderProgress(); renderControlState();
    toast('🟢 24시간 상시 가동 시작 — 간격 ' + fmtInterval(s.interval_seconds) + ' · 첫 회차를 지금 실행합니다');
    if (S.runtime.wake_lock) requestWakeLock();
    checkAuto(true);
  }
  function startBurst() {
    var n = parseInt(($('inRuns') || {}).value, 10);
    if (!(n >= 1)) { toast('가동 횟수에 1 이상 숫자를 입력해 주세요 (예: 5 · 10 · 100 · 1000)'); return; }
    var s = settingsFromInputs();
    if (s.interval_seconds >= 300) {         // N회 연속은 기본 3초 고속 버스트
      if ($('inInterval')) $('inInterval').value = 3;
      s = settingsFromInputs();
      toast('🔁 ' + n + '회 연속 가동 — 고속 버스트를 위해 간격을 3초로 맞췄어요 (위 빠른 간격에서 변경 가능)', 3400);
    }
    S.settings = s; C.saveSettings(s);
    S.runtime.auto_running = true;
    S.runtime.mode = 'burst';
    S.runtime.owner_id = TAB_ID; S.runtime.owner_at = C.isoNow();
    S.runtime.cycle_started_at = C.isoNow();
    S.runtime.cycle_done = 0;
    S.runtime.cycle_target = n;
    S.runtime.next_run_at = new Date().toISOString();
    S.runtime.heartbeat_at = C.isoNow();
    C.saveRuntime(S.runtime);
    renderPresets(); renderProgress(); renderControlState();
    toast('🔁 ' + n + '회 연속 가동 시작 — 간격 ' + fmtInterval(s.interval_seconds) + ' · 완료되면 자동 정지합니다');
    if (S.runtime.wake_lock) requestWakeLock();
    checkAuto(true);
  }
  function pauseAuto(silent) {
    S.runtime.auto_running = false;
    S.runtime.next_run_at = null;
    C.saveRuntime(S.runtime);
    renderProgress(); renderControlState();
    if (!silent) toast('⏸ 일시정지 — 누적 횟수·포지션·자산곡선·설정은 그대로 보존됩니다');
  }
  function canRunAuto() {
    var rt = S.runtime || {};
    if (!rt.auto_running) return false;
    if (!rt.owner_id || rt.owner_id === TAB_ID) {
      if (!rt.owner_id) { rt.owner_id = TAB_ID; rt.owner_at = C.isoNow(); C.saveRuntime(rt); }
      return true;
    }
    // 다른 탭(앱/홈피)이 실행 중 — 그 탭 하트비트가 90초 이상 끊겼으면 이 탭이 인계(중복 실행 0)
    var hb = Date.parse(rt.heartbeat_at || rt.owner_at || 0) || 0;
    if (!hb || (Date.now() - hb > 90000)) {
      rt.owner_id = TAB_ID; rt.owner_at = C.isoNow(); rt.heartbeat_at = C.isoNow(); C.saveRuntime(rt);
      return true;
    }
    return false;
  }
  function checkAuto(fromStart) {
    if (!S.runtime.auto_running || S.busy) return;
    if (!canRunAuto()) return;
    var due = S.runtime.next_run_at ? Date.parse(S.runtime.next_run_at) : 0;
    if (!due || Date.now() >= due) runCycleNow('auto');
  }
  function runCycleNow(trigger) {
    if (S.busy) return Promise.resolve(null);
    if (!S.ledger) initLedger();
    S.busy = true;
    renderControlState();
    // 스냅샷 TTL: 장중 60초 · 장외/주말 10분 · 429 백오프 중이면 외부 호출 생략 · 수동 1회는 새로 받기
    var ttl = C.effectiveSnapshotTtlMs();
    var needFetch = !S.snapshot || !S.snapshot.quotes || !S.snapshot.quotes.length ||
      (ttl !== Infinity && (trigger === 'manual' || (Date.now() - (S.snapshotFetchedAt || 0) > ttl)));
    var p = needFetch ? loadSnapshot() : Promise.resolve(S.snapshot);
    return p.then(function () {
      if (!S.snapshot || !S.snapshot.quotes || !S.snapshot.quotes.length) {
        toast('시세 스냅샷이 아직 없습니다 — 잠시 후 다시 시도해 주세요(서버 엔진 첫 실행 후 생성)');
        return null;
      }
      var s = settingsFromInputs();
      S.settings = s; C.saveSettings(s);
      C.applySettingsToLedger(S.ledger, s);
      var rec = C.runCycle(S.ledger, S.snapshot, trigger === 'auto' ? 'pc-auto' : (trigger === 'manual' ? 'pc-manual' : 'pc'));
      C.saveLocalLedger(S.ledger);
      S.runtime.heartbeat_at = C.isoNow();
      S.runtime.last_trigger = C.isoNow();
      if (trigger === 'auto') {
        S.runtime.cycle_done = (Number(S.runtime.cycle_done) || 0) + 1;
        var iv = Math.max(2, Number(s.interval_seconds) || 300) * 1000;
        if (S.runtime.mode === 'burst' && S.runtime.cycle_target > 0 && S.runtime.cycle_done >= S.runtime.cycle_target) {
          S.runtime.auto_running = false;
          S.runtime.next_run_at = null;
          S.runtime.last_completed = { target: S.runtime.cycle_target, at: C.isoNow() };
          toast('✅ ' + S.runtime.cycle_target + '회 연속 가동 완료 — 누적 ' + (S.ledger.total_runs || 0) + '회 · 자동 정지 (원장은 그대로 보존)', 3600);
        } else {
          S.runtime.next_run_at = new Date(Date.now() + iv).toISOString();
        }
      }
      C.saveRuntime(S.runtime);
      renderAll();
      try { if (S.syncer) S.syncer.schedule('debounce'); } catch (eS) {}
      return rec;
    }).catch(function (e) {
      toast('실행 오류: ' + ((e && e.message) || e));
      return null;
    }).then(function (r) { S.busy = false; renderControlState(); return r; });
  }

  /* ── 렌더: KPI ─────────────────────────────────────────────────────── */
  function renderKpis() {
    var led = S.ledger || {};
    var pf = led.portfolio || {};
    if ($('kEquity')) $('kEquity').textContent = won(pf.equityKrw != null ? pf.equityKrw : led.capital_krw);
    if ($('kEquitySub')) $('kEquitySub').textContent = '현금 ' + won(pf.cashKrw) + ' · 투입 ' + (pf.exposurePct != null ? num(pf.exposurePct).toFixed(1) : '–') + '%';
    var pnlEl = $('kPnl');
    if (pnlEl) {
      pnlEl.textContent = pct(pf.netPnlPct, 2);
      pnlEl.className = signCls(pf.netPnlPct);
    }
    if ($('kPnlSub')) $('kPnlSub').textContent = (pf.netPnlKrw > 0 ? '+' : '') + won(pf.netPnlKrw != null ? pf.netPnlKrw : 0);
    if ($('kWin')) $('kWin').textContent = pf.winRatePct != null ? num(pf.winRatePct).toFixed(1) + '%' : '–';
    if ($('kWinSub')) $('kWinSub').textContent = '가상 청산 ' + (led.trades ? led.trades.length : 0) + '건';
    if ($('kMdd')) $('kMdd').textContent = (pf.mddPct != null ? num(pf.mddPct).toFixed(2) : '0.00') + '%';
    if ($('kDay')) $('kDay').textContent = C.dayNumberSinceStart() + '일차';
    if ($('kDaySub')) $('kDaySub').textContent = (led.start_date || C.START_DATE) + ' 시작 · 30일 추적';
    if ($('kRuns')) $('kRuns').textContent = (led.total_runs || 0) + '회';
    var tgt = num((led.settings || {}).target_runs);
    if ($('kRunsSub')) $('kRunsSub').textContent = (tgt && tgt > 0) ? ('목표 ' + tgt + '회') : '목표 무한(24시간 상시)';
  }

  /* ── 렌더: 원형 레이더 ─────────────────────────────────────────────── */
  var NODE_POS = [
    { id: 'MACRO', ko: '거시' }, { id: 'CHART', ko: '추세' }, { id: 'FLOW', ko: '수급·변동' },
    { id: 'TIMEMACHINE', ko: '교차검증' }, { id: 'RISK', ko: '리스크' }, { id: 'EXECUTOR', ko: '가상 집행' },
    { id: 'AUDITOR', ko: '성과 감사' }
  ];
  var VLABEL = { red: '통과', blue: '차단', gray: '관찰', idle: '대기', scan: '스캔' };

  function buildRadar() {
    if (S.nodesBuilt) return;
    var nodes = $('nodes'), links = $('links');
    if (!nodes || !links) return;
    var html = '', lhtml = '';
    NODE_POS.forEach(function (n, i) {
      var ang = (-90 + i * 360 / NODE_POS.length) * Math.PI / 180;
      var cx = 50 + 42 * Math.cos(ang), cy = 50 + 42 * Math.sin(ang);
      html += '<button type="button" class="node st-idle" data-node="' + n.id + '" style="left:' + cx.toFixed(2) + '%;top:' + cy.toFixed(2) + '%;" title="' + esc(n.id) + '">' +
        '<span class="dot"></span><span class="nm"><b>' + esc(n.id) + '</b><i>' + esc(n.ko) + '</i></span>' +
        '<span class="v">대기</span></button>';
      lhtml += '<line data-link="' + n.id + '" x1="' + (200 + 58 * Math.cos(ang)).toFixed(1) + '" y1="' + (200 + 58 * Math.sin(ang)).toFixed(1) +
        '" x2="' + (200 + 42 * 4 * Math.cos(ang)).toFixed(1) + '" y2="' + (200 + 42 * 4 * Math.sin(ang)).toFixed(1) + '"/>';
    });
    nodes.innerHTML = html;
    links.innerHTML = lhtml;
    S.nodesBuilt = true;
  }

  function renderRadar() {
    buildRadar();
    var led = S.ledger || {};
    var fr = led.last_radar;
    var pf = led.portfolio || {};
    if ($('coreEquity')) $('coreEquity').textContent = won(pf.equityKrw);
    if ($('corePnl')) { $('corePnl').textContent = pct(pf.netPnlPct, 2); $('corePnl').style.color = ''; $('corePnl').className = 'core-p ' + signCls(pf.netPnlPct); }
    var vote = $('coreVote');
    var roleMap = {};
    if (fr && fr.roles) fr.roles.forEach(function (r) { roleMap[r.id] = r; });
    NODE_POS.forEach(function (n) {
      var el = document.querySelector('#nodes [data-node="' + n.id + '"]');
      var ln = document.querySelector('#links [data-link="' + n.id + '"]');
      var r = roleMap[n.id];
      var st = r ? (r.state === 'red' ? 'red' : r.state === 'blue' ? 'blue' : 'gray') : 'idle';
      if (el) {
        el.className = 'node st-' + st;
        var v = el.querySelector('.v');
        if (v) v.textContent = r ? (VLABEL[st] + (r.score != null ? ' ' + Number(r.score).toFixed(0) : '')) : '대기';
        el.title = r ? (n.id + ' · ' + (r.headline || '')) : n.id;
      }
      if (ln) ln.setAttribute('class', 'st-' + st);
    });
    if (vote) {
      if (!fr) { vote.textContent = '합의 · 대기'; vote.className = 'core-vote'; }
      else {
        vote.textContent = '합의 · ' + (fr.verdictLabel || '중립') + ' ' + (fr.consensusScore != null ? Number(fr.consensusScore).toFixed(1) : '');
        vote.className = 'core-vote ' + (fr.verdict === 'red' ? 'v-red' : fr.verdict === 'blue' ? 'v-blue' : 'v-gray');
      }
    }
    var frFlow = !!(fr && (fr.source === 'dynamic_kr' || fr.source === 'dynamic_us'));
    if ($('focusLabel')) {
      $('focusLabel').textContent = fr && fr.symbol
        ? ('집중 후보 ' + (frFlow ? '🔥 수급TOP ' : '') + fr.name + ' ' + fr.symbol + ' · ' + (fr.verdictLabel || '') +
           (fr.volRatio != null ? ' · 거래량 배수 ' + Number(fr.volRatio).toFixed(2) + 'x' : ''))
        : '아직 스캔 기록 없음';
    }
    var cap = $('cap');
    if (cap) {
      if (!fr) cap.innerHTML = '아직 스캔 기록이 없습니다 — <b>⚡ 지금 1회 스캔</b>을 누르면 7역할 판정이 기록됩니다.';
      else {
        var bits = [];
        bits.push('관측 ' + (frFlow ? '<b class="flowtop-tx">🔥 수급TOP</b> ' : '') + '<b>' + esc(fr.name || '') + '</b> ' + esc(fr.symbol || '') + ' · 합의 <b>' + esc(fr.verdictLabel || '') + '</b>');
        if (frFlow) bits.push('수급 편입 <b>' + esc(fr.flowTag || '') + (fr.flowRank ? ' #' + esc(fr.flowRank) : '') + '</b>');
        if (fr.volRatio != null) bits.push('거래량 배수 <b>' + Number(fr.volRatio).toFixed(2) + 'x</b>');
        var eg = fr.entryGuide || {};
        if (eg.pullbackZone && eg.pullbackZone.low != null) bits.push('눌림 지지 ' + px(eg.pullbackZone.low, fr.market) + '~' + px(eg.pullbackZone.high, fr.market));
        if (eg.targetPrice != null) bits.push('상단 목표선 ' + px(eg.targetPrice, fr.market));
        if (eg.stopPrice != null) bits.push('하단 기준선 ' + px(eg.stopPrice, fr.market));
        var tm = fr.timemachine || {};
        if (tm.probTargetPct != null) bits.push('타임머신 상단 ' + pct(tm.probTargetPct, 2) + ' / 하단 ' + pct(tm.probLowerPct, 2));
        var dsCap = (S.snapshot && S.snapshot.dynamic_summary) || null;
        var dynCap = dsCap ? (' (고정 ' + (dsCap.base_count || 100) + ' + 동적 수급 KR ' + (dsCap.dynamic_kr || 0) + ' · US ' + (dsCap.dynamic_us || 0) + ')') : '';
        bits.push('스캔 ' + (fr.scanCount != null ? fr.scanCount : '–') + '종목' + dynCap + ' · 후보 ' + (fr.candidateCount != null ? fr.candidateCount : (led.candidates || []).length) + '종목 · 라운드 #' + (fr.run != null ? fr.run : (led.total_runs || '–')));
        bits.push('모드 <b>' + esc(strategyModeText({ strategy_mode: fr.strategyMode || (led.settings || {}).strategy_mode })) + '</b>');
        bits.push('기준 ' + esc(fr.at || '–'));
        cap.innerHTML = bits.join(' · ');
      }
    }
    renderDynamic();
  }

  /* ── 렌더: 동적 수급 배지·칩 (스냅샷 dynamic_summary 기준 · 정직 표기) ── */
  function renderDynamic() {
    var badge = $('dynBadge'), chips = $('dynChips');
    var snap = S.snapshot || {};
    var ds = snap.dynamic_summary || null;
    var led = S.ledger || {};
    var fr = led.last_radar || {};
    var total = (snap.quotes && snap.quotes.length) || fr.scanCount || 0;
    if (badge) {
      if (!ds) {
        badge.innerHTML = total ? ('📊 <b>스캔 ' + total + '종목</b> · 준실시간(15분 Actions 기준)') : '📊 스캔 종목 불러오는 중…';
      } else {
        var ss = ds.sources_status || {};
        var stK = ss.kr || 'fallback', stU = ss.us || 'fallback';
        var fb = (stK !== 'ok' || stU !== 'ok') ? (' · ⚠ 폴백 KR ' + esc(stK) + ' / US ' + esc(stU) + ' (실패 시장 동적 슬롯 건너뜀 · 코어 100 정상)') : '';
        badge.innerHTML = '📊 <b>스캔 ' + total + '종목</b> (고정 ' + esc(ds.base_count || 100) + ' + 동적 수급 KR ' + esc(ds.dynamic_kr || 0) + ' · US ' + esc(ds.dynamic_us || 0) + ')' +
          ' · <b>준실시간(15분 Actions 기준)</b>' + fb;
      }
    }
    if (chips) {
      var list = (ds && ds.dynamic_symbols) || [];
      if (!list.length) chips.innerHTML = '';
      else {
        chips.innerHTML = '<span class="dyn-k">오늘 동적 편입 ' + list.length + '종목</span>' + list.map(function (d) {
          var us = d.market === 'US';
          return '<span class="chip dyn ' + (us ? 'us' : 'kr') + '" title="' + esc((d.symbol || '') + ' · ' + (d.source || '') + (d.fallback ? ' · 직전 스냅샷 폴백' : '')) + '">' +
            (us ? '🇺🇸' : '🇰🇷') + ' ' + esc(d.name || d.symbol) + ' <i>' + esc(d.flow_tag || '') + (d.flow_rank ? ' #' + d.flow_rank : '') + '</i></span>';
        }).join('');
      }
    }
  }

  /* ── 렌더: 자산곡선 ─────────────────────────────────────────────────── */
  function renderChart() {
    var box = $('equityChart'); if (!box) return;
    var led = S.ledger || {};
    var curve = (led.equity_curve || []).map(function (e) { return { v: num(e.equityKrw), at: e.at }; }).filter(function (e) { return e.v != null; });
    var capital = num(led.capital_krw) || C.CAPITAL_KRW;
    if (!curve.length) {
      box.innerHTML = '<div class="empty">아직 자산곡선이 없습니다 — ⚡ 지금 1회 스캔을 실행하면 회차별 가상 자산이 누적됩니다.</div>';
      if ($('chartNote')) $('chartNote').textContent = '기록 0회';
      return;
    }
    // 최대 240개로 균등 샘플링
    var pts = curve;
    if (pts.length > 240) {
      var out = [], step = (pts.length - 1) / 239;
      for (var i = 0; i < 240; i++) out.push(pts[Math.round(i * step)]);
      pts = out;
    }
    var W = 1200, H = 260, padL = 64, padR = 16, padT = 14, padB = 26;
    var vals = pts.map(function (p) { return p.v; }).concat([capital]);
    var mn = Math.min.apply(null, vals), mx = Math.max.apply(null, vals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var span = mx - mn;
    mn -= span * 0.08; mx += span * 0.08;
    function X(i) { return padL + (W - padL - padR) * (pts.length <= 1 ? 0.5 : i / (pts.length - 1)); }
    function Y(v) { return padT + (H - padT - padB) * (1 - (v - mn) / (mx - mn)); }
    var last = pts[pts.length - 1].v;
    var color = last >= capital ? 'var(--up)' : 'var(--down)';
    var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(p.v).toFixed(1); }).join(' ');
    var area = d + ' L' + X(pts.length - 1).toFixed(1) + ' ' + (H - padB) + ' L' + X(0).toFixed(1) + ' ' + (H - padB) + ' Z';
    var grid = '';
    for (var g = 0; g <= 4; g++) {
      var vv = mn + (mx - mn) * g / 4, yy = Y(vv).toFixed(1);
      grid += '<line class="grid" x1="' + padL + '" y1="' + yy + '" x2="' + (W - padR) + '" y2="' + yy + '"/>' +
        '<text x="' + (padL - 6) + '" y="' + (Number(yy) + 3.5) + '" text-anchor="end">' + Math.round(vv).toLocaleString('ko-KR') + '</text>';
    }
    var baseY = Y(capital).toFixed(1);
    var xl = '';
    var tickIdx = pts.length <= 2 ? [0, pts.length - 1] : [0, Math.floor((pts.length - 1) / 3), Math.floor((pts.length - 1) * 2 / 3), pts.length - 1];
    tickIdx.forEach(function (ix, k) {
      if (k > 0 && ix === tickIdx[k - 1]) return;
      xl += '<text x="' + X(ix).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="' + (ix === 0 ? 'start' : ix === pts.length - 1 ? 'end' : 'middle') + '">' + esc(mmddhhmm(pts[ix].at)) + '</text>';
    });
    var dots = '';
    if (pts.length <= 60) pts.forEach(function (p, i) { dots += '<circle cx="' + X(i).toFixed(1) + '" cy="' + Y(p.v).toFixed(1) + '" r="2" fill="' + color + '"/>'; });
    box.innerHTML = '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="가상 자산곡선">' +
      grid +
      '<line class="base" x1="' + padL + '" y1="' + baseY + '" x2="' + (W - padR) + '" y2="' + baseY + '"/>' +
      '<text x="' + (W - padR) + '" y="' + (Number(baseY) - 4) + '" text-anchor="end">기준 ' + Math.round(capital).toLocaleString('ko-KR') + '원</text>' +
      '<path d="' + area + '" fill="' + color + '" opacity="0.10"/>' +
      '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>' +
      dots + xl +
      '<circle cx="' + X(pts.length - 1).toFixed(1) + '" cy="' + Y(last).toFixed(1) + '" r="3.4" fill="' + color + '"/>' +
      '</svg>';
    if ($('chartNote')) $('chartNote').textContent = '기록 ' + curve.length + '회차 · 최근 ' + won(last) + ' (' + pct(led.portfolio ? led.portfolio.netPnlPct : null, 2) + ') · 최고 ' + won(Math.max.apply(null, vals)) + ' / 최저 ' + won(Math.min.apply(null, vals));
  }

  /* ── 렌더: 보유 포지션 ─────────────────────────────────────────────── */
  function renderPositions() {
    var box = $('posList'); if (!box) return;
    var led = S.ledger || {};
    var poss = led.positions || [];
    if ($('posCount')) $('posCount').textContent = poss.length + ' / ' + ((led.portfolio || {}).maxPositions || (led.settings || {}).candidate_count || 6) + '건';
    if (!poss.length) { box.innerHTML = '<div class="empty">보유 가상 포지션 0건 — 가상 원장 ' + won(led.capital_krw) + ' 대기 중</div>'; return; }
    var rows = poss.map(function (p) {
      var mk = p.market === 'US' ? 'US' : 'KR';
      var up = num(p.unrealPct);
      var tgt = p.targetPx != null ? px(p.targetPx, mk) : px(p.takePxKrw, 'KR');
      var stp = p.stopPx != null ? px(p.stopPx, mk) : px(p.stopPxKrw, 'KR');
      var pv = num(p.lastPxKrw != null ? p.lastPxKrw : null);
      return '<tr>' +
        '<td><span class="chip kind">' + esc(p.kind || '후보') + '</span> <b>' + esc(p.name || '') + '</b> <span class="code" style="color:var(--tx3);font-size:11px">' + esc(p.code || p.symbol || '') + '</span></td>' +
        '<td class="num">' + esc(p.qty) + '주</td>' +
        '<td class="num">' + px(p.entryPx, mk) + '</td>' +
        '<td class="num">' + px(p.lastPx != null ? p.lastPx : p.entryPx, mk) + '</td>' +
        '<td class="num ' + signCls(up) + '"><b>' + pct(up, 2) + '</b></td>' +
        '<td class="num">' + (pv != null ? won(pv) : '–') + '</td>' +
        '<td class="num" style="color:var(--up)">' + tgt + '</td>' +
        '<td class="num" style="color:var(--down)">' + stp + '</td>' +
        '<td class="num">#' + esc(p.entryRound || '–') + '</td>' +
        '</tr>';
    }).join('');
    box.innerHTML = '<table class="tbl"><thead><tr><th>종목 · 유형</th><th class="num">수량</th><th class="num">진입가</th><th class="num">현재가</th><th class="num">가상 수익률</th><th class="num">평가액</th><th class="num">상단 목표선</th><th class="num">하단 기준선</th><th class="num">진입 회차</th></tr></thead><tbody>' + rows + '</tbody></table>';
  }

  /* ── 렌더: 체결 로그 ───────────────────────────────────────────────── */
  function renderTrades() {
    var box = $('tradeList'); if (!box) return;
    var led = S.ledger || {};
    var trades = (led.trades || []).slice().reverse();
    if ($('tradeCount')) $('tradeCount').textContent = trades.length + '건';
    if (!trades.length) { box.innerHTML = '<div class="empty">아직 가상 청산(체결) 기록이 없습니다 — 보유 포지션이 상단 목표·하단 기준·고점 대비 추적에 도달하면 다음 회차에 가상 청산됩니다.</div>'; return; }
    var rows = trades.slice(0, 40).map(function (t) {
      var mk = t.market === 'US' ? 'US' : 'KR';
      var c = signCls(t.netPnlPct);
      return '<tr>' +
        '<td><b>' + esc(t.name || '') + '</b> <span style="color:var(--tx3);font-size:11px">' + esc(t.code || '') + '</span></td>' +
        '<td>' + px(t.entryPx, mk) + ' → ' + px(t.exitPx, mk) + '</td>' +
        '<td class="num ' + c + '"><b>' + pct(t.netPnlPct, 2) + '</b></td>' +
        '<td class="num ' + c + '">' + (num(t.netPnlKrw) > 0 ? '+' : '') + won(t.netPnlKrw) + '</td>' +
        '<td>' + esc(t.reason || '') + '</td>' +
        '<td class="num">#' + esc(t.entryRound) + '→#' + esc(t.exitRound) + ' (' + esc(t.holdRuns != null ? t.holdRuns : '–') + '회)</td>' +
        '<td class="num">' + esc(mmddhhmm(t.exitAt)) + '</td>' +
        '</tr>';
    }).join('');
    box.innerHTML = '<table class="tbl"><thead><tr><th>종목</th><th>진입 → 청산</th><th class="num">수익률</th><th class="num">가상 손익</th><th>사유</th><th class="num">회차</th><th class="num">청산 시각</th></tr></thead><tbody>' + rows + '</tbody></table>';
  }

  /* ── 렌더: 후보 카드 ───────────────────────────────────────────────── */
  function renderCandidates() {
    var box = $('candList'); if (!box) return;
    var led = S.ledger || {};
    var cands = led.candidates || [];
    if ($('candAt')) $('candAt').textContent = led.last_radar && led.last_radar.at ? ('기준 ' + mmddhhmm(led.last_radar.at)) : '–';
    if (!cands.length) { box.innerHTML = '<div class="empty">아직 후보 판정이 없습니다.</div>'; return; }
    box.innerHTML = cands.map(function (c) {
      var mk = c.market === 'US' ? 'US' : 'KR';
      var tm = c.timemachine || {};
      var pt = Number(tm.probTargetPct || 0), pl = Number(tm.probLowerPct || 0), tot = pt + pl;
      var wUp = tot > 0 ? (pt / tot * 100) : 50;
      var vcls = c.verdict === 'red' ? 'red' : c.verdict === 'blue' ? 'blue' : 'gray';
      var roles = (c.roles || []).map(function (r) { return r.id + ' ' + (r.state === 'red' ? '빨강' : r.state === 'blue' ? '파랑' : '중립'); }).join(' · ');
      var eg = c.entryGuide || {};
      var isFlow = (c.source === 'dynamic_kr' || c.source === 'dynamic_us');
      return '<article class="cand' + (c.entered ? ' entered' : '') + (isFlow ? ' flow' : '') + '">' +
        '<div class="cand-top">' + (isFlow ? '<span class="chip flowtop">🔥 수급TOP' + (c.flowTag ? ' · ' + esc(c.flowTag) : '') + (c.flowRank ? ' #' + esc(c.flowRank) : '') + '</span>' : '') +
          '<span class="chip kind">' + esc(c.kind || '후보') + '</span><b>' + esc(c.name || '') + '</b>' +
          '<span class="code">' + esc(c.symbol || '') + ' · ' + (mk === 'US' ? '미국' : '한국') + '</span>' +
          '<span class="px ' + signCls(c.changePct) + '">' + pct(c.changePct, 2) + '</span></div>' +
        '<div class="cand-meta"><span class="chip ' + vcls + '">7역할 ' + esc(c.verdictLabel || '') + ' ' + (c.consensusScore != null ? Number(c.consensusScore).toFixed(1) : '–') + '</span>' +
          '<span>빨강 ' + ((c.votes || {}).red || 0) + ' · 파랑 ' + ((c.votes || {}).blue || 0) + ' · 중립 ' + ((c.votes || {}).gray || 0) + '</span>' +
          '<span>' + px(c.price, mk) + '</span></div>' +
        '<div class="tmbar"><i class="up" style="width:' + wUp.toFixed(1) + '%"></i><i class="down" style="width:' + (100 - wUp).toFixed(1) + '%"></i></div>' +
        '<div class="cand-meta"><span>타임머신 상단 <b class="up">' + pct(tm.probTargetPct, 2) + '</b></span><span>하단 <b class="down">' + pct(tm.probLowerPct, 2) + '</b></span>' +
          '<span>거래량 배수 <b>' + (c.volRatio != null ? Number(c.volRatio).toFixed(2) : '–') + 'x</b></span>' +
          '<span>정렬점수 <b>' + (c.scanScore != null ? Number(c.scanScore).toFixed(1) : '–') + '</b></span></div>' +
        '<div class="cand-meta"><span>지지 ' + px((eg.pullbackZone || {}).low, mk) + '~' + px((eg.pullbackZone || {}).high, mk) + '</span><span>목표 ' + px(eg.targetPrice, mk) + '</span><span>기준 ' + px(eg.stopPrice, mk) + '</span></div>' +
        '<div class="cand-meta"><span>' + esc(roles) + '</span></div>' +
        '<div class="cand-act ' + (c.entered ? 'ok' : 'no') + '">' + (c.entered ? '✅ ' : '⏸ ') + esc(c.actionLabel || '') + (c.reason ? ' — ' + esc(c.reason) : '') + '</div>' +
        '</article>';
    }).join('');
  }

  /* ── 렌더: 실행 로그 ───────────────────────────────────────────────── */
  function renderRunLog() {
    var box = $('runList'); if (!box) return;
    var led = S.ledger || {};
    var logs = (led.run_log || []).slice().reverse().slice(0, 60);
    if ($('runLogAt')) $('runLogAt').textContent = led.last_run_at ? ('최근 ' + mmddhhmm(led.last_run_at) + ' · ' + (led.last_run_status || '–')) : '–';
    if (!logs.length) { box.innerHTML = '<div class="empty">아직 실행 기록이 없습니다.</div>'; return; }
    box.innerHTML = logs.map(function (r) {
      var fresh = r.data_freshness || '–';
      var t = '스캔 ' + (r.scanCount || 0) + ' · 후보 ' + (r.candidates || 0) + ' · 진입 ' + (r.entered || 0) + ' · 청산 ' + (r.exited || 0) + ' · ' + (r.source || '') + (r.strategy === 'balanced' ? ' · 균형' : ' · ⚡단타수급') + (r.status === 'stale' ? ' · STALE(변동 없음)' : '');
      return '<div class="runrow"><span class="rno">#' + esc(r.run) + '</span><span class="rat">' + esc(mmddhhmm(r.at)) + '</span>' +
        '<span class="rtx" title="' + esc(t) + '">' + esc(t) + '</span>' +
        '<span class="req ' + signCls(r.pnlPct) + '">' + won(r.equityKrw) + ' (' + pct(r.pnlPct, 2) + ')</span></div>';
    }).join('');
  }

  /* ── 렌더: 진행 현황 ───────────────────────────────────────────────── */
  function countdownText(rt) {
    if (!rt.auto_running || !rt.next_run_at) return '다음까지 –';
    var remain = Math.max(0, Math.round((Date.parse(rt.next_run_at) - Date.now()) / 1000));
    if (remain < 60) return '다음까지 ' + remain + '초';
    return '다음까지 ' + pad2(Math.floor(remain / 60)) + ':' + pad2(remain % 60);
  }
  function renderProgress() {
    var led = S.ledger || {};
    var s = S.settings || {};
    var rt = S.runtime || {};
    var total = led.total_runs || 0;
    var bar = $('pbar');
    var wrap = $('pbarWrap') || (bar && bar.parentElement);
    var txt;
    if (rt.auto_running && rt.mode === 'burst') {
      var tgt = Math.max(1, Number(rt.cycle_target) || 0);
      var done = Math.min(tgt, Number(rt.cycle_done) || 0);
      txt = '🔁 ' + tgt + '회 연속 진행 중: ' + done + ' / ' + tgt + '회 · 누적 ' + total + '회';
      if (wrap) wrap.className = 'bar';
      if (bar) bar.style.width = Math.min(100, done / tgt * 100) + '%';
    } else if (rt.auto_running) {
      txt = '🟢 24시간 상시 중 · 누적 ' + total + '회';
      if (wrap) wrap.className = 'bar inf';
      if (bar) bar.style.width = '35%';
    } else {
      txt = '⏸ 정지 · 누적 ' + total + '회';
      if (rt.last_completed) txt += ' · ✅ 최근 ' + rt.last_completed.target + '회 연속 완료(' + hhmm(rt.last_completed.at) + ')';
      if (wrap) wrap.className = 'bar';
      if (bar) bar.style.width = '0%';
    }
    if ($('pCount')) $('pCount').textContent = txt;
    if ($('pNext')) $('pNext').textContent = countdownText(rt);
    if ($('pDay')) $('pDay').textContent = '가동 ' + C.dayNumberSinceStart() + '일차 (' + (led.start_date || C.START_DATE) + ' 시작 · 30일 성과 추적 중)';
    if ($('pBeat')) $('pBeat').textContent = '최근 하트비트 ' + (rt.heartbeat_at ? hhmm(rt.heartbeat_at) : '–');
    if ($('pState')) $('pState').textContent = '가동 상태: ' + (rt.auto_running ? (rt.mode === 'burst' ? '🔁 N회 연속' : '🟢 24시간 상시') : '⏸ 정지') + (rt.last_trigger ? ' · 최근 실행 ' + hhmm(rt.last_trigger) : '');
    if ($('pSnap')) {
      var age = S.snapshotFetchedAt ? Math.max(0, Math.round((Date.now() - S.snapshotFetchedAt) / 1000)) : null;
      var bo = 0; try { bo = C.backoffRemainSec(); } catch (eB) {}
      var boTx = bo > 0 ? (' · ⏳ 429 백오프 ' + bo + '초 대기') : '';
      $('pSnap').textContent = (S.snapshot && S.snapshot.at ? ('스냅샷 ' + mmddhhmm(S.snapshot.at) + ' · ' + (S.snapshot.data_freshness || '') + (age != null ? ' · 캐시 ' + age + '초' : '')) : '스냅샷 –') + boTx;
    }
    if ($('bBeat')) $('bBeat').textContent = '하트비트 ' + (rt.heartbeat_at ? hhmm(rt.heartbeat_at) : '–');
  }
  function renderControlState() {
    var rt = S.runtime || {};
    var bStart = $('btnStart'), bBurst = $('btnBurst'), bPause = $('btnPause'), bOnce = $('btnOnce');
    if (bStart) bStart.textContent = (rt.auto_running && rt.mode !== 'burst') ? '🟢 24시간 상시 가동 중' : '🟢 24시간 상시 가동';
    if (bBurst) {
      var n = parseInt(($('inRuns') || {}).value, 10);
      if (rt.auto_running && rt.mode === 'burst') bBurst.textContent = '🔁 ' + (rt.cycle_done || 0) + ' / ' + rt.cycle_target + '회 진행 중';
      else bBurst.textContent = (n >= 1) ? ('🔁 ' + n + '회 연속 가동') : '🔁 N회 연속 가동 (횟수 입력)';
    }
    if (bPause) bPause.disabled = !rt.auto_running;
    if (bOnce) { bOnce.disabled = S.busy; bOnce.textContent = S.busy ? '⏳ 스캔 중…' : '⚡ 지금 1회 스캔'; }
    if ($('btnWake')) {
      $('btnWake').textContent = '💡 화면 꺼짐 방지: ' + (rt.wake_lock ? (S.wakeLock ? 'ON' : 'ON(대기)') : 'OFF');
      $('btnWake').classList.toggle('on', !!rt.wake_lock);
    }
  }
  function renderHeader() {
    var led = S.ledger || {};
    var srv = S.serverLedger || {};
    if ($('subCapital')) $('subCapital').textContent = capKo(Number(led.capital_krw) || C.CAPITAL_KRW);
    if ($('bFresh')) {
      var f = (S.snapshot && S.snapshot.data_freshness) || led.data_freshness || 'UNKNOWN';
      $('bFresh').textContent = '신선도 ' + f + (S.snapshot && S.snapshot.at ? ' · ' + hhmm(S.snapshot.at) : '');
      $('bFresh').className = 'badge ' + (f === 'LIVE' ? 'live' : (f === 'STALE' ? 'stale' : 'warn'));
    }
    var ses = marketSession();
    if ($('bSess')) { $('bSess').textContent = ses.label; $('bSess').className = 'badge' + (ses.open ? ' live' : ''); }
  }
  function renderServer() {
    renderServerCompare();
    var box = $('srvBody'); if (!box) return;
    var srv = S.serverLedger;
    if (!srv) {
      if ($('srvBadge')) $('srvBadge').textContent = '불러오기 실패(오프라인)';
      box.innerHTML = '<div class="empty">서버 원장을 불러오지 못했습니다 — 인터넷 연결 후 <b>🔄 서버 원장 새로고침</b>을 눌러 주세요. (PC 로컬 원장은 그대로 동작합니다)</div>';
      return;
    }
    var pf = srv.portfolio || {};
    if ($('srvBadge')) $('srvBadge').textContent = '누적 ' + (srv.total_runs || 0) + '회 · 최근 ' + mmddhhmm(srv.last_run_at) + ' · ' + (srv.last_run_status || '–');
    box.innerHTML = '<div class="srv-grid">' +
      '<div class="srv-k"><em>서버 원장 누적</em><b>' + (srv.total_runs || 0) + '회</b></div>' +
      '<div class="srv-k"><em>가상 자산</em><b>' + won(pf.equityKrw) + '</b></div>' +
      '<div class="srv-k"><em>누적 수익률</em><b class="' + signCls(pf.netPnlPct) + '">' + pct(pf.netPnlPct, 2) + '</b></div>' +
      '<div class="srv-k"><em>보유 · 청산</em><b>' + (pf.positionsCount || 0) + ' / ' + (srv.trades ? srv.trades.length : 0) + '</b></div>' +
      '</div>' +
      '<div class="srv-note">서버 원장은 GitHub Actions 독립 엔진이 15분 오프셋(:07·:22·:37·:52)마다 자동으로 쌓습니다(원장 설정 간격 ' + esc((srv.settings || {}).interval_minutes || 30) + '분 · 목표 ' + ((srv.settings || {}).target_runs || 0) + '회 · ' + esc((srv.settings || {}).market_scope || 'ALL') + '). ' +
      '이 기기 원장(위 대시보드)과 별개로 누적되며, 서로 영향을 주지 않습니다.</div>';
  }

  /* ── 서버 원장 vs 이 기기 화면 비교 + 원클릭 서버 원장 불러오기(백업 후) ── */
  function renderServerCompare() {
    var box = $('srvCompare'); if (!box) return;
    var srv = S.serverLedger, loc = S.ledger;
    if (!srv || !loc) { box.innerHTML = ''; box.className = 'srv-compare'; return; }
    var srvRuns = Number(srv.total_runs) || 0, locRuns = Number(loc.total_runs) || 0;
    var srvCap = Math.round(Number(srv.capital_krw) || 0), locCap = Math.round(Number(loc.capital_krw) || 0);
    var spf = srv.portfolio || {}, lpf = loc.portfolio || {};
    var diff = (srvRuns !== locRuns) || (srvCap !== locCap);
    box.className = 'srv-compare ' + (diff ? 'diff' : 'same');
    box.innerHTML =
      '<div class="cmp-row"><span class="cmp-k">🛰️ 서버 원장</span><b>' + srvRuns + '회 · ' + capKo(srvCap) + '</b>' +
        '<small>' + won(spf.equityKrw) + ' · ' + pct(spf.netPnlPct, 2) + ' · ' + mmddhhmm(srv.last_run_at || srv.updated_at) + '</small></div>' +
      '<div class="cmp-row"><span class="cmp-k">📱 이 기기 화면</span><b>' + locRuns + '회 · ' + capKo(locCap) + '</b>' +
        '<small>' + won(lpf.equityKrw) + ' · ' + pct(lpf.netPnlPct, 2) + ' · ' + mmddhhmm(loc.last_run_at || loc.updated_at) + '</small></div>' +
      (diff
        ? '<div class="cmp-msg">⚠️ <b>서버 원장과 이 기기 화면이 다릅니다</b> — 이 기기 원장은 이 브라우저(localStorage)에만 저장된 별도 원장입니다. ' +
          '<button type="button" class="btn gold sm" id="btnAdoptServer">⬇ 서버 원장 불러오기 (이 기기 원장 백업 후)</button> — 누르면 이 기기 원장을 <b>JSON 백업으로 먼저 내려받은 뒤</b> 서버 원장으로 맞춥니다(서버 원장은 변경되지 않음).</div>'
        : '<div class="cmp-msg ok">✅ 서버 원장과 이 기기 화면이 같습니다 (' + locRuns + '회 · ' + capKo(locCap) + ')</div>');
    if ($('btnAdoptServer')) $('btnAdoptServer').addEventListener('click', adoptServerLedgerNow);
  }
  function adoptServerLedgerNow() {
    var srv = S.serverLedger;
    if (!srv || !srv.schema) { toast('서버 원장을 아직 불러오지 못했습니다 — [🔄 서버 원장 새로고침] 후 다시 눌러 주세요'); return; }
    var loc = S.ledger || {};
    var msg = '⚠️ 이 기기의 로컬 원장(' + (Number(loc.total_runs) || 0) + '회 · ' + capKo(Math.round(Number(loc.capital_krw) || 0)) + ')을 ' +
      '서버 원장(' + (Number(srv.total_runs) || 0) + '회 · ' + capKo(Math.round(Number(srv.capital_krw) || 0)) + ')으로 불러올까요?\n\n' +
      '· 이 기기의 포지션·체결·자산곡선·설정이 서버 원장 내용으로 교체됩니다.\n' +
      '· 교체 전 이 기기의 현재 원장은 JSON 백업으로 자동 내려받습니다.\n' +
      '· GitHub 의 서버 원장(data/ledger.json)은 변경되지 않습니다.';
    if (!window.confirm(msg)) return;
    backupJson();
    C.fetchServerLedger().then(function (fresh) {
      if (!fresh || !fresh.schema) throw new Error('서버 원장 형식이 아닙니다');
      S.serverLedger = fresh;
      applyRemoteLedger(fresh);
      renderServer();
      toast('⬇ 서버 원장(' + (Number(fresh.total_runs) || 0) + '회 · ' + capKo(Math.round(Number(fresh.capital_krw) || 0)) + ')을 이 기기 화면으로 불러왔습니다 — 직전 이 기기 원장은 JSON 백업으로 내려받음', 4200);
    }).catch(function (e) {
      toast('서버 원장 불러오기 실패: ' + ((e && e.message) || e) + ' — [🔄 서버 원장 새로고침] 후 다시 시도해 주세요', 3600);
    });
  }

  function renderCapGauge() {
    var box = $('capGauge'); if (!box) return;
    var used = 0;
    try {
      used = C.jsonBytes(S.ledger || {}) + C.jsonBytes(S.settings || {}) + C.jsonBytes(S.runtime || {}) +
        C.jsonBytes(C.lsGet(SNAP_CACHE_KEY, null) || {});
    } catch (e) { used = 0; }
    var limit = 5000 * 1024;   // localStorage 5MB
    var ratio = Math.min(1, used / limit);
    var pctv = Math.round(ratio * 1000) / 10;
    if ($('capBar')) $('capBar').style.width = Math.max(1, ratio * 100) + '%';
    box.classList.toggle('warn', ratio >= C.CAPS.WARN_RATIO);
    if ($('capTx')) $('capTx').textContent = '용량 안전: ' + (used / 1024).toFixed(1) + ' KB / 5,000 KB (' + pctv.toFixed(1) + '%) · 자동 압축 ON · 365일/525,600회 무제한 · 429 백오프 ON';
  }
  function renderAll() {
    renderKpis(); renderRadar(); renderChart(); renderPositions(); renderTrades();
    renderCandidates(); renderRunLog(); renderProgress(); renderControlState(); renderHeader();
    renderPresets(); renderCapNote(); renderCapGauge(); renderServerCompare();
  }

  /* ── Wake Lock (화면 꺼짐/절전 방지) ───────────────────────────────── */
  function requestWakeLock() {
    if (!('wakeLock' in navigator)) { toast('이 브라우저는 화면 꺼짐 방지(Wake Lock)를 지원하지 않습니다 — 크롬/엣지 최신 버전을 권장합니다'); return; }
    navigator.wakeLock.request('screen').then(function (wl) {
      S.wakeLock = wl;
      wl.addEventListener('release', function () { S.wakeLock = null; renderControlState(); });
      renderControlState();
      toast('💡 화면 꺼짐 방지 ON — 이 탭이 열려 있는 동안 PC 화면이 잠들지 않습니다');
    }).catch(function (e) {
      toast('화면 꺼짐 방지 요청 실패: ' + ((e && e.message) || '브라우저가 거부'));
    });
  }
  function releaseWakeLock() {
    if (S.wakeLock) { try { S.wakeLock.release(); } catch (e) {} S.wakeLock = null; }
  }
  function toggleWake() {
    S.runtime.wake_lock = !S.runtime.wake_lock;
    C.saveRuntime(S.runtime);
    if (S.runtime.wake_lock) requestWakeLock(); else { releaseWakeLock(); toast('💡 화면 꺼짐 방지 OFF'); }
    renderControlState();
  }

  /* ── 백업 / 복원 / CSV / 초기화 ─────────────────────────────────────── */
  function downloadFile(name, text, mime) {
    try {
      var blob = new Blob([text], { type: mime || 'application/json;charset=utf-8' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 800);
      return true;
    } catch (e) { toast('다운로드 실패: ' + ((e && e.message) || e)); return false; }
  }
  function stamp() {
    var d = new Date(Date.now() + 9 * 3600 * 1000);
    return d.getUTCFullYear() + pad2(d.getUTCMonth() + 1) + pad2(d.getUTCDate()) + '-' + pad2(d.getUTCHours()) + pad2(d.getUTCMinutes()) + pad2(d.getUTCSeconds());
  }
  function backupJson() {
    downloadFile('donjul_radar_ledger_' + stamp() + '.json', JSON.stringify(S.ledger, null, 1), 'application/json;charset=utf-8');
    toast('⬇ 로컬 원장 JSON 백업을 내려받았습니다');
  }
  function exportCsv() {
    var trades = (S.ledger && S.ledger.trades) || [];
    if (!trades.length) { toast('내보낼 체결 기록이 아직 없습니다'); return; }
    var head = ['run','id','code','name','market','qty','entryPx','exitPx','entryPxKrw','exitPxKrw','entryAt','exitAt','entryRound','exitRound','holdRuns','netPnlPct','netPnlKrw','result','reason'];
    var lines = [head.join(',')];
    trades.forEach(function (t) {
      lines.push(head.map(function (k) {
        var v = t[k]; if (v == null) return '';
        var s = String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
      }).join(','));
    });
    downloadFile('donjul_radar_trades_' + stamp() + '.csv', '\ufeff' + lines.join('\n'), 'text/csv;charset=utf-8');
    toast('⬇ 거래 로그 CSV(' + trades.length + '건)를 내보냈습니다');
  }
  function restoreFromFile(file) {
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var led = JSON.parse(String(reader.result));
        if (!led || led.schema !== C.SCHEMA_LEDGER) throw new Error('원장 스키마가 아닙니다');
        if (!window.confirm('이 JSON 백업으로 PC 로컬 원장을 복원할까요?\n(복원 전 현재 원장은 자동으로 JSON 백업을 내려받습니다)')) return;
        backupJson();
        S.ledger = C.normalizeLedger(led);
        C.applySettingsToLedger(S.ledger, S.settings);
        C.saveLocalLedger(S.ledger);
        renderAll();
        toast('⬆ 복원 완료 — 누적 ' + (S.ledger.total_runs || 0) + '회 원장을 불러왔습니다');
        pushSync('now');
      } catch (e) { toast('복원 실패: ' + ((e && e.message) || e)); }
    };
    reader.readAsText(file);
  }
  function resetLedger() {
    var capNow = Math.round(Number(((S.settings || {}).capital_krw) || 10000000));
    if (!window.confirm('⚠️ 정말 가상 원장을 초기화할까요? (1/2)\n\n누적 횟수·포지션·체결 로그·자산곡선이 모두 새로 시작됩니다.\n복원용 JSON 백업을 자동으로 내려받습니다.')) return;
    if (!window.confirm('⚠️ 마지막 확인입니다. (2/2)\n가상 원장을 현재 시작 자본금 ' + won(capNow) + ' (' + capKo(capNow) + ') · 0회 · 수익률 0.00%로 초기화합니다. 계속할까요?')) return;
    backupJson();
    S.ledger = C.resetLedgerWithCapital(S.settings, S.ledger || null);
    C.saveLocalLedger(S.ledger);
    renderAll();
    toast('🗑 가상 원장을 초기화했습니다 — ' + capKo(capNow) + ' · 0회 · 0.00% (백업 JSON 내려받음)');
    pushSync('now');
  }

  /* ── 이벤트 바인딩 ─────────────────────────────────────────────────── */
  function bind() {
    ['inRuns', 'inInterval', 'inMarket', 'inPick', 'inUpper', 'inLower', 'inTrail', 'inCapital', 'inOrderMode', 'inOrderAmount', 'inOrderPct'].forEach(function (id) {
      var el = $(id); if (!el) return;
      el.addEventListener('change', onSettingsChanged);
      el.addEventListener('input', function () { clearTimeout(S._sT); S._sT = setTimeout(onSettingsChanged, 250); });
    });
    if ($('inRuns')) $('inRuns').addEventListener('input', function () { renderControlState(); });
    if ($('btnStart')) $('btnStart').addEventListener('click', startInfinite);
    if ($('btnBurst')) $('btnBurst').addEventListener('click', startBurst);
    document.querySelectorAll('#intervalPresets [data-sec]').forEach(function (b) {
      b.addEventListener('click', function () {
        var sec = Number(b.getAttribute('data-sec')) || 300;
        S.runtime && (S.runtime.next_run_at = S.runtime.auto_running ? new Date(Date.now() + sec * 1000).toISOString() : S.runtime.next_run_at);
        setIntervalSec(sec, '⏱ 간격 ' + fmtInterval(sec) + '로 변경 — 저장 완료' + (S.runtime && S.runtime.auto_running ? ' · 카운트다운 재계산' : ''));
      });
    });
    if ($('btnPause')) $('btnPause').addEventListener('click', function () { pauseAuto(false); });
    if ($('btnOnce')) $('btnOnce').addEventListener('click', function () {
      toast('⚡ 1회 스캔 실행 중 — 시세 스냅샷 기준 7역할 판정…');
      runCycleNow('manual').then(function (rec) {
        if (rec) toast('⚡ #' + rec.run + ' 스캔 완료 — 후보 ' + rec.candidates + ' · 진입 ' + rec.entered + ' · 청산 ' + rec.exited + ' · 가상자산 ' + won(rec.equityKrw) + ' (' + pct(rec.pnlPct, 2) + ')');
      });
    });
    document.querySelectorAll('#capitalPresets [data-krw]').forEach(function (b) {
      b.addEventListener('click', function () {
        var krw = Number(b.getAttribute('data-krw')) || 10000000;
        if ($('inCapital')) $('inCapital').value = krw;
        onSettingsChanged();
        var ledCap = S.ledger ? Math.round(Number(S.ledger.capital_krw) || 0) : 0;
        toast(ledCap === krw ? ('💰 시작 자본금 ' + won(krw) + ' (' + capKo(krw) + ') 선택 — 저장 완료')
          : ('💰 ' + capKo(krw) + ' 입력됨 — 바로 아래 [💰 ' + capKo(krw) + ' 반영하기]를 누르면 기존 기록을 보존한 채 차액만 반영, [🔄 초기화·새로 시작]은 0회 새 원장으로 시작합니다'), 3600);
      });
    });
    document.querySelectorAll('#strategySeg [data-strategy]').forEach(function (b) {
      b.addEventListener('click', function () {
        var mode = b.getAttribute('data-strategy') === 'balanced' ? 'balanced' : 'scalp_flow';
        if ($('inStrategy')) $('inStrategy').value = mode;
        onSettingsChanged();
        toast(mode === 'scalp_flow'
          ? '⚡ 단타 수급 우선 모드 — FLOW(거래량 배수·일변동성·당일 등락률) 비중 확대 + 🔥 수급TOP +15점 · 과열 종목은 정렬 상한 25점(7역할 RISK 보류 유지)'
          : '균형 모드 — 기존 점수 가중치 그대로 (단타 수급 가산 없음)', 3600);
      });
    });
    document.querySelectorAll('#strategyPresets [data-upper]').forEach(function (b) {
      b.addEventListener('click', function () {
        if ($('inUpper')) $('inUpper').value = b.getAttribute('data-upper');
        if ($('inLower')) $('inLower').value = b.getAttribute('data-lower');
        if ($('inTrail')) $('inTrail').value = b.getAttribute('data-trail');
        onSettingsChanged();
        toast('🎯 상단 ' + b.getAttribute('data-upper') + '% / 하단 ' + b.getAttribute('data-lower') + '% / 추적 ' + b.getAttribute('data-trail') + '% 적용 — 저장 완료 (기존 보유 포지션은 진입 시 설정 유지)', 3600);
      });
    });
    if ($('btnApplyCapital')) $('btnApplyCapital').addEventListener('click', applyCapitalNow);
    if ($('btnResetFresh')) $('btnResetFresh').addEventListener('click', resetFreshNow);
    if ($('btnWake')) $('btnWake').addEventListener('click', toggleWake);
    if ($('btnBackup')) $('btnBackup').addEventListener('click', backupJson);
    if ($('btnCsv')) $('btnCsv').addEventListener('click', exportCsv);
    if ($('btnReset')) $('btnReset').addEventListener('click', resetLedger);
    if ($('btnRestore')) $('btnRestore').addEventListener('click', function () { var f = $('fileRestore'); if (f) { f.value = ''; f.click(); } });
    if ($('fileRestore')) $('fileRestore').addEventListener('change', function (e) { restoreFromFile(e.target.files && e.target.files[0]); });
    if ($('btnServer')) $('btnServer').addEventListener('click', function () {
      if ($('srvBadge')) $('srvBadge').textContent = '불러오는 중…';
      loadServerLedger(); loadSnapshot().then(function () { renderProgress(); renderHeader(); renderRadar(); });
      toast('🔄 서버 원장·시세 스냅샷 새로고침 중…');
    });
    // 탭이 다시 보이면 Wake Lock 재요청 + 자동 점검
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') {
        if (S.runtime.wake_lock && !S.wakeLock) requestWakeLock();
        checkAuto(false);
      }
    });
    window.addEventListener('beforeunload', function () { C.saveRuntime(S.runtime); C.saveLocalLedger(S.ledger); });
  }

  /* ── 0.5초 틱: 카운트다운 · 자동 실행(고속 버스트 대응) ────────────── */
  function tick() {
    var now = Date.now();
    if (S.runtime && S.runtime.auto_running) {
      if ($('pNext')) $('pNext').textContent = countdownText(S.runtime);
      if (!S.busy && canRunAuto() && S.runtime.next_run_at && now >= Date.parse(S.runtime.next_run_at)) runCycleNow('auto');
    }
    if (now - S.lastTick >= 15000) {
      S.lastTick = now;
      // 실행 중엔 오너 탭만 하트비트를 찍는다(다른 탭이 오너 생존을 판단하는 근거) · 정지 중엔 아무 탭이나
      if (!S.runtime.auto_running || !S.runtime.owner_id || S.runtime.owner_id === TAB_ID) {
        S.runtime.heartbeat_at = C.isoNow();
        C.saveRuntime(S.runtime);
      }
      if ($('pBeat')) $('pBeat').textContent = '최근 하트비트 ' + hhmm(S.runtime.heartbeat_at);
      if ($('bBeat')) $('bBeat').textContent = '하트비트 ' + hhmm(S.runtime.heartbeat_at);
      renderProgress();
      renderHeader();
      try { renderCapGauge(); } catch (eC) {}
    }
  }

  /* ── ☁️ 양방향 sync + 같은 기기 실시간 storage 동기화 ─────────────────── */
  function pushSync(mode) {
    try { if (S.syncer) S.syncer.schedule(mode || 'now'); } catch (e) {}
  }
  function syncStateNow(meta, hasTok, extra) {
    var el = $('syncState');
    if (el && window.DJR_SYNC) el.textContent = window.DJR_SYNC.stateText(meta, hasTok, extra);
    var b = $('btnSyncNow');
    if (b) { b.disabled = !hasTok; b.textContent = extra === 'syncing' ? '☁️ 동기화 중…' : '☁️ 지금 양방향 동기화'; }
  }
  /* 원격 원장이 최신(또는 reset_at 이 더 최신)일 때 로컬을 깨끗이 교체 */
  function applyRemoteLedger(rem) {
    if (!rem || !rem.schema) return;
    var led = C.normalizeLedger(C.clone(rem));
    S.ledger = led;
    var st = C.clone(C.DEFAULT_SETTINGS);
    if (led.settings) Object.keys(C.DEFAULT_SETTINGS).forEach(function (k) { if (led.settings[k] != null) st[k] = led.settings[k]; });
    C.normMoneySettings(st); C.syncIntervalMinutes(st);
    S.settings = st;
    C.saveSettings(S.settings);
    applySettingsToInputs(S.settings);
    C.saveLocalLedger(S.ledger);
    renderAll();
  }
  /* 다른 탭(홈피↔앱)의 localStorage 변경을 즉시 반영 — 쓰기 없이 읽어서 렌더만 */
  function ledgerSig(l) {
    if (!l) return '';
    return [l.updated_at || '', l.reset_at || '', l.total_runs || 0, l.capital_krw || 0, l.cash_krw || 0,
      (l.trades || []).length, (l.positions || []).length, (l.equity_curve || []).length].join('|');
  }
  function editingInputs() {
    var a = document.activeElement;
    return !!(a && a.tagName === 'INPUT' && a.closest && a.closest('.form-grid'));
  }
  function rtKey(r) {
    r = r || {};
    return [r.auto_running ? 1 : 0, r.mode || '', Number(r.cycle_done) || 0, Number(r.cycle_target) || 0, r.owner_id || ''].join('|');
  }
  function syncFromStorage() {
    var s = C.loadSettings();
    var led = C.loadLocalLedger();
    var dataChanged = false, rtChanged = false;
    if (led && ledgerSig(led) !== ledgerSig(S.ledger)) {
      S.ledger = led;
      C.applySettingsToLedger(S.ledger, s);
      dataChanged = true;
    }
    if (JSON.stringify(s) !== JSON.stringify(S.settings)) {
      S.settings = s;
      if (!editingInputs()) applySettingsToInputs(s);
      dataChanged = true;
    }
    var rt = C.loadRuntime();
    if (rtKey(rt) !== rtKey(S.runtime)) rtChanged = true;
    if (JSON.stringify(rt) !== JSON.stringify(S.runtime)) S.runtime = rt;
    if (dataChanged) {
      renderAll();
      toast('🔄 다른 탭(앱↔홈피) 변경을 즉시 반영했습니다 — 시작 자본 ' + capKo((S.ledger || {}).capital_krw) + ' · 누적 ' + ((S.ledger || {}).total_runs || 0) + '회', 3000);
    } else if (rtChanged) {
      renderProgress(); renderControlState();
    } else {
      renderProgress(); renderControlState(); renderCapNote();
    }
  }
  function initSync() {
    var SY = window.DJR_SYNC;
    if (!SY) return;
    S.syncer = SY.createSyncer({
      getLedger: function () { return S.ledger; },
      applyPulled: applyRemoteLedger,
      notify: function (m) { toast(m, 3600); },
      onState: syncStateNow
    });
    SY.bindPanel({ syncer: S.syncer, notify: function (m) { toast(m, 3600); }, onState: syncStateNow, onPulledSynced: null });
  }

  /* ── 시작 ──────────────────────────────────────────────────────────── */
  function init() {
    S.settings = C.loadSettings();
    S.runtime = C.loadRuntime();
    applySettingsToInputs(S.settings);
    bind();
    initSync();
    initLedger();
    applyRuntimeDefaults();

    renderAll();
    renderServer();

    loadSnapshot().then(function () { renderProgress(); renderHeader(); renderRadar(); });
    loadServerLedger();

    // 같은 기기(같은 origin) 다른 탭의 localStorage 변경 → 즉시 재렌더(새로고침 불필요)
    window.addEventListener('storage', function (e) {
      if (!e || !e.key) return;
      if (e.key.indexOf('donjul_radar_') !== 0 && e.key !== C.KEYS.RUNTIME) return;
      if (e.key === C.KEYS.SYNC_TOKEN || e.key === C.KEYS.SYNC_META) {
        if (S.syncer) S.syncer.refreshState();
        return;
      }
      syncFromStorage();
    });
    window.addEventListener('focus', function () { syncFromStorage(); });
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') syncFromStorage();
    });

    setInterval(tick, 500);
    // 새로고침·재부팅 후 복구: auto_running 이면 즉시 이어서 (밀린 회차 있으면 바로 1회)
    if (S.runtime.auto_running) {
      if (S.runtime.wake_lock) requestWakeLock();
      toast('↻ 이전에 켜 두었던 자동 가동 상태(' + (S.runtime.mode === 'burst' ? ('🔁 ' + (S.runtime.cycle_done || 0) + '/' + S.runtime.cycle_target + '회') : '🟢 24시간 상시') + ')를 복구했습니다 (누적 ' + ((S.ledger && S.ledger.total_runs) || 0) + '회 · 자동 재개)');
      setTimeout(function () { checkAuto(false); }, 600);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();

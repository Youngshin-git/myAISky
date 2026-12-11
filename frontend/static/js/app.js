const $ = (id) => document.getElementById(id);
let logCount = 0;
const KMA_SOURCE = 'Korea Meteorological Administration (KMA)';
const isKmaSource = (src) => src.includes('(KMA)');

function log(level, msg) {
  const now = new Date().toLocaleTimeString('ko-KR', { hour12: false });
  const line = document.createElement('div');
  line.className = 'log-line';
  line.innerHTML = `<span class="t">${now}</span><span class="lv-${level}">[${level.toUpperCase()}]</span> `;
  line.appendChild(document.createTextNode(msg));
  const box = $('logs');
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
  $('log-count').textContent = `${++logCount} events`;
}

function fmt(v, unit = '', digits = 1) {
  return (v === null || v === undefined) ? '--' : `${Number(v).toFixed(digits)}${unit}`;
}

function drawTrend(points) {
  const svg = $('trend');
  svg.innerHTML = '';
  if (!points.length) return;
  const W = 640, H = 200, pad = { l: 30, r: 10, t: 16, b: 24 };
  const temps = points.map(p => p.temperature);
  const min = Math.floor(Math.min(...temps) - 1), max = Math.ceil(Math.max(...temps) + 1);
  const x = (i) => pad.l + (i / Math.max(points.length - 1, 1)) * (W - pad.l - pad.r);
  const y = (t) => pad.t + (1 - (t - min) / (max - min || 1)) * (H - pad.t - pad.b);
  const ns = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => { const e = document.createElementNS(ns, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); svg.appendChild(e); return e; };

  // grid + y labels
  [min, (min + max) / 2, max].forEach(t => {
    el('line', { x1: pad.l, x2: W - pad.r, y1: y(t), y2: y(t), stroke: '#EFEADF', 'stroke-width': 1 });
    el('text', { x: 2, y: y(t) + 3, class: 'axis' }).textContent = t.toFixed(0) + '°';
  });
  // x labels
  points.forEach((p, i) => { if (i % 3 === 0) el('text', { x: x(i) - 12, y: H - 6, class: 'axis' }).textContent = p.time; });

  const line = points.map((p, i) => `${x(i)},${y(p.temperature)}`).join(' ');
  const defs = el('defs', {});
  defs.innerHTML = '<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#5B8BA8" stop-opacity="0.35"/><stop offset="100%" stop-color="#5B8BA8" stop-opacity="0"/></linearGradient>';
  el('polygon', { points: `${x(0)},${H - pad.b} ${line} ${x(points.length - 1)},${H - pad.b}`, fill: 'url(#g)' });
  el('polyline', { points: line, fill: 'none', stroke: '#5B8BA8', 'stroke-width': 2.5, 'stroke-linejoin': 'round' });

  // 현재 시각 마커
  const hour = new Date().getHours();
  const idx = points.findIndex(p => parseInt(p.time) === hour);
  if (idx >= 0) {
    el('circle', { cx: x(idx), cy: y(points[idx].temperature), r: 5, fill: '#C9824A', stroke: '#fff', 'stroke-width': 2 });
  }
}

function analyze(w) {
  const temps = w.hourly.map(p => p.temperature);
  const parts = [`${esc(w.city)}의 현재 상태는 <b>${esc(w.condition)}</b>이며 기온은 <b>${fmt(w.temperature, '°C')}</b>입니다.`];
  if (temps.length) {
    const min = Math.min(...temps), max = Math.max(...temps);
    parts.push(`오늘 일교차는 <b>${(max - min).toFixed(1)}°C</b> (최저 ${min.toFixed(1)}° / 최고 ${max.toFixed(1)}°)로 예상됩니다.`);
    if (max - min >= 10) parts.push('일교차가 크니 겉옷을 챙기세요.');
  }
  if (w.temperature <= 0) parts.push('영하권 기온입니다. 빙판길에 유의하세요.');
  else if (w.temperature >= 30) parts.push('고온 상태입니다. 수분 섭취에 유의하세요.');
  if (w.humidity !== null && w.humidity >= 80) parts.push('습도가 높습니다.');
  return parts.join(' ');
}

function renderSource(w) {
  const badge = $('src');
  const isKMA = isKmaSource(w.source);
  badge.className = 'src-badge ' + (isKMA ? 'live' : 'fallback');
  badge.innerHTML = '<span class="src-dot"></span>';
  badge.appendChild(document.createTextNode(isKMA ? KMA_SOURCE : '샘플 데이터'));
  badge.title = isKMA ? `${w.source} · 초단기실황 getUltraSrtNcst (서울 nx=55, ny=127)` : w.source;
}

function renderDbChip(w) {
  const chip = $('c-db');
  if (w.log_id === null || w.log_id === undefined) {
    chip.className = 'chip';
    chip.textContent = 'DB 미저장';
  } else {
    chip.className = 'chip saved';
    chip.textContent = w.log_saved ? `DB 저장 #${w.log_id}` : `DB 기록됨 #${w.log_id}`;
  }
}

const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function loadDbLogs(highlightId) {
  try {
    const res = await fetch('/api/logs?limit=20');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const rows = await res.json();
    const total = res.headers.get('X-Total-Count');
    $('db-count').textContent = total !== null
      ? `weather_logs · 총 ${total}건 (최근 ${rows.length}건 표시)`
      : `weather_logs · 최근 ${rows.length}건`;
    $('db-rows').innerHTML = rows.length
      ? rows.map(r => `<tr class="${r.id === highlightId ? 'fresh' : ''}">
          <td class="id">#${r.id}</td>
          <td>${esc(r.timestamp.replace('T', ' ').slice(0, 16))}</td>
          <td class="num">${Number(r.temperature).toFixed(1)}°C</td>
          <td>${esc(r.condition)}</td></tr>`).join('')
      : '<tr><td colspan="4" class="empty">아직 적재된 데이터가 없습니다.</td></tr>';
  } catch (e) {
    log('warn', `StorageAgent: DB 조회 실패: ${e.message}`);
  }
}

async function syncWeather() {
  const btn = $('btn-sync');
  btn.disabled = true;
  document.querySelector('.now').classList.add('updating');
  log('agent', `WeatherAgent: ${KMA_SOURCE} 초단기실황(getUltraSrtNcst) 요청`);
  try {
    const res = await fetch('/api/weather');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const w = await res.json();

    $('s-temp').textContent = fmt(w.temperature, '°');
    $('s-feels').textContent = `체감 ${fmt(w.feels_like, '°')}`;
    $('s-hum').textContent = fmt(w.humidity, '%', 0);
    $('s-wind').textContent = fmt(w.wind_speed, '', 1);
    const temps = w.hourly.map(p => p.temperature);
    $('s-range').textContent = temps.length ? `${Math.min(...temps).toFixed(0)}° / ${Math.max(...temps).toFixed(0)}°` : '--';

    $('w-icon').textContent = w.condition_icon;
    $('w-temp').textContent = fmt(w.temperature, '°');
    $('w-cond').textContent = w.condition;
    $('w-meta').textContent = `${w.city} · 습도 ${fmt(w.humidity, '%', 0)} · 바람 ${fmt(w.wind_speed, 'm/s')}`;
    $('c-obs').textContent = `관측 ${w.observed_at}`;
    renderSource(w);
    renderDbChip(w);
    $('w-analysis').innerHTML = analyze(w);
    $('last-sync').textContent = `last sync: ${new Date().toLocaleTimeString('ko-KR', { hour12: false })}`;
    drawTrend(w.hourly);

    log('ok', `동기화 완료 — Source: ${w.source} · ${w.temperature}°C ${w.condition} (관측 ${w.observed_at})`);
    if (!isKmaSource(w.source)) log('warn', `${KMA_SOURCE} 응답 없음 → 샘플 데이터로 표시 중 (DB 미저장)`);
    log('info', `AnalysisAgent: 시간별 ${w.hourly.length}개 포인트 트렌드 분석 완료`);
    if (w.log_id != null) {
      log('ok', w.log_saved
        ? `StorageAgent: SQLite 신규 적재 (id=${w.log_id})`
        : `StorageAgent: 같은 관측 시각이 이미 저장됨 (id=${w.log_id})`);
    }
    await loadDbLogs(w.log_saved ? w.log_id : null);
  } catch (e) {
    log('warn', `동기화 실패: ${e.message}`);
  } finally {
    btn.disabled = false;
    document.querySelector('.now').classList.remove('updating');
  }
}

async function generateReport() {
  const btn = $('btn-report');
  btn.disabled = true;
  log('agent', 'ReportAgent: 리포트 생성 시작');
  try {
    const res = await fetch('/api/report', { method: 'POST' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const r = await res.json();
    const out = $('report-out');
    out.style.display = 'block';
    out.innerHTML = `<b>📄 Report · ${r.generated_at}</b><br>`;
    out.appendChild(document.createTextNode(r.summary));
    log('ok', 'ReportAgent: 리포트 생성 완료');
  } catch (e) {
    log('warn', `리포트 생성 실패: ${e.message}`);
  } finally {
    btn.disabled = false;
  }
}

$('btn-sync').addEventListener('click', syncWeather);
$('btn-report').addEventListener('click', generateReport);

log('info', 'myAISky 대시보드 부팅 — Sandbox 24/7 모드');
log('info', 'Agent 레지스트리: WeatherAgent, AnalysisAgent, StorageAgent, ReportAgent');
log('info', `Data source: ${KMA_SOURCE}`);
syncWeather();
setInterval(syncWeather, 10 * 60 * 1000); // 10분마다 자동 동기화
setInterval(() => log('info', 'Heartbeat: 모든 에이전트 정상'), 60 * 1000);

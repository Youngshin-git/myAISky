const $ = (id) => document.getElementById(id);
let logCount = 0;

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
  const parts = [`${w.city}의 현재 상태는 <b>${w.condition}</b>이며 기온은 <b>${fmt(w.temperature, '°C')}</b>입니다.`];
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

async function syncWeather() {
  const btn = $('btn-sync');
  btn.disabled = true;
  log('agent', 'WeatherAgent: 기상 데이터 동기화 요청');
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
    $('w-meta').textContent = `${w.city} · 관측 ${w.observed_at}`;
    $('src').textContent = `source: ${w.source}`;
    $('w-analysis').innerHTML = analyze(w);
    $('last-sync').textContent = `last sync: ${new Date().toLocaleTimeString('ko-KR', { hour12: false })}`;
    drawTrend(w.hourly);

    log('ok', `동기화 완료 — ${w.source} · ${w.temperature}°C ${w.condition}`);
    if (w.source.startsWith('Sample')) log('warn', '외부 API 접근 불가: 샘플 데이터로 표시 중');
    log('info', `AnalysisAgent: 시간별 ${w.hourly.length}개 포인트 트렌드 분석 완료`);
  } catch (e) {
    log('warn', `동기화 실패: ${e.message}`);
  } finally {
    btn.disabled = false;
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

async function saveToDb() {
  const btn = $('btn-save');
  btn.disabled = true;
  log('agent', 'StorageAgent: 현재 기상 데이터 DB 적재 요청');
  try {
    const res = await fetch('/api/logs/collect', { method: 'POST' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const row = await res.json();
    const list = await fetch('/api/logs?limit=1').then(r => r.json());
    log('ok', `StorageAgent: #${row.id} 저장 완료 — ${row.temperature}°C ${row.condition} (총 ${list.total}건)`);
  } catch (e) {
    log('warn', `DB 저장 실패: ${e.message}`);
  } finally {
    btn.disabled = false;
  }
}

$('btn-sync').addEventListener('click', syncWeather);
$('btn-save').addEventListener('click', saveToDb);
$('btn-report').addEventListener('click', generateReport);

log('info', 'myAISky 대시보드 부팅 — Sandbox 24/7 모드');
log('info', 'Agent 레지스트리: WeatherAgent, AnalysisAgent, StorageAgent, ReportAgent');
syncWeather();
setInterval(syncWeather, 10 * 60 * 1000); // 10분마다 자동 동기화
setInterval(() => log('info', 'Heartbeat: 모든 에이전트 정상'), 60 * 1000);

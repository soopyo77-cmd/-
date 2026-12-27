// owner.html 화면의 동작 (보안 규칙 때문에 HTML 안이 아니라 따로 파일로 둬요)
const $ = id => document.getElementById(id);
let ownerDate = null;
let bookings = [];
let waitlist = [];   // 그날 빈자리 알림을 신청한 손님
let counts = {};
let smsFor = null;
let formStarted = false;

function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

async function api(path, options = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) { showLogin(); throw new Error(data.error || "로그인이 필요해요."); }
  if (!r.ok) throw new Error(data.error || "요청을 처리하지 못했어요.");
  return data;
}

// ===== 로그인 =====
function showLogin() {
  document.querySelectorAll("dialog[open]").forEach(d => d.close());
  $("loginBox").hidden = false; $("loginLogo").hidden = false; $("topBar").hidden = true;
  $("ownerView").hidden = true; $("logoutBtn").hidden = true; $("sideNav").hidden = true;
}
async function showOwner() {
  $("loginBox").hidden = true;
  $("loginLogo").hidden = true;
  $("topBar").hidden = false;
  $("ownerView").hidden = false;
  $("logoutBtn").hidden = false;
  $("sideNav").hidden = false;
  requestAnimationFrame(moveNavIndicator);
  if (!formStarted) {
    formStarted = true;
    try { await BookingForm.start({
      endpoint: "/api/owner/bookings",
      agreeChecked: false,   // 손님에게 동의를 받은 뒤 직접 체크해요
      onStartUnavailable(start) { aiStartTaken = start; },
      onDone(result) {
        showStatus($("ownerStatus"), "ok", `${result.booking.date_label} ${result.booking.time_label} 예약을 저장했고, 손님에게 예약 문자를 보냈어요.`);
        closeAdd();
        $("callText").value = "";
        loadLedger();
      }
    }); } catch (e) { formStarted = false; return; }  // 오류 내용은 화면 위쪽에 보여줘요
  }
  loadLedger();
  startWatching();
  refreshAi();
  loadReviews();
  loadDesigns();
}
$("loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await api("/api/owner/login", { method: "POST", body: JSON.stringify({ password: $("password").value, remember: $("remember").checked }) });
    $("password").value = "";
    $("loginStatus").hidden = true;
    showOwner();
  } catch (err) { showStatus($("loginStatus"), "err", err.message); }
});
$("logoutBtn").addEventListener("click", async () => { stopWatching(); await api("/api/owner/logout", { method: "POST" }).catch(() => {}); showLogin(); });

// ===== 음성으로 채우기 (아이폰 사파리·갤럭시 크롬·PC 크롬) =====
// 버튼을 한 번 누르면 듣기 시작 → 다시 누르면 끝. 휴대폰은 한 문장마다 마이크가 저절로 꺼져서,
// 손님이 [종료]를 누르기 전까지는 자동으로 다시 켜요. (한 번에 한 문장씩 받아서 같은 말이 두 번 들어가지 않아요)
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
let wantListen = false;   // 사장님이 [종료]를 누르기 전까지 true
let started = 0;          // 듣기 시작한 시각 (너무 오래 켜져 있으면 자동 종료)
let restarts = 0;         // 연달아 다시 켠 횟수 (마이크 오류로 무한 반복 막기)
const MAX_LISTEN_MS = 3 * 60 * 1000;

function setMic(state) {  // "off" | "starting" | "on"
  const btn = $("micBtn"), tip = $("micTip");
  btn.classList.toggle("listening", state !== "off");
  btn.classList.toggle("ghost", state === "off");
  btn.textContent = state === "on" ? "🎙 듣고 있어요… 말씀하세요" : state === "starting" ? "🎙 마이크 켜는 중…" : "🎤 말로 입력하기";
  btn.setAttribute("aria-pressed", String(state !== "off"));
  tip.hidden = state === "off";
}

// 들리는 말을 바로 통화 내용 칸에 적어요 ("문장 끝" 신호를 기다리지 않아요 — 아이폰 사파리는 그 신호를 안 줄 때가 많아요)
let baseText = "";        // 이번 문장을 듣기 전까지 칸에 있던 글
function showSpoken(spoken) {
  const ta = $("callText");
  spoken = spoken.replace(/\s+/g, " ").trim();
  ta.value = spoken ? (baseText ? baseText + " " : "") + spoken : baseText;
  ta.scrollTop = ta.scrollHeight;
}
function keepSpoken() { baseText = $("callText").value.trim(); }  // 들은 말을 확정해요

function stopListening(msg, kind = "err") {
  wantListen = false;
  try { rec.abort(); } catch (e) { /* 이미 꺼져 있어요 */ }
  setMic("off");
  if (msg) showStatus($("voiceStatus"), kind, msg);
}

let startWatch = null;
function startOnce() {
  try { rec.start(); }
  catch (e) { /* 아직 앞 듣기가 끝나지 않았으면 onend에서 다시 켜요 */ }
  // 5초 안에 마이크가 안 켜지면 알려줘요 (그냥 "켜는 중"에 멈춰 있지 않게)
  clearTimeout(startWatch);
  startWatch = setTimeout(() => {
    if (wantListen && $("micBtn").textContent.includes("켜는 중"))
      stopListening("마이크가 켜지지 않았어요. 마이크 허용을 확인하고 다시 눌러 주세요. 안 되면 내용 칸을 누르고 키보드의 🎤(받아쓰기)로 말해도 돼요.");
  }, 5000);
}

if (!Recognition) {
  $("micBtn").disabled = true;
  showStatus($("voiceStatus"), "info", "이 브라우저는 음성 인식을 지원하지 않아요. 아이폰은 사파리, 갤럭시·PC는 크롬에서 열어 주세요. (카카오톡 안에서 열면 안 돼요) 키보드의 🎤 받아쓰기로 내용 칸에 말해도 돼요.");
} else {
  rec = new Recognition();
  rec.lang = "ko-KR";
  rec.interimResults = true;  // 말하는 동안 미리보기
  rec.continuous = false;     // 한 문장씩 받고, 끝나면 자동으로 다시 켜요
  rec.maxAlternatives = 1;
  rec.onstart = () => { clearTimeout(startWatch); keepSpoken(); if (wantListen) setMic("on"); };
  rec.onresult = e => {
    // 이번 듣기에서 들은 말 전체 (끝난 문장 + 아직 말하는 중인 부분)
    let spoken = "";
    for (let i = 0; i < e.results.length; i++) spoken += e.results[i][0].transcript + " ";
    showSpoken(spoken);
    restarts = 0;
  };
  rec.onerror = e => {
    if (e.error === "no-speech" || e.error === "aborted") return;  // 조용했을 뿐이에요 → 계속 들어요
    const msg = {
      "not-allowed": "마이크 사용이 막혀 있어요. 주소창 옆 🔒(또는 aA) → 마이크 → 허용으로 바꾼 뒤 다시 눌러 주세요.",
      "service-not-allowed": "음성 인식을 쓸 수 없어요. 아이폰은 설정 → 일반 → 키보드 → '받아쓰기 활성화'를 켜 주세요.",
      "audio-capture": "마이크를 찾지 못했어요. 다른 앱이 마이크를 쓰고 있는지 확인해 주세요.",
      "network": "음성 인식에 인터넷이 필요해요. 연결을 확인해 주세요.",
      "language-not-supported": "이 기기에서는 한국어 음성 인식을 쓸 수 없어요."
    }[e.error] || "음성 인식이 멈췄어요. 다시 눌러 주세요.";
    stopListening(msg);
  };
  rec.onend = () => {
    keepSpoken();
    if (!wantListen) { setMic("off"); return; }
    if (Date.now() - started > MAX_LISTEN_MS) { stopListening("3분이 지나서 듣기를 멈췄어요. 더 말하려면 다시 눌러 주세요.", "info"); return; }
    if (++restarts > 30) { stopListening("목소리가 계속 들리지 않아서 멈췄어요. 다시 눌러 주세요.", "info"); return; }
    setTimeout(() => { if (wantListen) startOnce(); }, 150);
  };
  $("micBtn").addEventListener("click", () => {
    if (wantListen) {  // 눌러서 말하기 종료
      wantListen = false;
      try { rec.stop(); } catch (e) { /* 이미 꺼져 있어요 */ }  // 마지막 말은 받아 두고 끝내요
      setMic("off");
      // 마지막 말이 칸에 들어올 시간을 조금 준 뒤, 들은 내용으로 예약 칸을 채워요
      setTimeout(() => {
        keepSpoken();
        if ($("callText").value.trim()) fillFromText(true);
        else showStatus($("voiceStatus"), "err", "들린 말이 없어요. 마이크 가까이에서 다시 눌러 말해 주세요.");
      }, 700);
      return;
    }
    $("voiceStatus").hidden = true;
    keepSpoken();
    wantListen = true; started = Date.now(); restarts = 0;
    setMic("starting");
    startOnce();
  });
}

// ===== 예약 추가 창 =====
$("addOpen").addEventListener("click", () => { if (!$("addDialog").open) $("addDialog").showModal(); });
$("addClose").addEventListener("click", () => $("addDialog").close());
$("addDialog").addEventListener("close", () => { if (wantListen) stopListening(); });  // 창을 닫으면 마이크도 꺼요
// 저장한 뒤: 양식을 접고 창을 닫아요
function closeAdd() { closeForm(); $("voiceStatus").hidden = true; $("addDialog").close(); }

// ===== 직접 입력 양식 =====
function openForm() {
  BookingForm.reset();
  if (ownerDate) {
    const day = BookingForm.getConfig().days.find(d => d.date === ownerDate);
    if (day && !day.closed) BookingForm.fill({ date: ownerDate });
  }
  $("formBox").hidden = false;
  $("formBox").scrollIntoView({ behavior: "smooth", block: "start" });
}
function closeForm() { $("formBox").hidden = true; }
$("openForm").addEventListener("click", openForm);

// ===== AI로 자동 채우기 (통화 내용 → 예약 칸) =====
let aiStartTaken = null;  // AI가 고른 시간이 이미 찼으면 여기에 남아요

let aiFields = null;      // 확인창에 띄운 예약 내용

// AI 키가 없어도 기본 채우기(날짜·시간·이름·번호·시술 찾기)로 예약 칸을 채워요
let aiOn = false;
const AUTO_LABEL = "✨ 예약 칸 채우기";
async function refreshAi() {
  const me = await fetch("/api/owner/me").then(r => r.json()).catch(() => ({}));
  aiOn = !!me.ai;
  const btn = $("autoBtn");
  btn.disabled = false;
  btn.textContent = AUTO_LABEL;
  btn.title = aiOn ? "AI가 통화 내용을 읽고 예약 칸을 채워요" : "통화 내용에서 날짜·시간·이름·번호·시술을 찾아 예약 칸을 채워요";
}

function hhmmLabel(min) {
  const h = Math.floor(min / 60), m = min % 60;
  return `${h < 12 ? "오전" : "오후"} ${h % 12 || 12}:${String(m).padStart(2, "0")}`;
}

$("autoBtn").addEventListener("click", () => fillFromText(false));
async function fillFromText(fromMic) {
  const text = $("callText").value.trim();
  const status = $("voiceStatus");
  if (!text) { showStatus(status, "err", "문자나 통화 내용을 먼저 붙여넣거나 🎤로 말해 주세요."); $("callText").focus(); return; }
  if (wantListen && rec) { wantListen = false; try { rec.stop(); } catch (e) { /* 이미 꺼져 있어요 */ } setMic("off"); }
  const btn = $("autoBtn");
  btn.disabled = true;
  btn.textContent = aiOn ? "AI가 읽는 중…" : "읽는 중…";
  showStatus(status, "info", aiOn ? "AI가 내용을 읽고 있어요. 몇 초 걸려요." : "내용에서 예약 칸을 찾고 있어요.");
  try {
    const r = await api("/api/owner/parse", { method: "POST", body: JSON.stringify({ text }) });
    const f = r.fields || {};
    BookingForm.reset();
    aiStartTaken = null;
    await BookingForm.fill(f, true);  // 빈 시간인지 서버에 새로 확인해요
    const missing = r.missing || [];
    if (!missing.length && aiStartTaken === null) {
      status.hidden = true;
      openAiDialog(f);  // 다 찾았으면 확인창
      return;
    }
    // 빠진 칸이 있거나 시간이 찼으면 예약 칸을 펼쳐서 직접 고르게 해요
    const notes = [];
    if (missing.length) notes.push(`내용에서 못 찾은 칸: ${missing.join(", ")} — 직접 골라 주세요.`);
    if (aiStartTaken !== null) notes.push(`${hhmmLabel(aiStartTaken)}은 이미 예약이 있거나 시술이 영업시간 안에 안 끝나서 비워뒀어요.`);
    notes.push("나머지 칸은 채워뒀어요. 확인 후 동의 체크하고 [예약하기]를 눌러 주세요.");
    if (fromMic) notes.unshift("받아 적은 내용으로 예약 칸을 채웠어요.");
    showStatus(status, "info", "✨ " + notes.join(" "));
    $("formBox").hidden = false;
    $("formBox").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    showStatus(status, "err", err.message);
  } finally {
    btn.textContent = AUTO_LABEL;
    btn.disabled = false;
  }
}
$("closeForm").addEventListener("click", closeForm);

// ----- AI 확인창 -----
function openAiDialog(f) {
  aiFields = f;
  const cfg = BookingForm.getConfig();
  const menu = cfg.menu.find(m => m.id === f.menu);
  const day = cfg.days.find(d => d.date === f.date);
  const rows = [
    ["손님", `${f.name} (${f.phone})`],
    ["시술", `${menu.name} (${menu.min}분)`],
    ["일시", `${day ? day.label : f.date} ${hhmmLabel(f.start)}`],
  ];
  if (f.memo) rows.push(["요청", f.memo]);
  const dl = $("aiSummary");
  dl.replaceChildren();
  for (const [k, v] of rows) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    dl.append(dt, dd);
  }
  $("aiAgree").checked = false;   // 손님에게 동의를 받은 뒤 직접 체크해요
  $("aiConfirm").disabled = true;
  $("aiDialogStatus").hidden = true;
  $("aiDialog").showModal();
}

function fixAiBooking(message) {
  $("aiDialog").close();
  $("formBox").hidden = false;  // 예약 칸에는 AI가 찾은 내용이 이미 들어 있어요
  if (message) showStatus($("voiceStatus"), "info", message);
  $("formBox").scrollIntoView({ behavior: "smooth", block: "start" });
}

$("aiAgree").addEventListener("change", () => { $("aiConfirm").disabled = !$("aiAgree").checked; });
$("aiFix").addEventListener("click", () => fixAiBooking("예약 칸에서 고친 뒤, 동의 체크하고 [예약하기]를 눌러 주세요."));
$("aiDialog").addEventListener("cancel", () => { aiFields = null; });  // Esc로 닫기
$("aiConfirm").addEventListener("click", async () => {
  if (!aiFields || !$("aiAgree").checked) return;
  const btn = $("aiConfirm");
  btn.disabled = true;
  btn.textContent = "저장 중…";
  try {
    const result = await api("/api/owner/bookings", { method: "POST", body: JSON.stringify({ ...aiFields, agree: true }) });
    $("aiDialog").close();
    aiFields = null;
    BookingForm.reset();
    closeAdd();
    $("callText").value = "";
    showStatus($("ownerStatus"), "ok", `${result.booking.date_label} ${result.booking.time_label} 예약을 저장했고, 손님에게 예약 문자를 보냈어요.`);
    loadLedger();
  } catch (err) {
    showStatus($("aiDialogStatus"), "err", err.message + " [고치기]를 눌러 직접 바꿔 주세요.");
  } finally {
    btn.textContent = "예약 잡기";
    btn.disabled = !$("aiAgree").checked;
  }
});

// ===== 예약 장부 =====
// ===== 달력 (한 달 전체) =====
let calMonth = null;      // "2026-12"
let monthCounts = {};     // 날짜 → 예약 수
let monthInfo = { today: "", closed_weekday: null, closed_dates: {}, designer_off: {} };

function ym(dateStr) { return dateStr.slice(0, 7); }
function shiftMonth(m, delta) {
  const [y, mo] = m.split("-").map(Number);
  const d = new Date(y, mo - 1 + delta, 1);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
}

function shiftDate(iso, delta) {
  const [y, m, d] = iso.split("-").map(Number);
  const x = new Date(y, m - 1, d + delta);
  return x.getFullYear() + "-" + String(x.getMonth() + 1).padStart(2, "0") + "-" + String(x.getDate()).padStart(2, "0");
}
function showLedgerTop() { $("ledgerBox").scrollIntoView({ behavior: "smooth", block: "start" }); }

async function loadMonth() {
  if (!calMonth) return;
  try {
    const data = await api("/api/owner/month?month=" + calMonth);
    if (data.month !== calMonth) return;
    monthCounts = data.counts || {};
    monthInfo = { today: data.today, closed_weekday: data.closed_weekday, closed_dates: data.closed_dates || {}, designer_off: data.designer_off || {} };
    renderCalendar();
  } catch (e) { /* 장부 쪽 오류 안내로 충분해요 */ }
}

// 다른 날·다른 달로 넘어가면 그 방향으로 밀려 들어와요 (다음 → 오른쪽에서, 이전 → 왼쪽에서)
function slideIn(els, dir) {
  for (const el of els) { if (!el) continue; el.classList.remove("slide-next", "slide-prev"); void el.offsetWidth; el.classList.add("slide-" + dir); }
}
let lastCalMonth = null, lastPicked = null, pickedAt = 0;
// 달력 칸은 다시 그려져도 효과가 끊기지 않고 이어져요
function pickedGlow(el) {
  const t = performance.now() - pickedAt;
  if (!pickedAt || t > 320) return;
  el.classList.add("just-picked"); el.style.animationDelay = -Math.round(t) + "ms";
}
function renderCalendar() {
  if (!calMonth) calMonth = ym(ownerDate || monthInfo.today || new Date().toISOString());
  if (lastCalMonth && calMonth !== lastCalMonth) slideIn([$("calGrid")], calMonth > lastCalMonth ? "next" : "prev");
  lastCalMonth = calMonth;
  if (ownerDate !== lastPicked) { pickedAt = lastPicked ? performance.now() : 0; lastPicked = ownerDate; }
  const [y, m] = calMonth.split("-").map(Number);
  $("calTitle").textContent = `${y}년 ${m}월`;
  const grid = $("calGrid"); grid.replaceChildren();
  const first = new Date(y, m - 1, 1);
  const days = new Date(y, m, 0).getDate();
  for (let i = 0; i < first.getDay(); i++) { const e = document.createElement("span"); e.className = "cal-cell empty"; grid.append(e); }
  for (let d = 1; d <= days; d++) {
    const date = `${calMonth}-${String(d).padStart(2, "0")}`;
    const dow = new Date(y, m - 1, d).getDay();             // 0=일 … 6=토
    const pyDow = (dow + 6) % 7;                            // 서버 기준 (월=0 … 일=6)
    const closed = (monthInfo.closed_weekday !== null && monthInfo.closed_weekday === pyDow) || date in monthInfo.closed_dates;
    const vacation = monthInfo.designer_off[date];         // 쉬는 선생님 이름들 (가게는 열려 있어요)
    const n = monthCounts[date] || 0;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "cal-cell" + (dow === 0 ? " sun" : dow === 6 ? " sat" : "") + (date === monthInfo.today ? " today" : "")
      + (date < monthInfo.today ? " past" : "") + (closed ? " closed" : "");
    b.setAttribute("aria-pressed", String(date === ownerDate));
    if (date === ownerDate) pickedGlow(b);  // 새로 고른 날짜만 은은하게
    b.setAttribute("aria-label", `${m}월 ${d}일 예약 ${n}건` + (closed ? " 휴무" : "") + (vacation ? ` ${vacation.join("·")} 휴가` : ""));
    const num = document.createElement("b"); num.textContent = d;
    b.append(num);
    if (n) { const c = document.createElement("span"); c.className = "cal-count"; c.textContent = n + "건"; b.append(c); }
    else if (closed) { const c = document.createElement("span"); c.className = "cal-off"; c.textContent = "휴무"; b.append(c); }
    else if (vacation) { const c = document.createElement("span"); c.className = "cal-off"; c.textContent = "휴가"; b.append(c); }
    b.addEventListener("click", () => { ownerDate = date; loadLedger(); showLedgerTop(); });
    grid.append(b);
  }
}

$("calPrev").addEventListener("click", () => { calMonth = shiftMonth(calMonth, -1); renderCalendar(); loadMonth(); });
$("calNext").addEventListener("click", () => { calMonth = shiftMonth(calMonth, 1); renderCalendar(); loadMonth(); });
$("dayPrev").addEventListener("click", () => { if (ownerDate) { ownerDate = shiftDate(ownerDate, -1); loadLedger(); } });
$("dayNext").addEventListener("click", () => { if (ownerDate) { ownerDate = shiftDate(ownerDate, 1); loadLedger(); } });
$("dayToday").addEventListener("click", () => { ownerDate = monthInfo.today || null; calMonth = ownerDate ? ym(ownerDate) : null; loadLedger(); });

let ledgerReq = 0;   // 날짜를 빠르게 넘길 때 늦게 온 대답이 화면을 되돌리지 않게
async function loadLedger() {
  const req = ++ledgerReq;
  const cfg = BookingForm.getConfig();
  if (!ownerDate && cfg) ownerDate = cfg.days[0].date;
  try {
    const data = await api("/api/owner/bookings?date=" + encodeURIComponent(ownerDate || ""));
    if (req !== ledgerReq) return;
    ownerDate = data.date;
    if (!calMonth || ym(ownerDate) !== calMonth) calMonth = ym(ownerDate);
    bookings = data.bookings;
    waitlist = data.waitlist || [];
    counts = data.counts || {};
    renderLedger();
    loadMonth();
    loadWeek();
    renderSms();
  } catch (e) { if (req === ledgerReq && !$("ownerView").hidden) showStatus($("ownerStatus"), "err", e.message); }
}

// ===== 주간 매출 그래프 (매출 메뉴. 처음에는 고른 날짜가 들어 있는 주) =====
let weekDate = null;   // 매출 화면에서 넘겨 본 주 (null이면 고른 날짜의 주)
let weekReq = 0;
$("weekPrev").addEventListener("click", () => { weekDate = shiftDate(weekDate || ownerDate, -7); loadWeek(); });
$("weekNext").addEventListener("click", () => { weekDate = shiftDate(weekDate || ownerDate, 7); loadWeek(); });
const WEEK_DAYS = ["월", "화", "수", "목", "금", "토", "일"];
function wonShort(n) {
  if (!n) return "0";
  if (n >= 10000) { const man = n / 10000; return (man >= 100 ? Math.round(man) : Math.round(man * 10) / 10).toLocaleString("ko-KR") + "만"; }
  return n.toLocaleString("ko-KR");
}
async function loadWeek() {
  if (!ownerDate) return;
  const req = ++weekReq;
  let data;
  try { data = await api("/api/owner/week?date=" + encodeURIComponent(weekDate || ownerDate)); } catch { return; }
  if (req !== weekReq) return;
  const md = d => { const [, m, dd] = d.split("-").map(Number); return `${m}/${dd}`; };
  $("weekRange").textContent = `${md(data.days[0].date)} – ${md(data.days[6].date)}`;
  $("weekTotal").textContent = data.total.toLocaleString("ko-KR") + "원";
  const diff = $("weekDiff");
  if (data.prev_total > 0) {
    const pct = Math.round((data.total - data.prev_total) / data.prev_total * 100);
    diff.textContent = (pct >= 0 ? "▲ " : "▼ ") + Math.abs(pct) + "% 지난주보다";
    diff.className = "week-diff " + (pct >= 0 ? "up" : "down");
  } else { diff.textContent = `예약 ${data.count}건`; diff.className = "week-diff"; }
  const max = Math.max(...data.days.map(d => d.sales), 1);
  const chart = $("weekChart"); chart.innerHTML = "";
  data.days.forEach((d, i) => {
    const col = document.createElement("button"); col.type = "button"; col.className = "wk-col";
    if (d.date === ownerDate) col.classList.add("on");
    if (d.date === data.today) col.classList.add("today");
    col.setAttribute("aria-label", `${md(d.date)}(${WEEK_DAYS[i]}) ${d.sales.toLocaleString("ko-KR")}원, 예약 ${d.count}건`);
    const amt = document.createElement("span"); amt.className = "wk-amt"; amt.textContent = d.sales ? wonShort(d.sales) : "";
    const track = document.createElement("span"); track.className = "wk-track";
    const bar = document.createElement("span"); bar.className = "wk-bar";
    bar.style.height = d.sales ? Math.max(6, Math.round(d.sales / max * 100)) + "%" : "0";
    track.append(amt, bar);
    const lab = document.createElement("span"); lab.className = "wk-day"; lab.textContent = WEEK_DAYS[i];
    col.append(track, lab);
    col.addEventListener("click", () => { ownerDate = d.date; loadLedger(); goView("main"); });
    chart.append(col);
  });
}

function tag(text, cls) { const s = document.createElement("span"); s.className = "tag " + (cls || ""); s.textContent = text; return s; }

function renderLedger() {
  const cfg = BookingForm.getConfig();
  const day = cfg.days.find(d => d.date === ownerDate);
  const [yy, mm, dd] = ownerDate.split("-").map(Number);
  const W = ["일", "월", "화", "수", "목", "금", "토"][new Date(yy, mm - 1, dd).getDay()];
  $("ledgerTitle").textContent = (day ? day.label : `${mm}월 ${dd}일(${W})`) + " 예약";

  renderCalendar();

  const live = bookings.filter(b => b.status === "booked");
  const menuPrice = id => (cfg.menu.find(m => m.id === id) || { price: 0 }).price;
  const sales = live.reduce((s, b) => s + menuPrice(b.menu), 0);
  const isToday = ownerDate === (monthInfo.today || cfg.days[0].date);
  const next = live.find(b => !b.started) || (isToday ? null : live[0]);  // 오늘은 아직 시작 안 한 첫 예약
  const stats = $("stats"); stats.innerHTML = "";
  for (const [k, v] of [["예약", live.length + "건"], ["예상 매출", sales.toLocaleString("ko-KR") + "원"], [isToday ? "다음 예약" : "첫 예약", next ? hhmmLabel(next.start) : "없음"]]) {
    const s = document.createElement("span"); s.className = "stat"; s.textContent = k;
    const bb = document.createElement("b"); bb.textContent = v; s.append(bb); stats.append(s);
  }

  const ledger = $("ledger"); ledger.innerHTML = "";
  if (day && day.closed) {  // 휴무일로 등록해도 남겨 둔 예약이 있으면 아래에 그대로 보여줘요
    const p = document.createElement("p"); p.className = "empty";
    p.textContent = bookings.length ? "휴무일이에요. 이미 받은 예약이 남아 있어요." : "휴무일이에요."; ledger.append(p);
    if (!bookings.length) return;
  }
  const columns = document.createElement("div"); columns.className = "by-designer"; ledger.append(columns);
  for (const d of cfg.designers) {
    const col = document.createElement("div"); columns.append(col);
    const mine = bookings.filter(b => b.designer === d.id);
    const h = document.createElement("h3"); h.textContent = d.name;
    const n = document.createElement("span"); n.textContent = mine.filter(b => b.status === "booked").length + "건"; h.append(n); col.append(h);
    if (!mine.length) { const p = document.createElement("p"); p.className = "empty"; p.textContent = "예약 없음"; col.append(p); continue; }
    for (const b of mine) col.append(card(b));
  }
  if (waitlist.length) ledger.append(waitBlock());
}

// 빈자리 알림을 신청한 손님 (취소·변경으로 자리가 나면 자동으로 문자가 가요)
function waitBlock() {
  const box = document.createElement("div"); box.className = "wait-admin";
  const h = document.createElement("h3"); h.textContent = `🔔 빈자리 대기 ${waitlist.length}명`;
  const hint = document.createElement("p"); hint.className = "hint";
  hint.textContent = "이 날 예약이 취소되거나 바뀌어서 자리가 나면, 신청한 손님에게 자동으로 문자가 가요.";
  box.append(h, hint);
  for (const w of waitlist) {
    const el = document.createElement("div"); el.className = "card wait-card" + (w.status === "notified" ? " canceled" : "");
    const top = document.createElement("div"); top.className = "card-top";
    const t = document.createElement("span"); t.className = "t"; t.textContent = w.time_label;
    const who = document.createElement("span"); who.className = "who"; who.textContent = w.name;
    top.append(t, who, tag(w.status === "notified" ? "알림 보냄" : "기다리는 중", w.status === "notified" ? "gray" : ""));
    const meta = document.createElement("div"); meta.className = "meta"; meta.textContent = `${w.menu_name} · ${w.phone}`;
    const row = document.createElement("div"); row.className = "row";
    const call = document.createElement("a"); call.className = "btn small ghost"; call.href = "tel:" + w.phone.replace(/\D/g, ""); call.textContent = "📞 전화";
    row.append(call, confirmButton("삭제", "정말 삭제할까요?", "danger", async () => {
      try { await api(`/api/owner/waitlist/${w.id}`, { method: "DELETE" }); } catch (e) { showStatus($("ownerStatus"), "err", e.message); }
      loadLedger();
    }));
    el.append(top, meta, row);
    box.append(el);
  }
  return box;
}

function confirmButton(label, confirmLabel, cls, action) {
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "btn small " + cls; btn.textContent = label;
  let armed = false;
  btn.addEventListener("click", async () => {
    if (!armed) { armed = true; btn.textContent = confirmLabel; return; }
    btn.disabled = true;
    await action();
  });
  return btn;
}

function card(b) {
  const el = document.createElement("div");
  el.className = "card" + (b.status === "canceled" ? " canceled" : b.status === "noshow" ? " canceled noshow" : "");
  const top = document.createElement("div"); top.className = "card-top";
  const t = document.createElement("span"); t.className = "t"; t.textContent = b.time_label;
  const who = document.createElement("span"); who.className = "who"; who.textContent = b.name;
  top.append(t, who);
  if (b.source === "phone") top.append(tag("전화", "gray"));
  if (b.status === "canceled") top.append(tag("취소됨", "cancel"));
  if (b.status === "noshow") top.append(tag("노쇼", "cancel"));
  if (b.noshow_count) top.append(tag(`⚠ 노쇼 ${b.noshow_count}회`, "warn"));
  if (b.reviewed) top.append(tag("★ 리뷰 완료"));
  if (b.sms_failed) {
    // 문자가 안 나간 예약: 누르면 아래 '보낸 문자'에서 이유를 보고 처리할 수 있어요
    const f = document.createElement("button"); f.type = "button"; f.className = "tag smsfail";
    f.textContent = "문자 안 나감"; f.addEventListener("click", () => showSms(b.id));
    top.append(f);
  }
  const meta = document.createElement("div"); meta.className = "meta";
  meta.textContent = `${b.menu_name} · ${b.price} · ${b.phone}` + (b.code ? ` · 예약번호 ${b.code}` : "") + (b.memo ? ` · 요청: ${b.memo}` : "");
  const row = document.createElement("div"); row.className = "row";

  const smsBtn = document.createElement("button");
  smsBtn.type = "button"; smsBtn.className = "btn small ghost"; smsBtn.textContent = `보낸 문자 ${b.messages.length}`;
  smsBtn.addEventListener("click", () => showSms(b.id));
  row.append(smsBtn);
  if (b.review_qr) {
    const qr = document.createElement("button");
    qr.type = "button"; qr.className = "btn small ghost"; qr.textContent = "리뷰 QR";
    qr.addEventListener("click", () => openQr(b));
    row.append(qr);
  }

  if (b.status === "booked") {
    const remind = document.createElement("button");
    remind.type = "button"; remind.className = "btn small ghost"; remind.textContent = "알림 문자 보내기";
    remind.addEventListener("click", async () => {
      try { await api(`/api/owner/bookings/${b.id}/remind`, { method: "POST" }); showStatus($("ownerStatus"), "ok", "알림 문자를 보냈어요."); smsFor = b.id; await loadLedger(); }
      catch (e) { showStatus($("ownerStatus"), "err", e.message); }
    });
    if (b.started) {
      // 예약 시간이 지났으면: 안 온 손님 표시
      row.append(confirmButton("노쇼 표시", "안 오셨나요? 한 번 더", "danger", async () => {
        try { await api(`/api/owner/bookings/${b.id}/noshow`, { method: "POST", body: JSON.stringify({ on: true }) }); showStatus($("ownerStatus"), "ok", `${b.name} 님을 노쇼로 표시했어요. 다음 예약 때 ⚠ 표시가 보여요.`); }
        catch (e) { showStatus($("ownerStatus"), "err", e.message); }
        loadLedger();
      }));
    } else {
      const move = document.createElement("button");
      move.type = "button"; move.className = "btn small ghost"; move.textContent = "시간 변경";
      move.addEventListener("click", () => openMove(b));
      row.append(remind, move);
    }
    row.append(confirmButton("예약 취소", "정말 취소할까요?", "danger", async () => {
      try {
        const r = await api(`/api/owner/bookings/${b.id}/cancel`, { method: "POST" });
        showStatus($("ownerStatus"), "ok", `${b.name} 님 예약을 취소하고 취소 문자를 보냈어요.` + (r.waitlist_notified ? ` 빈자리를 기다리던 손님 ${r.waitlist_notified}명에게 알림 문자도 보냈어요.` : ""));
        smsFor = b.id;
      }
      catch (e) { showStatus($("ownerStatus"), "err", e.message); }
      loadLedger();
    }));
  } else if (b.status === "noshow") {
    row.append(confirmButton("노쇼 표시 취소", "표시를 지울까요?", "ghost", async () => {
      try { await api(`/api/owner/bookings/${b.id}/noshow`, { method: "POST", body: JSON.stringify({ on: false }) }); showStatus($("ownerStatus"), "ok", "노쇼 표시를 지웠어요."); }
      catch (e) { showStatus($("ownerStatus"), "err", e.message); }
      loadLedger();
    }));
  } else {
    row.append(confirmButton("기록 삭제", "정말 삭제할까요?", "danger", async () => {
      try { await api(`/api/owner/bookings/${b.id}`, { method: "DELETE" }); showStatus($("ownerStatus"), "ok", "기록을 삭제했어요."); }
      catch (e) { showStatus($("ownerStatus"), "err", e.message); }
      loadLedger();
    }));
  }
  el.append(top, meta, row);
  return el;
}

function showSms(id) { smsFor = id; renderSms(); $("smsBox").scrollIntoView({ behavior: "smooth", block: "start" }); }
$("closeSms").addEventListener("click", () => { smsFor = null; renderSms(); });
function renderSms() {
  const b = bookings.find(x => x.id === smsFor);
  if (!b) { $("smsBox").hidden = true; return; }
  $("smsBox").hidden = false;
  const list = $("smsList"); list.innerHTML = "";
  for (const m of b.messages) {
    const ph = document.createElement("div"); ph.className = "phone" + (m.status === "failed" ? " failed" : "");
    const from = document.createElement("span"); from.className = "from";
    const state = { practice: " · 연습(실제 발송 안 함)", failed: " · 문자 안 나감", handled: " · 직접 연락함", resent: " · 다시 보냄" }[m.status] || "";
    from.textContent = `받는 사람: ${m.phone} · ` + ({ confirm: "예약 확정", cancel: "예약 취소", remind: "방문 알림", change: "예약 변경" }[m.kind] || "문자") + state;
    const bub = document.createElement("div"); bub.className = "bubble"; bub.textContent = m.text;
    const st = document.createElement("span"); st.className = "stamp"; st.textContent = m.sent_at.replace("T", " ").slice(0, 16);
    ph.append(from, bub, st);
    if (m.status === "failed") ph.append(failedBox(m));
    list.append(ph);
  }
}

// 안 나간 문자: 이유 + 직접 연락했어요 / 다시 보내기
function failedBox(m) {
  const box = document.createElement("div"); box.className = "sms-fail";
  const why = document.createElement("p");
  why.textContent = "이 문자는 손님에게 가지 않았어요. 이유: " + (m.error || "알 수 없어요") + " 손님이 예약 내용을 모를 수 있으니 전화나 다시 보내기로 알려 주세요.";
  const row = document.createElement("div"); row.className = "row";
  const act = (label, url, okMsg, cls) => {
    const btn = document.createElement("button"); btn.type = "button"; btn.className = "btn small " + cls; btn.textContent = label;
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try { await api(url, { method: "POST" }); showStatus($("ownerStatus"), "ok", okMsg); }
      catch (e) { showStatus($("ownerStatus"), "err", e.message); }
      loadLedger();
    });
    return btn;
  };
  row.append(
    act("다시 보내기", `/api/owner/messages/${m.id}/resend`, "문자를 다시 보냈어요.", ""),
    act("직접 연락했어요", `/api/owner/messages/${m.id}/handled`, "직접 연락한 것으로 표시했어요.", "ghost"),
  );
  box.append(why, row);
  return box;
}

// ===== 예약 시간 변경 (전화로 "시간 바꿔 주세요" 할 때) =====
let moving = null;       // 옮기는 예약
let moveDays = {};       // 날짜 → 시간 목록
let moveStart = null;
const moveDialog = $("moveDialog");
function openMove(b) {
  moving = b; moveStart = null;
  $("moveNow").textContent = `지금: ${b.date_label} ${b.time_label} · ${b.name} · ${b.menu_name}`;
  const cfg = BookingForm.getConfig();
  const ms = $("moveMenu"); ms.replaceChildren();
  const menuList = cfg.menu.some(m => m.id === b.menu) ? cfg.menu : [{ id: b.menu, name: b.menu_name }, ...cfg.menu];
  for (const m of menuList) { const o = document.createElement("option"); o.value = m.id; o.textContent = m.name + (m.min ? ` (${m.min}분)` : ""); ms.append(o); }
  ms.value = b.menu;
  const ds = $("moveDate"); ds.replaceChildren();
  for (const d of cfg.days) {
    const o = document.createElement("option"); o.value = d.date; o.textContent = d.label + (d.closed ? " (휴무)" : ""); o.disabled = d.closed; ds.append(o);
  }
  ds.value = cfg.days.some(d => d.date === b.date) ? b.date : cfg.days[0].date;
  $("moveStatus").hidden = true;
  moveDialog.showModal();
  loadMoveSlots();
}
async function loadMoveSlots() {
  $("moveTimes").replaceChildren(); $("moveHint").textContent = "빈 시간을 불러오는 중이에요…"; moveStart = null; renderMoveTimes();
  try {
    const data = await api(`/api/owner/bookings/${moving.id}/slots?menu=${encodeURIComponent($("moveMenu").value)}`);
    moveDays = data.days || {};
  } catch (e) { moveDays = {}; showStatus($("moveStatus"), "err", e.message); }
  renderMoveTimes();
}
function renderMoveTimes() {
  const box = $("moveTimes"); box.replaceChildren();
  const times = moveDays[$("moveDate").value] || [];
  for (const t of times) {
    const btn = document.createElement("button"); btn.type = "button"; btn.className = "time"; btn.textContent = t.label;
    btn.disabled = !t.available; btn.setAttribute("aria-pressed", String(moveStart === t.start));
    btn.addEventListener("click", () => { moveStart = t.start; renderMoveTimes(); });
    box.append(btn);
  }
  if (times.length) $("moveHint").textContent = times.some(t => t.available) ? "" : "이 날은 빈 시간이 없어요.";
  $("moveSave").disabled = moveStart === null;
}
$("moveMenu").addEventListener("change", loadMoveSlots);
$("moveDate").addEventListener("change", () => { moveStart = null; renderMoveTimes(); });
$("moveClose").addEventListener("click", () => moveDialog.close());
$("moveSave").addEventListener("click", async () => {
  const btn = $("moveSave"); btn.disabled = true; btn.textContent = "바꾸는 중…";
  try {
    const r = await api(`/api/owner/bookings/${moving.id}/move`, { method: "POST", body: JSON.stringify({ menu: $("moveMenu").value, date: $("moveDate").value, start: moveStart }) });
    moveDialog.close();
    showStatus($("ownerStatus"), "ok", `${moving.name} 님 예약을 ${r.booking.date_label} ${r.booking.time_label}(으)로 옮기고 변경 문자를 보냈어요.` + (r.waitlist_notified ? ` 빈자리를 기다리던 손님 ${r.waitlist_notified}명에게 알림 문자도 보냈어요.` : ""));
    smsFor = moving.id; ownerDate = r.date;
    loadLedger();
  } catch (e) { showStatus($("moveStatus"), "err", e.message); loadMoveSlots(); }
  finally { btn.textContent = "이 시간으로 변경"; btn.disabled = moveStart === null; }
});

// ===== 시술·가격 관리 =====
let menuItems = [];
let menuEditing = null;   // 고치는 메뉴 (새 메뉴면 null)
const won = n => Number(n).toLocaleString("ko-KR") + "원";
async function loadMenuAdmin() {
  try { const d = await api("/api/owner/menu"); setMenuItems(d); }
  catch (e) { showStatus($("menuStatus"), "err", e.message); }
}
function setMenuItems(d) {
  menuItems = d.menu || [];
  const dl = $("mCats"); dl.replaceChildren();
  for (const c of d.cats || []) { const o = document.createElement("option"); o.value = c; dl.append(o); }
  renderMenuAdmin();
}
function renderMenuAdmin() {
  const box = $("menuAdmin"); box.replaceChildren();
  let cat = null;
  for (const m of menuItems) {
    if (m.cat !== cat) { cat = m.cat; const h = document.createElement("h3"); h.className = "menu-cat"; h.textContent = cat; box.append(h); }
    const row = document.createElement("button"); row.type = "button"; row.className = "menu-row" + (m.hidden ? " hidden-menu" : "");
    const name = document.createElement("span"); name.className = "mr-name"; name.textContent = m.name;
    const info = document.createElement("span"); info.className = "mr-info";
    info.textContent = `${m.min}분 · ${won(m.price)}${m.price_from ? "~" : ""}` + (m.member_price ? ` · 정액권 ${won(m.member_price)}` : "");
    const tags = document.createElement("span"); tags.className = "mr-tags";
    if (m.hidden) tags.append(tag("숨김", "gray"));
    if (m.custom) tags.append(tag("새 시술"));
    else if (m.changed) tags.append(tag("고침"));
    const edit = document.createElement("span"); edit.className = "mr-edit"; edit.textContent = "고치기 ›";
    row.append(name, tags, info, edit);
    row.addEventListener("click", () => openMenuEdit(m));
    box.append(row);
  }
}
function openMenuEdit(m) {
  menuEditing = m;
  $("menuDialogTitle").textContent = m ? "시술 고치기" : "새 시술 추가";
  $("mName").value = m ? m.name : ""; $("mShort").value = m && m.short || ""; $("mCat").value = m ? m.cat : "";
  $("mMin").value = m ? m.min : 60; $("mPrice").value = m ? m.price : ""; $("mMember").value = m && m.member_price || "";
  $("mFrom").checked = !!(m && m.price_from); $("mHidden").checked = !!(m && m.hidden);
  $("menuRestore").hidden = !(m && !m.custom && m.changed);
  $("menuDialogStatus").hidden = true;
  $("menuDialog").showModal();
}
$("menuAddBtn").addEventListener("click", () => openMenuEdit(null));
$("menuClose").addEventListener("click", () => $("menuDialog").close());
$("menuForm").addEventListener("submit", async e => {
  e.preventDefault();
  const body = { name: $("mName").value, short: $("mShort").value, cat: $("mCat").value, min: $("mMin").value,
    price: $("mPrice").value, member_price: $("mMember").value, price_from: $("mFrom").checked, hidden: $("mHidden").checked };
  const btn = $("menuSave"); btn.disabled = true;
  try {
    const d = menuEditing
      ? await api(`/api/owner/menu/${encodeURIComponent(menuEditing.id)}`, { method: "PUT", body: JSON.stringify(body) })
      : await api("/api/owner/menu", { method: "POST", body: JSON.stringify(body) });
    setMenuItems(d);
    $("menuDialog").close();
    showStatus($("menuStatus"), "ok", `${body.name} 시술을 저장했어요. 손님 예약 화면에 바로 반영돼요.`);
    refreshBookingMenu();
  } catch (err) { showStatus($("menuDialogStatus"), "err", err.message); }
  finally { btn.disabled = false; }
});
$("menuRestore").addEventListener("click", async () => {
  try {
    const d = await api(`/api/owner/menu/${encodeURIComponent(menuEditing.id)}/restore`, { method: "POST" });
    setMenuItems(d); $("menuDialog").close();
    showStatus($("menuStatus"), "ok", "처음 값으로 되돌렸어요.");
    refreshBookingMenu();
  } catch (err) { showStatus($("menuDialogStatus"), "err", err.message); }
});
// 전화 예약 양식의 메뉴도 새 가격으로 (다시 불러와요)
function refreshBookingMenu() { if (BookingForm.reload) BookingForm.reload().catch(() => {}); }

// ===== 쉬는 날·휴가 =====
const WEEK_KO = ["일", "월", "화", "수", "목", "금", "토"];
function dateKo(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return `${m}월 ${d}일(${WEEK_KO[new Date(y, m - 1, d).getDay()]})`;
}
let offPending = null;   // 예약이 겹쳐서 확인을 기다리는 등록 내용 (body는 보낼 내용, ids는 확인창에 보여준 예약 번호)
function offBody(extra = {}) {
  return { designer: $("offWho").value, start_date: $("offStart").value, end_date: $("offEnd").value || $("offStart").value,
    reason: $("offReason").value, ...extra };
}
function renderDaysOff(d) {
  const who = $("offWho");
  if (d.designers && who.options.length <= 1) {
    for (const x of d.designers) { const o = document.createElement("option"); o.value = x.id; o.textContent = x.name + " 휴가"; who.append(o); }
  }
  const list = d.days_off || [], box = $("offList"); box.replaceChildren();
  $("offCount").textContent = list.length ? list.length + "건" : "";
  $("offEmpty").hidden = list.length > 0;
  for (const o of list) {
    const row = document.createElement("div"); row.className = "off-row";
    const days = Math.round((new Date(o.end_date) - new Date(o.start_date)) / 86400000) + 1;
    const main = document.createElement("div"); main.className = "off-main";
    const when = document.createElement("b");
    when.textContent = o.start_date === o.end_date ? dateKo(o.start_date) : `${dateKo(o.start_date)} ~ ${dateKo(o.end_date)} (${days}일)`;
    const sub = document.createElement("span"); sub.className = "off-sub";
    sub.textContent = o.designer_name + (o.designer ? " 휴가" : " 휴무") + (o.reason ? " · " + o.reason : "");
    main.append(when, sub);
    if (o.booking_count) {
      const w = document.createElement("span"); w.className = "off-booked";
      w.textContent = `이 기간에 예약 ${o.booking_count}건이 남아 있어요`; main.append(w);
    }
    const del = document.createElement("button"); del.type = "button"; del.className = "btn small ghost"; del.textContent = "지우기";
    del.addEventListener("click", async () => {
      if (del.dataset.sure !== "1") { del.dataset.sure = "1"; del.textContent = "정말 지울까요?"; setTimeout(() => { del.dataset.sure = ""; del.textContent = "지우기"; }, 4000); return; }
      del.disabled = true;
      try {
        renderDaysOff(await api(`/api/owner/days-off/${o.id}`, { method: "DELETE" }));
        showStatus($("offStatus"), "ok", "지웠어요. 그날은 다시 예약을 받아요.");
        afterDaysOffChange();
      } catch (e) { del.disabled = false; showStatus($("offStatus"), "err", e.message); }
    });
    row.append(main, del); box.append(row);
  }
}
async function loadDaysOff() {
  try { renderDaysOff(await api("/api/owner/days-off")); }
  catch (e) { showStatus($("offStatus"), "err", e.message); }
}
function afterDaysOffChange() { refreshBookingMenu(); loadMonth(); }   // 달력과 전화 예약 양식의 날짜도 새로 불러와요
function hideOffWarn() { offPending = null; resetCancelBtn(); $("offWarn").hidden = true; $("offSave").hidden = false; }
async function saveDaysOff(body) {
  const btn = $("offSave"); btn.disabled = true; $("offWarnYes").disabled = true; $("offWarnCancel").disabled = true;
  try {
    const r = await fetch("/api/owner/days-off", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) { showLogin(); return; }
    if (r.status === 409 && data.needs_confirm) {      // 이미 예약이 있어요: 목록을 보여주고 사장님이 정해요
      offPending = { body, ids: data.conflicts.map(c => c.id) };
      $("offStatus").hidden = true;
      $("offWarnTitle").textContent = `⚠️ 이 날 예약 ${data.conflicts.length}건이 있어요. 함께 취소할까요?`;
      resetCancelBtn();
      const ul = $("offWarnList"); ul.replaceChildren();
      for (const c of data.conflicts) {
        const li = document.createElement("li");
        li.textContent = `${c.date_label} ${c.time_label} · ${c.name} · ${c.menu_name} · ${c.designer_name}`; ul.append(li);
      }
      $("offWarn").hidden = false; btn.hidden = true;
      return;
    }
    if (!r.ok) throw new Error(data.error || "등록하지 못했어요.");
    hideOffWarn();
    renderDaysOff(data);
    $("offStart").value = ""; $("offEnd").value = ""; $("offReason").value = "";
    const left = (data.conflicts || []).length, gone = data.canceled || 0;
    showStatus($("offStatus"), "ok", "쉬는 날로 등록했어요. 손님 예약 화면에서 그날은 고를 수 없어요."
      + (gone ? ` 예약 ${gone}건은 취소했고 손님께 취소 문자를 남겼어요.` : "")
      + (left ? ` 이미 있던 예약 ${left}건은 그대로예요. 손님께 직접 연락해 주세요.` : ""));
    afterDaysOffChange();
  } catch (e) { hideOffWarn(); showStatus($("offStatus"), "err", e.message); }
  finally { btn.disabled = false; $("offWarnYes").disabled = false; $("offWarnCancel").disabled = false; }
}
$("offForm").addEventListener("submit", e => { e.preventDefault(); hideOffWarn(); saveDaysOff(offBody()); });
// 예약은 그대로 두고 쉬는 날만 등록
$("offWarnYes").addEventListener("click", () => { if (offPending) saveDaysOff({ ...offPending.body, confirm: true }); });
// 예약도 함께 취소: 한 번 더 눌러야 해요 (잘못 눌러도 바로 취소되지 않게)
let cancelSureTimer = null;
function resetCancelBtn() { clearTimeout(cancelSureTimer); const b = $("offWarnCancel"); b.dataset.sure = ""; b.textContent = "예약도 함께 취소"; }
$("offWarnCancel").addEventListener("click", () => {
  if (!offPending) return;
  const b = $("offWarnCancel");
  if (b.dataset.sure !== "1") {
    b.dataset.sure = "1"; b.textContent = `정말 ${offPending.ids.length}건 취소할까요?`;
    cancelSureTimer = setTimeout(resetCancelBtn, 5000); return;
  }
  resetCancelBtn();
  saveDaysOff({ ...offPending.body, confirm: true, cancel_ids: offPending.ids });
});
$("offWarnNo").addEventListener("click", () => { hideOffWarn(); showStatus($("offStatus"), "info", "등록하지 않았어요."); });
// 입력을 바꾸면 확인 대기는 취소해요 (다른 기간을 확인 없이 등록하는 일이 없게)
for (const id of ["offWho", "offStart", "offEnd"]) $(id).addEventListener("change", hideOffWarn);
$("offStart").addEventListener("change", () => { if ($("offEnd").value && $("offEnd").value < $("offStart").value) $("offEnd").value = ""; $("offEnd").min = $("offStart").value; });

// ===== 시작 =====
(async () => {
  const me = await fetch("/api/owner/me").then(r => r.json()).catch(() => ({ owner: false }));
  if (me.owner) showOwner(); else showLogin();
})();


// ===== 새 예약 알림 (가게 PC에 켜두는 용도) =====
let lastSeenId = null;
let lastChangeId = null;  // 손님이 직접 바꾸거나 취소한 기록 중 마지막으로 본 번호
let watchTimer = null;
let unseen = 0;
let audioCtx = null;
const baseTitle = document.title;
let alertsOn = false;
try { alertsOn = localStorage.getItem("tnl-alerts") === "on"; } catch (e) {}

function setLive(ok, text) {
  $("liveDot").classList.toggle("off", !ok);
  $("liveText").textContent = text;
}

// "띵동" 소리 (따로 소리 파일 없이 브라우저가 직접 만들어요)
function ding() {
  if (!audioCtx) return;
  const now = audioCtx.currentTime;
  [[880, 0], [660, 0.18]].forEach(([freq, t]) => {
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = "sine"; o.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, now + t);
    g.gain.exponentialRampToValueAtTime(0.35, now + t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, now + t + 0.5);
    o.connect(g).connect(audioCtx.destination);
    o.start(now + t); o.stop(now + t + 0.55);
  });
}

function updateAlertButton() {
  $("alertOnBtn").textContent = alertsOn && audioCtx ? "🔔 소리·알림 켜짐" : "🔔 소리·알림 켜기";
  $("alertOnBtn").classList.toggle("ghost", alertsOn && !!audioCtx);
}

// 브라우저는 사람이 한 번 눌러줘야 소리를 낼 수 있어서, 버튼으로 켜요
$("alertOnBtn").addEventListener("click", async () => {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    await audioCtx.resume();
  } catch (e) { audioCtx = null; }
  alertsOn = true;
  try { localStorage.setItem("tnl-alerts", "on"); } catch (e) {}
  if ("Notification" in window && Notification.permission === "default") {
    try { await Notification.requestPermission(); } catch (e) {}
  }
  ding();
  updateAlertButton();
});
// 예전에 켜두었으면, 화면을 처음 누르는 순간 소리를 다시 준비해요
document.addEventListener("pointerdown", () => {
  if (alertsOn && !audioCtx) {
    try { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); audioCtx.resume(); } catch (e) {}
    updateAlertButton();
  }
}, { once: true });

// list: 새 예약, 또는 손님이 바꾸거나 취소한 기록 (kind: "change" | "cancel")
function showNew(list) {
  const box = $("newList");
  for (const b of list) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "new-item" + (b.kind ? " " + b.kind : "");
    const head = b.kind === "cancel" ? "❌ 손님이 예약을 취소했어요" : b.kind === "change" ? "🔄 손님이 예약을 변경했어요" : "🆕 새 예약";
    const title = document.createElement("b"); title.textContent = head;
    const text = document.createElement("span");
    text.textContent = b.kind === "change" ? `${b.name} · ${b.detail}`
      : b.kind === "cancel" ? `${b.date_label} ${b.time_label} · ${b.name} · ${b.menu_name}`
      : `${b.date_label} ${b.time_label} · ${b.name} · ${b.menu_name} (${b.designer_name})` + (b.noshow_count ? ` · ⚠ 노쇼 ${b.noshow_count}회` : "");
    item.append(title, text);
    item.addEventListener("click", () => {
      ownerDate = b.date; loadLedger();
      item.remove(); unseen = Math.max(0, unseen - 1); updateTitle();
      showLedgerTop();
    });
    box.prepend(item);
    if (alertsOn && "Notification" in window && Notification.permission === "granted") {
      try { new Notification(b.kind ? "티앤리 " + head.slice(2).trim() : "티앤리 새 예약", { body: text.textContent, icon: "/static/icons/icon-192.png", tag: (b.kind ? "change-" : "booking-") + b.id }); } catch (e) {}
    }
  }
  unseen += list.length;
  updateTitle();
  if (alertsOn) ding();
}

function updateTitle() { document.title = unseen ? `(${unseen}) 새 알림 · ${baseTitle}` : baseTitle; }
document.addEventListener("visibilitychange", () => { if (!document.hidden) { unseen = 0; updateTitle(); } });

async function checkNew() {
  try {
    const url = lastSeenId === null ? "/api/owner/new" : `/api/owner/new?after=${lastSeenId}&after_change=${lastChangeId || 0}`;
    const data = await api(url);
    if (lastSeenId !== null) {
      const fresh = data.bookings.filter(b => b.source === "online");  // 관리자가 직접 넣은 전화 예약은 알리지 않아요
      const changes = data.changes || [];
      if (fresh.length || changes.length) showNew([...fresh, ...changes]);
      if (data.bookings.length || changes.length) loadLedger();
    }
    lastSeenId = Math.max(lastSeenId || 0, data.latest_id, ...data.bookings.map(b => b.id));
    lastChangeId = Math.max(lastChangeId || 0, data.latest_change_id || 0, ...(data.changes || []).map(c => c.id));
    const t = new Date();
    setLive(true, `새 예약을 30초마다 확인하고 있어요 · 마지막 확인 ${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`);
  } catch (e) {
    setLive(false, "새 예약을 확인하지 못했어요. 인터넷 연결을 확인해 주세요.");
  }
}

function startWatching() {
  if (watchTimer) return;
  updateAlertButton();
  checkNew();
  watchTimer = setInterval(checkNew, 30 * 1000);
}
function stopWatching() { clearInterval(watchTimer); watchTimer = null; lastSeenId = null; lastChangeId = null; }

// ===== 손님 리뷰 관리 (숨기기·다시 보이기·삭제) =====
function reviewStars(n) { return "★★★★★".slice(0, n) + "☆☆☆☆☆".slice(0, 5 - n); }

// 손님별 리뷰 QR (손님 폰으로 찍으면 바로 리뷰 쓰기)
function openQr(b) {
  $("qrTitle").textContent = `${b.name} 님 리뷰 QR`;
  $("qrImg").src = `/api/owner/bookings/${b.id}/review-qr.svg`;
  $("qrDialog").showModal();
}
$("qrClose").addEventListener("click", () => $("qrDialog").close());
$("qrDialog").addEventListener("close", () => { $("qrImg").removeAttribute("src"); loadLedger(); loadReviews(); });

async function loadReviews() {
  if (!$("counterQr").getAttribute("src")) $("counterQr").src = "/api/owner/review-qr.svg";
  try {
    const data = await api("/api/owner/reviews");
    const list = $("reviewAdmin"); list.replaceChildren();
    const hiddenN = data.reviews.filter(r => r.hidden).length;
    $("reviewCount").textContent = data.reviews.length ? `${data.reviews.length}개` + (hiddenN ? ` · 숨김 ${hiddenN}` : "") : "";
    if (!data.reviews.length) {
      const p = document.createElement("p"); p.className = "hint"; p.textContent = "아직 리뷰가 없어요.";
      list.append(p); return;
    }
    for (const r of data.reviews) list.append(reviewAdminCard(r));
  } catch (e) { showStatus($("reviewStatus"), "err", e.message); }
}

function reviewAdminCard(r) {
  const el = document.createElement("div"); el.className = "card rv-admin" + (r.hidden ? " canceled" : "");
  const top = document.createElement("div"); top.className = "card-top";
  const st = document.createElement("span"); st.className = "stars"; st.textContent = reviewStars(r.rating);
  const who = document.createElement("span"); who.className = "who"; who.textContent = r.name;
  top.append(st, who);
  if (r.hidden) top.append(tag("숨김", "gray"));
  const meta = document.createElement("div"); meta.className = "meta";
  meta.textContent = `${r.menu_name} · ${r.visit_label} · 작성 ${r.created_at.slice(0, 10)}`;
  const text = document.createElement("p"); text.className = "rv-text"; text.textContent = r.text;
  const row = document.createElement("div"); row.className = "row";
  const toggle = document.createElement("button"); toggle.type = "button"; toggle.className = "btn small ghost";
  toggle.textContent = r.hidden ? "다시 보이기" : "숨기기";
  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    try { await api(`/api/owner/reviews/${r.id}/hidden`, { method: "POST", body: JSON.stringify({ hidden: !r.hidden }) });
      showStatus($("reviewStatus"), "ok", r.hidden ? "리뷰를 다시 보이게 했어요." : "리뷰를 숨겼어요."); }
    catch (e) { showStatus($("reviewStatus"), "err", e.message); }
    loadReviews();
  });
  row.append(toggle, confirmButton("삭제", "정말 삭제할까요?", "danger", async () => {
    try { await api(`/api/owner/reviews/${r.id}`, { method: "DELETE" }); showStatus($("reviewStatus"), "ok", "리뷰를 삭제했어요."); }
    catch (e) { showStatus($("reviewStatus"), "err", e.message); }
    loadReviews();
  }));
  el.append(top, meta, text);
  if (r.photos && r.photos.length) {
    el.append(ReviewPhotos.strip(r.photos, { onDelete: async p => {
      try { await api(`/api/owner/reviews/photos/${p.id}`, { method: "DELETE" }); showStatus($("reviewStatus"), "ok", "사진을 지웠어요."); }
      catch (e) { showStatus($("reviewStatus"), "err", e.message); }
      loadReviews();
    } }));
  }
  el.append(row);
  return el;
}


// ===== 디자인 사진 (첫 화면 슬라이드) =====
// 사진은 휴대폰·PC에서 먼저 줄인 뒤(ReviewPhotos와 같은 방식) 한 장씩 차례로 올려요
let designMenusReady = false;
async function loadDesigns() {
  try {
    if (!designMenusReady) {
      const cfg = await fetch("/api/config").then(r => r.json());
      for (const m of cfg.menu || []) { const o = document.createElement("option"); o.value = m.id; o.textContent = m.name; $("designMenu").append(o); }
      designMenusReady = true;
    }
    const data = await api("/api/owner/designs");
    $("designCount").textContent = `${data.designs.length} / ${data.max}장`;
    const list = $("designList"); list.replaceChildren();
    if (!data.designs.length) { const p = document.createElement("p"); p.className = "hint"; p.textContent = "아직 올린 사진이 없어요."; list.append(p); return; }
    const strip = ReviewPhotos.strip(data.designs, { onDelete: async p => {
      try { await api(`/api/owner/designs/${p.id}`, { method: "DELETE" }); showStatus($("designStatus"), "ok", "사진을 지웠어요."); }
      catch (e) { showStatus($("designStatus"), "err", e.message); }
      loadDesigns();
    } });
    strip.classList.add("design-grid");
    // 사진마다 시술 이름을 아래에 적어줘요
    [...strip.children].forEach((cell, i) => {
      const cap = document.createElement("span"); cap.className = "design-cap"; cap.textContent = data.designs[i].menu_name || "시술 없음";
      cell.append(cap);
    });
    list.append(strip);
  } catch (e) { showStatus($("designStatus"), "err", e.message); }
}

$("designFile").addEventListener("change", async e => {
  const files = [...e.target.files]; e.target.value = "";
  if (!files.length) return;
  const label = $("designPickBtn"), st = $("designStatus");
  label.classList.add("disabled");
  let ok = 0, fail = "";
  for (const [i, f] of files.entries()) {
    showStatus(st, "ok", `사진 올리는 중… (${i + 1}/${files.length})`);
    try {
      const blob = await ReviewPhotos.shrink(f);
      const fd = new FormData(); fd.append("menu", $("designMenu").value); fd.append("photo", blob, "design.jpg");
      await api("/api/owner/designs", { method: "POST", body: fd, headers: {} });
      ok++;
    } catch (err) { fail = err.message; if (/까지/.test(fail)) break; }
  }
  label.classList.remove("disabled");
  showStatus(st, fail ? "err" : "ok", fail ? `${ok}장 올렸어요. ${fail}` : `${ok}장 올렸어요. 첫 화면 슬라이드에 바로 보여요.`);
  loadDesigns();
});


// ===== 왼쪽 위 메뉴: 예약 관리 / 매출 / 손님 리뷰 관리 / 메인 화면 관리 … =====
// 주소 뒤 #reviews, #home 으로 화면을 나눠요 (뒤로가기 버튼도 돼요). 새 예약 확인·알림은 어느 화면에서든 계속 돌아가요.
const adminDrawer = $("adminDrawer");
$("adminMenuBtn").addEventListener("click", () => adminDrawer.showModal());
$("adminMenuClose").addEventListener("click", () => adminDrawer.close());
adminDrawer.addEventListener("click", e => { if (e.target === adminDrawer) adminDrawer.close(); });
function showView() {
  const want = { "#sales": "sales", "#reviews": "reviews", "#home": "home", "#menu": "menu", "#daysoff": "daysoff" }[location.hash] || "main";
  document.querySelectorAll(".owner-panel").forEach(p => { p.hidden = p.dataset.view !== want; });
  document.querySelectorAll("#adminNav a, #sideNavLinks a").forEach(a => a.setAttribute("aria-current", a.dataset.go === want ? "page" : "false"));
  if (want === "sales") { weekDate = null; loadWeek(); }
  if (want === "reviews") loadReviews();
  if (want === "home") loadDesigns();
  if (want === "menu") loadMenuAdmin();
  if (want === "daysoff") loadDaysOff();
  window.scrollTo(0, 0);
}
$("sideOut").addEventListener("click", () => $("logoutBtn").click());
function goView(name) {
  const hash = name === "main" ? "" : "#" + name;
  if (location.hash !== hash) history.pushState(null, "", location.pathname + hash);
  if (adminDrawer.open) { adminDrawer.close(); setTimeout(showViewSmooth, 200); } else showViewSmooth();  // 메뉴가 닫힌 뒤 화면을 바꿔요
}
document.querySelectorAll("#adminNav a, #sideNavLinks a").forEach(a => a.addEventListener("click", e => { e.preventDefault(); goView(a.dataset.go); }));
// 관리자 화면 안에서 바꿀 때도 부드럽게 겹쳐 바뀌어요
// 관리자 메뉴: 선택 표시가 새로 고른 칸으로 미끄러져 가요
function moveNavIndicator() {
  for (const nav of [$("sideNavLinks"), $("adminNav")]) {
    if (!nav) continue;
    let ind = nav.querySelector(".nav-ind");
    if (!ind) { ind = document.createElement("span"); ind.className = "nav-ind"; ind.setAttribute("aria-hidden", "true"); nav.prepend(ind); }
    const cur = nav.querySelector('a[aria-current="page"]');
    if (!cur || !cur.offsetHeight) { ind.style.opacity = "0"; continue; }
    ind.style.opacity = "1";
    ind.style.height = cur.offsetHeight + "px";
    ind.style.transform = `translateY(${cur.offsetTop}px)`;
  }
}
// 화면은 아래에서 위로 살짝 올라와요 (메뉴는 제자리)
function viewIndex() {
  const want = { "#sales": "sales", "#reviews": "reviews", "#home": "home", "#menu": "menu", "#daysoff": "daysoff" }[location.hash] || "main";
  return [...document.querySelectorAll("#sideNavLinks a")].findIndex(a => a.dataset.go === want);
}
let shownIndex = viewIndex();
function showViewSmooth() {
  const to = viewIndex(), dir = to < shownIndex ? "back" : "forward"; shownIndex = to;  // 위 메뉴로 가면 뒤로, 아래 메뉴로 가면 앞으로
  const after = () => { showView(); moveNavIndicator(); };
  if (document.startViewTransition) {
    try { document.startViewTransition({ update: after, types: ["panel", dir] }); return; } catch (e) { /* 옛 브라우저 */ }
    document.startViewTransition(after);
  } else after();
}
window.addEventListener("popstate", showViewSmooth);
showView();
requestAnimationFrame(moveNavIndicator);
window.addEventListener("resize", moveNavIndicator);
$("adminMenuBtn").addEventListener("click", () => requestAnimationFrame(moveNavIndicator));

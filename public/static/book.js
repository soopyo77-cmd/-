// book.html 화면의 동작 (보안 규칙 때문에 HTML 안이 아니라 따로 파일로 둬요)
// 손님 화면: 공통 예약 양식(booking-form.js)을 '손님' 모드로 띄워요
// 내 예약 화면의 [예약 변경하기]로 오면 (/book?change=확인링크값) 변경 모드예요
const changeToken = (new URLSearchParams(location.search).get("change") || "").match(/^[A-Za-z0-9_-]{10,64}$/)?.[0] || null;

async function loadChange() {
  if (!changeToken) return null;
  const r = await fetch("/api/my/" + encodeURIComponent(changeToken), { cache: "no-store" }).catch(() => null);
  const data = r && await r.json().catch(() => null);
  const b = data && data.bookings && data.bookings[0];
  const title = document.getElementById("pageTitle");
  title.textContent = "예약 변경";
  document.title = "예약 변경 · 티앤리 동탄호수점";
  document.getElementById("custStep").hidden = true;
  const box = document.getElementById("changeFrom");
  box.hidden = false;
  const dl = document.getElementById("changeFromList");
  if (!b || !b.can_change) {
    // 바꿀 수 없는 예약이면 이유를 보여주고 내 예약 화면으로 안내해요
    document.getElementById("bookView").querySelectorAll("section:not(#changeFrom)").forEach(s => { s.hidden = true; });
    box.querySelector("h2").textContent = "예약을 변경할 수 없어요";
    box.querySelector(".hint").textContent = (b && b.change_note) || (data && data.error) || "예약을 찾지 못했어요. 가게로 연락 주세요.";
    const back = document.createElement("a"); back.className = "btn ghost"; back.href = "/my/" + changeToken; back.textContent = "내 예약 확인으로 돌아가기";
    box.append(back);
    return false;
  }
  for (const [k, v] of [["시술", b.menu_name], ["일시", `${b.date_label} ${b.time_label}`], ["예약번호", b.code || "-"]]) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    dl.append(dt, dd);
  }
  return b;
}

// ===== 빈자리 알림 (원하는 시간이 꽉 찼을 때) =====
let waitFor = null;  // { menu, date }
const nowMin = () => { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); };
const todayStr = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
function onTimes({ menu, date, times, loading }) {
  const box = document.getElementById("waitBox");
  if (!menu || !date || loading || !times.length) { box.hidden = true; return; }
  // 꽉 찬 시간 (지난 시간 빼고). 빈 시간이 하나도 없으면 '아무 시간이나'도 고를 수 있어요
  const menuMin = (BookingForm.getConfig().menu.find(m => m.id === menu) || { min: 0 }).min;
  const lastStart = Math.max(...times.map(t => t.start)) + 30;  // 영업 끝 시각
  const full = times.filter(t => !t.available && t.start + menuMin <= lastStart && !(date === todayStr() && t.start <= nowMin()));
  const noneFree = !times.some(t => t.available);
  if (!full.length) { box.hidden = true; return; }
  const key = menu + "|" + date;
  if (!waitFor || waitFor.key !== key) {
    const sel = document.getElementById("waitTime"); sel.replaceChildren();
    if (noneFree) { const o = document.createElement("option"); o.value = "any"; o.textContent = "아무 시간이나 (그날 자리가 나면)"; sel.append(o); }
    for (const t of full) { const o = document.createElement("option"); o.value = t.start; o.textContent = t.label; sel.append(o); }
    document.getElementById("waitStatus").hidden = true;
  }
  waitFor = { key, menu, date };
  box.hidden = false;
}
document.getElementById("waitOpen").addEventListener("click", () => {
  const f = document.getElementById("waitForm"), btn = document.getElementById("waitOpen");
  f.hidden = !f.hidden; btn.setAttribute("aria-expanded", String(!f.hidden));
  // 예약자 정보 칸에 이미 적었으면 가져와요
  if (!f.hidden) {
    if (!document.getElementById("waitName").value) document.getElementById("waitName").value = document.getElementById("custName").value;
    if (!document.getElementById("waitPhone").value) document.getElementById("waitPhone").value = document.getElementById("custPhone").value;
  }
});
document.getElementById("waitPhone").addEventListener("input", e => {
  const d = e.target.value.replace(/\D/g, "").slice(0, 11);
  e.target.value = d.length < 4 ? d : d.length < 8 ? d.slice(0, 3) + "-" + d.slice(3) : d.slice(0, 3) + "-" + d.slice(3, d.length - 4) + "-" + d.slice(-4);
});
document.getElementById("waitForm").addEventListener("submit", async e => {
  e.preventDefault();
  const st = document.getElementById("waitStatus"), btn = document.getElementById("waitBtn");
  const show = (kind, text) => { st.className = "status " + kind; st.textContent = text; st.hidden = false; };
  if (!waitFor) return;
  btn.disabled = true; btn.textContent = "신청하는 중…";
  try {
    const sel = document.getElementById("waitTime");
    const r = await fetch("/api/waitlist", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
      menu: waitFor.menu, date: waitFor.date, start: sel.value === "any" ? null : Number(sel.value),
      name: document.getElementById("waitName").value.trim(), phone: document.getElementById("waitPhone").value,
      agree: document.getElementById("waitAgree").checked, website: document.getElementById("website").value }) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "신청하지 못했어요. 다시 눌러 주세요.");
    const label = sel.options[sel.selectedIndex].textContent.replace(/ \(.*\)$/, "");
    show("ok", data.already ? "이미 신청돼 있어요. 자리가 나면 문자로 알려드릴게요."
      : `🔔 신청됐어요. ${label} 자리가 나면 문자로 알려드릴게요.`);
  } catch (err) {
    show("err", err instanceof TypeError ? "인터넷 연결을 확인하고 다시 눌러 주세요." : err.message);
  } finally { btn.disabled = false; btn.textContent = "빈자리 알림 신청"; }
});

loadChange().then(from => { if (from === false) return; return BookingForm.start({
  endpoint: "/api/bookings",
  change: from ? changeToken : null,
  changeFrom: from,
  onTimes: from ? null : onTimes,
  onDone(result, phone) {
    if (from) { location.href = "/my/" + changeToken + "?changed=1"; return; }
    document.getElementById("doneTo").textContent = "받는 사람: " + phone;
    document.getElementById("doneSms").textContent = result.sms;
    document.getElementById("doneCode").textContent = result.booking.code || "";
    if (result.booking.my_url && result.booking.my_url.startsWith("/my/")) {
      document.getElementById("doneMy").href = result.booking.my_url;
      // 방금 한 예약을 바로 바꿀 수 있게 예약 변경 화면으로 보내요
      document.getElementById("doneChange").href = "/book?change=" + encodeURIComponent(result.booking.my_url.slice(4));
    }
    document.getElementById("bookView").hidden = true;
    document.getElementById("doneView").hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}); }).catch(() => {});  // 불러오기에 실패하면 화면 위쪽에 이유가 나와요

// 예약번호 복사 버튼
document.getElementById("copyCode").addEventListener("click", async () => {
  const btn = document.getElementById("copyCode");
  const code = document.getElementById("doneCode").textContent.trim();
  if (!code) return;
  try {
    await navigator.clipboard.writeText(code);
  } catch (e) {
    // 복사가 막힌 휴대폰에서는 글자를 선택해 둬서, 길게 눌러 복사할 수 있게 해요
    const range = document.createRange();
    range.selectNodeContents(document.getElementById("doneCode"));
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
    btn.textContent = "선택됨";
    setTimeout(() => { btn.textContent = "복사"; }, 1500);
    return;
  }
  btn.textContent = "복사됨 ✓";
  btn.classList.add("done");
  setTimeout(() => { btn.textContent = "복사"; btn.classList.remove("done"); }, 1500);
});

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

loadChange().then(from => { if (from === false) return; return BookingForm.start({
  endpoint: "/api/bookings",
  change: from ? changeToken : null,
  changeFrom: from,
  onDone(result, phone) {
    if (from) { location.href = "/my/" + changeToken + "?changed=1"; return; }
    document.getElementById("doneTo").textContent = "받는 사람: " + phone;
    document.getElementById("doneSms").textContent = result.sms;
    document.getElementById("doneCode").textContent = result.booking.code || "";
    if (result.booking.my_url && result.booking.my_url.startsWith("/my/")) document.getElementById("doneMy").href = result.booking.my_url;
    document.getElementById("bookView").hidden = true;
    document.getElementById("doneView").hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}); }).catch(() => {});  // 불러오기에 실패하면 화면 위쪽에 이유가 나와요
document.getElementById("againBtn").addEventListener("click", () => {
  BookingForm.reset();
  document.getElementById("doneView").hidden = true;
  document.getElementById("bookView").hidden = false;
});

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

// my.html 화면의 동작: 확인 링크(/my/비밀값)로 오면 바로 보여주고, 아니면 번호 + 예약번호로 찾아요
const $ = id => document.getElementById(id);
const STATUS = { booked: "예약 확정", canceled: "취소됨", done: "방문 완료" };

function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

function formatPhone(v) {
  const d = String(v).replace(/\D/g, "").slice(0, 11);
  if (d.length < 4) return d;
  if (d.length < 8) return d.slice(0, 3) + "-" + d.slice(3);
  return d.slice(0, 3) + "-" + d.slice(3, d.length - 4) + "-" + d.slice(-4);
}

function render(bookings) {
  const box = $("result"); box.replaceChildren();
  for (const b of bookings) {
    const card = document.createElement("div");
    card.className = "bk-card " + b.status;
    const st = document.createElement("span"); st.className = "bk-status " + b.status; st.textContent = STATUS[b.status] || b.status;
    const when = document.createElement("div"); when.className = "bk-when"; when.textContent = `${b.date_label} ${b.time_label}`;
    const dl = document.createElement("dl"); dl.className = "summary";
    for (const [k, v] of [["시술", b.menu_name], ["가격", b.price], ["선생님", b.designer_name], ["예약자", `${b.name} · ${b.phone}`], ["예약번호", b.code || "-"]]) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v;
      dl.append(dt, dd);
    }
    card.append(st, when, dl);
    box.append(card);
  }
  $("resultBox").hidden = false;
  $("lookupBox").hidden = true;
}

// 가게 전화번호
fetch("/api/config").then(r => r.ok ? r.json() : null).then(d => {
  if (d && d.shop && d.shop.phone) $("callBtn").href = "tel:" + d.shop.phone.replace(/[^0-9+]/g, "");
  const ku = d && d.shop && d.shop.kakao_url;
  if (ku && ku.startsWith("https://pf.kakao.com/")) { $("kakaoBtn").href = ku; $("kakaoBtn").hidden = false; }
}).catch(() => {});

// 1) 확인 링크로 들어온 경우
const token = (location.pathname.match(/^\/my\/([A-Za-z0-9_-]{10,64})\/?$/) || [])[1];
if (token) {
  $("lookupBox").hidden = true;
  fetch("/api/my/" + encodeURIComponent(token), { cache: "no-store" }).then(async r => {
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.bookings) { render(data.bookings); return; }
    $("lookupBox").hidden = false;
    showStatus($("lookupStatus"), "err", data.error || "예약을 찾을 수 없어요. 번호와 예약번호로 찾아 주세요.");
  }).catch(() => { $("lookupBox").hidden = false; showStatus($("lookupStatus"), "err", "인터넷 연결을 확인하고 다시 시도해 주세요."); });
}

// 2) 번호 + 예약번호로 찾기
$("phone").addEventListener("input", e => { e.target.value = formatPhone(e.target.value); });
$("code").addEventListener("input", e => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ""); });
$("lookupForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = $("lookupBtn");
  btn.disabled = true; btn.textContent = "찾는 중…";
  try {
    const r = await fetch("/api/my/lookup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: $("phone").value, code: $("code").value }) });
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.bookings) {
      render(data.bookings);
      // 주소창에는 확인 링크를 남겨서, 즐겨찾기하면 다음에 바로 볼 수 있어요
      if (data.my_url && data.my_url.startsWith("/my/")) history.replaceState(null, "", data.my_url);
    } else showStatus($("lookupStatus"), "err", data.error || "예약을 찾지 못했어요.");
  } catch (err) {
    showStatus($("lookupStatus"), "err", "인터넷 연결을 확인하고 다시 시도해 주세요.");
  } finally {
    btn.disabled = false; btn.textContent = "예약 확인하기";
  }
});

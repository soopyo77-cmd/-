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

let shown = [];      // 지금 화면에 보이는 예약
let myToken = null;  // 이 예약의 확인 링크 값 (리뷰 쓰기·지우기에 써요)

function stars(n) { return "★★★★★".slice(0, n) + "☆☆☆☆☆".slice(0, 5 - n); }

// 내가 쓴 리뷰 (지우기 버튼 포함)
function myReview(b) {
  const box = document.createElement("div"); box.className = "rv-mine";
  const h = document.createElement("h3"); h.textContent = "내가 남긴 리뷰";
  const st = document.createElement("span"); st.className = "stars"; st.textContent = stars(b.review.rating);
  st.setAttribute("role", "img"); st.setAttribute("aria-label", `별점 ${b.review.rating}점`);
  const text = document.createElement("p"); text.className = "rv-text"; text.textContent = b.review.text;
  box.append(h, st, text);
  if (b.review.hidden) {
    const note = document.createElement("p"); note.className = "hint"; note.textContent = "가게에서 숨긴 리뷰라 리뷰 보기 화면에는 보이지 않아요.";
    box.append(note);
  }
  const del = document.createElement("button"); del.type = "button"; del.className = "btn small ghost danger"; del.textContent = "리뷰 지우기";
  const status = document.createElement("div"); status.className = "status"; status.hidden = true;
  let armed = false;
  del.addEventListener("click", async () => {
    if (!armed) { armed = true; del.textContent = "정말 지울까요?"; return; }
    del.disabled = true;
    try {
      const r = await fetch("/api/reviews/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: myToken }) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || "리뷰를 지우지 못했어요.");
      b.review = null; b.can_review = true; render(shown);
    } catch (e) {
      del.disabled = false; armed = false; del.textContent = "리뷰 지우기";
      showStatus(status, "err", e instanceof TypeError ? "인터넷 연결을 확인하고 다시 시도해 주세요." : e.message);
    }
  });
  box.append(del, status);
  return box;
}

// 리뷰 쓰기 칸 (방문을 마친 예약에만 보여요)
function reviewForm(b) {
  const form = document.createElement("form"); form.className = "rv-form col";
  const h = document.createElement("h3"); h.textContent = "리뷰 남기기";
  let rating = 0;
  const pick = document.createElement("div"); pick.className = "star-pick"; pick.setAttribute("role", "radiogroup"); pick.setAttribute("aria-label", "별점");
  const btns = [];
  for (let i = 1; i <= 5; i++) {
    const s = document.createElement("button"); s.type = "button"; s.textContent = "★";
    s.setAttribute("role", "radio"); s.setAttribute("aria-label", `${i}점`); s.setAttribute("aria-checked", "false");
    s.addEventListener("click", () => {
      rating = i;
      btns.forEach((x, k) => { x.classList.toggle("on", k < i); x.setAttribute("aria-checked", String(k + 1 === i)); });
    });
    btns.push(s); pick.append(s);
  }
  const label = document.createElement("label"); label.className = "field";
  const span = document.createElement("span"); span.textContent = "후기";
  const ta = document.createElement("textarea"); ta.maxLength = 500; ta.rows = 4; ta.placeholder = "시술은 어떠셨나요? 디자인, 유지력, 분위기 등 자유롭게 남겨 주세요.";
  label.append(span, ta);
  const count = document.createElement("p"); count.className = "hint rv-len"; count.textContent = "0 / 500";
  ta.addEventListener("input", () => { count.textContent = `${ta.value.length} / 500`; });
  const note = document.createElement("p"); note.className = "hint"; note.textContent = `이름은 ${b.name}처럼 가려서 보여요. 휴대폰 번호는 보이지 않아요.`;
  const submit = document.createElement("button"); submit.className = "btn"; submit.type = "submit"; submit.textContent = "리뷰 등록하기";
  const status = document.createElement("div"); status.className = "status"; status.hidden = true;
  form.append(h, pick, label, count, note, submit, status);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (!rating) { showStatus(status, "err", "별점을 골라 주세요."); return; }
    if (ta.value.trim().length < 5) { showStatus(status, "err", "후기를 5자 이상 써 주세요."); return; }
    submit.disabled = true; submit.textContent = "등록하는 중…";
    try {
      const r = await fetch("/api/reviews", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: myToken, rating, text: ta.value }) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || "리뷰를 등록하지 못했어요.");
      b.review = data.review; b.can_review = false; b.justReviewed = true; render(shown);
    } catch (err) {
      submit.disabled = false; submit.textContent = "리뷰 등록하기";
      showStatus(status, "err", err instanceof TypeError ? "인터넷 연결을 확인하고 다시 시도해 주세요." : err.message);
    }
  });
  return form;
}

function render(bookings) {
  shown = bookings;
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
    if (myToken && b.review) {
      if (b.justReviewed) {
        const ok = document.createElement("div"); ok.className = "status ok";
        const link = document.createElement("a"); link.href = "/reviews"; link.textContent = "리뷰 보기";
        ok.append("리뷰를 남겨 주셔서 감사해요! ", link);
        card.append(ok);
      }
      card.append(myReview(b));
    } else if (myToken && b.can_review) card.append(reviewForm(b));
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
  myToken = token;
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
      if (data.my_url && data.my_url.startsWith("/my/")) myToken = data.my_url.slice(4);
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

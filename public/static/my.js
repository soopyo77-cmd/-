// my.html 화면의 동작: 확인 링크(/my/비밀값)로 오면 바로 보여주고, 아니면 예약번호로 찾아요
const $ = id => document.getElementById(id);
const STATUS = { booked: "예약 확정", canceled: "취소됨", done: "방문 완료", noshow: "방문하지 않음" };

function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

let shown = [];      // 지금 화면에 보이는 예약
let myToken = null;  // 이 예약의 확인 링크 값 (리뷰 쓰기·지우기에 써요)
const wantReview = location.hash === "#review";  // 가게에서 보여준 리뷰 QR로 들어왔는지

const stars = ReviewForm.stars;

// 내가 쓴 리뷰 (지우기 버튼 포함)
function myReview(b) {
  const box = document.createElement("div"); box.className = "rv-mine";
  const h = document.createElement("h3"); h.textContent = "내가 남긴 리뷰";
  const st = document.createElement("span"); st.className = "stars"; st.textContent = stars(b.review.rating);
  st.setAttribute("role", "img"); st.setAttribute("aria-label", `별점 ${b.review.rating}점`);
  const text = document.createElement("p"); text.className = "rv-text"; text.textContent = b.review.text;
  box.append(h, st, text);
  if (b.review.photos && b.review.photos.length) box.append(ReviewPhotos.strip(b.review.photos, { info: b.review }));
  if (!b.review.hidden) {
    // 네이버에도 남기기 (글 복사 + 네이버 리뷰 화면). 삭제 버튼 위에 넣어요
    const slot = document.createElement("div"); box.append(slot);
    shopReady.then(shop => { const nb = ReviewForm.naverBox(b.review.text, shop && shop.naver_review_url); if (nb) slot.replaceWith(nb); else slot.remove(); });
  }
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
  const all = document.createElement("a"); all.className = "btn small ghost"; all.href = "/reviews"; all.textContent = "모든 손님 리뷰 보기";
  const btns = document.createElement("div"); btns.className = "row-btns"; btns.append(all, del);
  box.append(btns, status);
  return box;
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
      card.append(myReview(b));
    } else if (myToken && b.can_review) {
      // 다 쓰면 모든 손님 리뷰가 보이는 화면으로 가요 (방금 쓴 리뷰가 맨 위에 표시돼요)
      card.append(ReviewForm.build({ cred: { token: myToken }, maskedName: b.name, menuName: b.menu_name, points: b.review_points || [], onDone: ReviewForm.goToList }));
    } else if (myToken && b.review_note && (b.status === "done" || wantReview)) {
      // 7일이 지났거나, 시술 전에 리뷰 QR을 찍은 경우
      const note = document.createElement("p"); note.className = "hint rv-note"; note.textContent = b.review_note;
      card.append(note);
    }
    box.append(card);
  }
  showChangeButtons(bookings);
  $("resultBox").hidden = false;
  $("lookupBox").hidden = true;
  // 리뷰 QR로 들어왔으면 리뷰 칸을 바로 보여줘요
  const target = wantReview && box.querySelector(".rv-form, .rv-mine, .rv-note");
  if (target) { $("resultTitle").textContent = "리뷰 남기기"; target.scrollIntoView({ block: "center" }); }
}

// 아래 버튼: 바꿀 수 있는 예약이면 [예약 변경하기] [예약 취소하기], 아니면 [가게에 전화하기] [새로 예약하기]
function showChangeButtons(bookings) {
  const b = myToken && bookings.find(x => x.status === "booked");
  const can = !!(b && b.can_change);
  $("changeBtns").hidden = !can;
  $("otherBtns").hidden = can;
  if (can) {
    $("changeBtn").href = "/book?change=" + encodeURIComponent(myToken);
    $("changeHint").textContent = "예약 3시간 전까지 직접 변경하거나 취소할 수 있어요.";
  } else if (b && b.change_note) {
    $("changeHint").textContent = b.change_note;
  } else {
    $("changeHint").textContent = bookings.some(x => x.status === "booked") ? "변경이나 취소는 가게로 연락 주세요." : "";
  }
  $("changeHint").hidden = !$("changeHint").textContent;
}
// [예약 취소하기] → 확인 창 (아니요 / 취소할게요) → 체크 표시와 함께 "예약이 취소되었어요"
const pop = $("cancelPop");
$("cancelBtn").addEventListener("click", () => {
  const b = shown.find(x => x.status === "booked");
  $("cpWhen").replaceChildren(...(b ? [`${b.date_label} ${b.time_label}`, Object.assign(document.createElement("span"), { textContent: b.menu_name })] : []));
  $("cpAsk").hidden = false; $("cpDone").hidden = true; $("cpStatus").hidden = true;
  $("cpYes").disabled = false; $("cpYes").textContent = "취소할게요";
  pop.classList.remove("closing");
  pop.showModal();
  $("cpNo").focus();
});
function closePop() {
  if (!pop.open || pop.classList.contains("closing")) return;
  pop.classList.add("closing");
  setTimeout(() => { pop.close(); pop.classList.remove("closing"); }, 160);
}
$("cpNo").addEventListener("click", closePop);
$("cpOk").addEventListener("click", closePop);
pop.addEventListener("click", e => { if (e.target === pop && $("cpDone").hidden === false) closePop(); else if (e.target === pop && !$("cpYes").disabled) closePop(); });
pop.addEventListener("cancel", e => { if ($("cpYes").disabled && $("cpDone").hidden) e.preventDefault(); });  // 취소하는 중에는 닫히지 않게
$("cpYes").addEventListener("click", async () => {
  const yes = $("cpYes");
  yes.disabled = true; yes.textContent = "취소하는 중…";
  try {
    const r = await fetch("/api/my/" + encodeURIComponent(myToken) + "/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "취소하지 못했어요. 가게로 연락 주세요.");
    render(data.bookings);
    $("cpAsk").hidden = true; $("cpDone").hidden = false;
    $("cpDoneTitle").focus();
  } catch (e) {
    yes.disabled = false; yes.textContent = "취소할게요";
    showStatus($("cpStatus"), "err", e instanceof TypeError ? "인터넷 연결을 확인하고 다시 시도해 주세요." : e.message);
  }
});
if (new URLSearchParams(location.search).get("changed") === "1") {
  // 예약 변경 화면에서 돌아왔을 때
  showStatus($("changeStatus"), "ok", "예약이 변경됐어요. 바뀐 내용으로 문자를 보내드렸어요.");
}

// 가게 전화번호
const shopReady = fetch("/api/config").then(r => r.ok ? r.json() : null).then(d => {
  if (d && d.shop && d.shop.phone) $("callBtn").href = "tel:" + d.shop.phone.replace(/[^0-9+]/g, "");
  const ku = d && d.shop && d.shop.kakao_url;
  if (ku && ku.startsWith("https://pf.kakao.com/")) { $("kakaoBtn").href = ku; $("kakaoBtn").hidden = false; }
  return d && d.shop;
}).catch(() => null);

// 1) 확인 링크로 들어온 경우
const token = (location.pathname.match(/^\/my\/([A-Za-z0-9_-]{10,64})\/?$/) || [])[1];
if (token) {
  myToken = token;
  $("lookupBox").hidden = true;
  fetch("/api/my/" + encodeURIComponent(token), { cache: "no-store" }).then(async r => {
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.bookings) { render(data.bookings); return; }
    $("lookupBox").hidden = false;
    showStatus($("lookupStatus"), "err", data.error || "예약을 찾을 수 없어요. 예약번호로 찾아 주세요.");
  }).catch(() => { $("lookupBox").hidden = false; showStatus($("lookupStatus"), "err", "인터넷 연결을 확인하고 다시 시도해 주세요."); });
}

// 2) 예약번호로 찾기
$("code").addEventListener("input", e => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ""); });
$("lookupForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = $("lookupBtn");
  btn.disabled = true; btn.textContent = "찾는 중…";
  try {
    const r = await fetch("/api/my/lookup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: $("code").value }) });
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

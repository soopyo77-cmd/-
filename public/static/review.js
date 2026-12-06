// review.html: 리뷰 쓰기 — 예약번호 8자리만 넣고 리뷰를 써요 (가게 카운터 QR, 리뷰 화면의 [리뷰 쓰기])
const $ = id => document.getElementById(id);
function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

// 예약번호: 영문 대문자·숫자만 (소문자로 쳐도 대문자로 바꿔요)
$("code").addEventListener("input", e => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8); });

function openForm(b) {
  const box = $("formBox"); box.replaceChildren();
  const what = document.createElement("p"); what.className = "rv-for";
  what.textContent = `${b.date_label} 방문`;
  box.append(what, ReviewForm.build({ cred: { ticket: b.ticket }, maskedName: b.name, menuName: b.menu_name, points: b.review_points || [], title: "별점과 후기", onDone: ReviewForm.goToList }));
}

function showBookings(list) {
  $("findBox").hidden = true; $("writeBox").hidden = false;
  const pick = $("pickBox"); pick.replaceChildren();
  if (list.length > 1) {
    // 일주일 안에 여러 번 다녀가셨으면 어떤 시술의 리뷰인지 골라요
    const p = document.createElement("p"); p.className = "hint"; p.textContent = "어떤 시술의 리뷰를 남길까요?";
    const row = document.createElement("div"); row.className = "chips";
    list.forEach((b, i) => {
      const c = document.createElement("button"); c.type = "button"; c.className = "chip" + (i === 0 ? " on" : "");
      c.textContent = `${b.date_label} ${b.menu_name}`;
      c.addEventListener("click", () => { row.querySelectorAll(".chip").forEach(x => x.classList.remove("on")); c.classList.add("on"); openForm(b); });
      row.append(c);
    });
    pick.append(p, row);
  }
  openForm(list[0]);
}

$("findForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = $("findBtn");
  btn.disabled = true; btn.textContent = "찾는 중…";
  try {
    const r = await fetch("/api/reviews/find", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: $("code").value }) });
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.bookings) showBookings(data.bookings);
    else showStatus($("findStatus"), data.all_done ? "ok" : "err", data.error || "예약을 찾지 못했어요.");
  } catch (err) {
    showStatus($("findStatus"), "err", "인터넷 연결을 확인하고 다시 시도해 주세요.");
  } finally {
    btn.disabled = false; btn.textContent = "리뷰 쓰러 가기";
  }
});

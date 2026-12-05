// review.html: 가게 카운터 QR로 들어온 손님이 휴대폰 번호만 넣고 리뷰를 써요
const $ = id => document.getElementById(id);
function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

function formatPhone(v) {
  const d = String(v).replace(/\D/g, "").slice(0, 11);
  if (d.length < 4) return d;
  if (d.length < 8) return d.slice(0, 3) + "-" + d.slice(3);
  return d.slice(0, 3) + "-" + d.slice(3, d.length - 4) + "-" + d.slice(-4);
}
$("phone").addEventListener("input", e => { e.target.value = formatPhone(e.target.value); });

function openForm(b) {
  const box = $("formBox"); box.replaceChildren();
  const what = document.createElement("p"); what.className = "rv-for";
  what.textContent = `${b.date_label} · ${b.menu_name}`;
  box.append(what, ReviewForm.build({ cred: { ticket: b.ticket }, maskedName: b.name, title: "별점과 후기", onDone() {
    $("pickBox").replaceChildren();
    box.replaceChildren(ReviewForm.thanks());
  } }));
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
    const r = await fetch("/api/reviews/find", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: $("phone").value }) });
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.bookings) showBookings(data.bookings);
    else showStatus($("findStatus"), data.all_done ? "ok" : "err", data.error || "예약을 찾지 못했어요.");
  } catch (err) {
    showStatus($("findStatus"), "err", "인터넷 연결을 확인하고 다시 시도해 주세요.");
  } finally {
    btn.disabled = false; btn.textContent = "리뷰 쓰러 가기";
  }
});

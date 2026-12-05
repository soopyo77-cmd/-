// 리뷰 쓰기 칸 (내 예약 확인 화면과 카운터 QR 화면에서 같이 써요)
// ReviewForm.build({ cred: {token} 또는 {ticket}, maskedName, onDone(review) })
window.ReviewForm = (() => {
  function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }
  function stars(n) { return "★★★★★".slice(0, n) + "☆☆☆☆☆".slice(0, 5 - n); }

  function build({ cred, maskedName, onDone, title = "리뷰 남기기" }) {
    const form = document.createElement("form"); form.className = "rv-form col";
    const h = document.createElement("h3"); h.textContent = title;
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
    const ta = document.createElement("textarea"); ta.maxLength = 500; ta.rows = 4;
    ta.placeholder = "시술은 어떠셨나요? 디자인, 유지력, 분위기 등 자유롭게 남겨 주세요.";
    label.append(span, ta);
    const count = document.createElement("p"); count.className = "hint rv-len"; count.textContent = "0 / 500";
    ta.addEventListener("input", () => { count.textContent = `${ta.value.length} / 500`; });
    const note = document.createElement("p"); note.className = "hint";
    note.textContent = `이름은 ${maskedName}처럼 가려서 보여요. 휴대폰 번호는 보이지 않아요.`;
    const submit = document.createElement("button"); submit.className = "btn"; submit.type = "submit"; submit.textContent = "리뷰 등록하기";
    const status = document.createElement("div"); status.className = "status"; status.hidden = true;
    form.append(h, pick, label, count, note, submit, status);

    form.addEventListener("submit", async e => {
      e.preventDefault();
      if (!rating) { showStatus(status, "err", "별점을 골라 주세요."); return; }
      if (ta.value.trim().length < 5) { showStatus(status, "err", "후기를 5자 이상 써 주세요."); return; }
      submit.disabled = true; submit.textContent = "등록하는 중…";
      try {
        const r = await fetch("/api/reviews", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...cred, rating, text: ta.value }) });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || "리뷰를 등록하지 못했어요.");
        onDone(data.review);
      } catch (err) {
        submit.disabled = false; submit.textContent = "리뷰 등록하기";
        showStatus(status, "err", err instanceof TypeError ? "인터넷 연결을 확인하고 다시 시도해 주세요." : err.message);
      }
    });
    return form;
  }

  // 리뷰 등록 뒤 감사 인사
  function thanks() {
    const ok = document.createElement("div"); ok.className = "status ok";
    const link = document.createElement("a"); link.href = "/reviews"; link.textContent = "리뷰 보기";
    ok.append("리뷰를 남겨 주셔서 감사해요! ", link);
    return ok;
  }

  return { build, stars, thanks };
})();

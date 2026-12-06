// 리뷰 쓰기 칸 (내 예약 확인 화면과 카운터 QR 화면에서 같이 써요)
// ReviewForm.build({ cred: {token} 또는 {ticket}, maskedName, menuName, points, onDone(review) })
window.ReviewForm = (() => {
  function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }
  function stars(n) { return "★★★★★".slice(0, n) + "☆☆☆☆☆".slice(0, 5 - n); }

  function build({ cred, maskedName, menuName, points = [], onDone, title = "리뷰 남기기" }) {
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
    note.textContent = `이름은 ${maskedName}처럼 가려서 보여요. 휴대폰 번호는 보이지 않아요. 사진은 모든 손님에게 보여요.`;
    const submit = document.createElement("button"); submit.className = "btn"; submit.type = "submit"; submit.textContent = "리뷰 등록하기";
    const status = document.createElement("div"); status.className = "status"; status.hidden = true;
    // 오늘 받은 시술: 예약할 때 고른 시술만 보여줘요 (고를 필요 없어요)
    const what = document.createElement("p"); what.className = "rv-menu";
    if (menuName) { const b = document.createElement("b"); b.textContent = menuName; what.append("받은 시술 ", b); }

    // ✨ 터치로 쓰기: 좋았던 점을 누르고 [AI로 후기 작성하기]
    const assist = document.createElement("div"); assist.className = "rv-assist";
    const at = document.createElement("p"); at.className = "rv-assist-title";
    at.append("✨ 터치로 쓰기 ");
    const ats = document.createElement("span"); ats.textContent = "좋았던 점을 누르면 후기를 써 드려요"; at.append(ats);
    const chips = document.createElement("div"); chips.className = "chips rv-points";
    const liked = new Set();
    for (const p of points) {
      const c = document.createElement("button"); c.type = "button"; c.className = "chip"; c.textContent = p;
      c.setAttribute("aria-pressed", "false");
      c.addEventListener("click", () => {
        if (liked.has(p)) liked.delete(p); else liked.add(p);
        c.classList.toggle("on", liked.has(p)); c.setAttribute("aria-pressed", String(liked.has(p)));
      });
      chips.append(c);
    }
    const extra = document.createElement("input"); extra.className = "rv-extra"; extra.maxLength = 100;
    extra.placeholder = "한마디 더 (선택)"; extra.setAttribute("aria-label", "한마디 더 (선택)");
    const make = document.createElement("button"); make.type = "button"; make.className = "btn ghost"; make.textContent = "✨ AI로 후기 작성하기";
    const aStatus = document.createElement("div"); aStatus.className = "status"; aStatus.hidden = true;
    let lastDraft = "", armed = false;
    make.addEventListener("click", async () => {
      if (!rating) { showStatus(aStatus, "err", "별점을 먼저 골라 주세요."); return; }
      if (!liked.size && !extra.value.trim()) { showStatus(aStatus, "err", "좋았던 점을 하나 이상 눌러 주세요."); return; }
      // 직접 쓴 글이 있으면 한 번 더 물어보고 바꿔요
      if (ta.value.trim() && ta.value !== lastDraft && !armed) { armed = true; make.textContent = "지금 쓴 글을 바꿀까요? 한 번 더 누르기"; return; }
      armed = false; make.disabled = true; make.textContent = "작성하는 중…"; aStatus.hidden = true;
      try {
        const r = await fetch("/api/reviews/draft", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...cred, rating, likes: [...liked], note: extra.value }) });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || "후기를 작성하지 못했어요.");
        ta.value = lastDraft = data.text; ta.dispatchEvent(new Event("input"));
        showStatus(aStatus, "ok", "후기를 작성했어요. 내 느낌과 다른 부분은 아래에서 고쳐 주세요.");
      } catch (err) {
        showStatus(aStatus, "err", err instanceof TypeError ? "인터넷 연결을 확인하고 다시 시도해 주세요." : err.message);
      } finally { make.disabled = false; make.textContent = "✨ AI로 후기 작성하기"; }
    });
    assist.append(at, chips, extra, make, aStatus);

    form.append(h, what, pick);
    if (points.length) form.append(assist);
    const pics = window.ReviewPhotos ? ReviewPhotos.picker() : null;
    form.append(label, count);
    if (pics) form.append(pics.el);
    // 리뷰는 누구나 보는 화면에 올라가서, 공개에 동의를 받아요
    const agreeLab = document.createElement("label"); agreeLab.className = "check rv-agree";
    const agree = document.createElement("input"); agree.type = "checkbox";
    const agreeText = document.createElement("span");
    agreeText.innerHTML = "별점·후기·사진이 <b>리뷰 화면에 공개</b>되는 데 동의해요. 이름은 김*지처럼 가려지고, 번호는 보이지 않아요. ";
    const pl = document.createElement("a"); pl.href = "/privacy"; pl.target = "_blank"; pl.rel = "noopener"; pl.className = "privacy-link"; pl.textContent = "개인정보처리방침";
    agreeText.append(pl);
    agreeLab.append(agree, agreeText);
    form.append(note, agreeLab, submit, status);

    form.addEventListener("submit", async e => {
      e.preventDefault();
      if (!rating) { showStatus(status, "err", "별점을 골라 주세요."); return; }
      if (ta.value.trim().length < 5) { showStatus(status, "err", "후기를 5자 이상 써 주세요."); return; }
      if (!agree.checked) { showStatus(status, "err", "리뷰 공개에 동의해 주세요."); agree.focus(); return; }
      if (pics && pics.busy()) { showStatus(status, "err", "사진을 준비하고 있어요. 잠시 후 다시 눌러 주세요."); return; }
      submit.disabled = true; submit.textContent = "등록하는 중…";
      try {
        const blobs = pics ? pics.blobs() : [];
        const payload = JSON.stringify({ ...cred, rating, text: ta.value, agree: true });
        let opts;
        if (blobs.length) {
          // 사진이 있으면 글(data)과 사진(photos)을 같이 보내요
          const fd = new FormData(); fd.append("data", payload);
          blobs.forEach((b, i) => fd.append("photos", b, `photo${i + 1}.jpg`));
          opts = { method: "POST", body: fd };
          submit.textContent = "사진 올리는 중…";
        } else {
          opts = { method: "POST", headers: { "Content-Type": "application/json" }, body: payload };
        }
        const r = await fetch("/api/reviews", opts);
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

  // 리뷰 등록 뒤: 모든 손님 리뷰 화면으로 (방금 쓴 리뷰를 표시해요)
  function goToList(review) {
    location.href = "/reviews?new=" + encodeURIComponent(review && review.id ? review.id : "");
  }

  // 우리 사이트에 쓴 리뷰 → 네이버에도 남기기: 글을 복사하고 네이버 플레이스 리뷰 화면을 열어요
  // (네이버는 다른 사이트에서 리뷰를 대신 올릴 수 없어서, 손님이 영수증 인증 후 붙여넣기만 하면 되게 도와줘요)
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise((resolve, reject) => {
      const t = document.createElement("textarea"); t.value = text; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0";
      document.body.append(t); t.select();
      try { document.execCommand("copy") ? resolve() : reject(new Error("copy")); } catch (e) { reject(e); } finally { t.remove(); }
    });
  }
  function naverBox(text, url) {
    if (!url || !url.startsWith("https://")) return null;
    const box = document.createElement("div"); box.className = "naver-box";
    const t = document.createElement("p"); t.className = "naver-title"; t.textContent = "네이버에도 남겨 주시면 큰 힘이 돼요 🙏";
    const d = document.createElement("p"); d.className = "hint";
    d.textContent = "버튼을 누르면 방금 쓴 글이 복사돼요. 네이버에서 영수증 인증 후 붙여넣기만 하면 끝이에요.";
    const a = document.createElement("a"); a.className = "btn naver-btn"; a.href = url; a.target = "_blank"; a.rel = "noopener";
    const ic = document.createElement("img"); ic.src = "/static/naver.svg"; ic.alt = "";
    a.append(ic, "글 복사하고 네이버에도 남기기");
    const st = document.createElement("p"); st.className = "hint naver-done"; st.hidden = true;
    a.addEventListener("click", () => {  // 링크는 그대로 열리고, 그 사이 글을 복사해요
      copyText(text).then(() => { st.textContent = "글을 복사했어요. 네이버 리뷰 쓰기 칸에 붙여넣어 주세요."; st.hidden = false; })
        .catch(() => { st.textContent = "복사가 안 됐어요. 위 후기 글을 길게 눌러 복사해 주세요."; st.hidden = false; });
    });
    box.append(t, d, a, st);
    return box;
  }

  return { build, stars, goToList, naverBox };
})();

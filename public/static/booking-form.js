// 예약 양식 — 손님 화면과 사장님의 전화 예약 입력이 같이 써요.
// 화면에 필요한 요소들은 id로 찾아요 (menuGrid, designerGrid, dayRow, timeGrid, custName …)
const BookingForm = (() => {
  const $ = id => document.getElementById(id);
  const pick = { menu: null, designer: null, date: null, start: null };
  let config = null;
  let times = [];
  let opts = {};
  let timesRequest = 0;

  const won = n => n.toLocaleString("ko-KR") + "원";
  const priceText = m => won(m.price) + (m.price_from ? "~" : "");
  // 90 → "1시간 30분", 40 → "40분"
  const durationText = min => {
    const h = Math.floor(min / 60), m = min % 60;
    return [h ? `${h}시간` : "", m ? `${m}분` : ""].filter(Boolean).join(" ");
  };
  const menuOf = id => config.menu.find(m => m.id === id);
  const designerName = id => id === "any" ? "상관없음" : (config.designers.find(d => d.id === id) || {}).name;
  const dayOf = date => config.days.find(d => d.date === date);

  function formatPhone(v) {
    const d = String(v).replace(/\D/g, "").slice(0, 11);
    if (d.length < 4) return d;
    if (d.length < 8) return d.slice(0, 3) + "-" + d.slice(3);
    return d.slice(0, 3) + "-" + d.slice(3, d.length - 4) + "-" + d.slice(-4);
  }
  const phoneOk = v => /^01[016789]\d{7,8}$/.test(String(v).replace(/\D/g, ""));

  function showStatus(el, kind, text) { el.className = "status " + kind; el.textContent = text; el.hidden = false; }

  function optButton(main, sub, pressed, onClick) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "opt";
    b.setAttribute("aria-pressed", String(pressed));
    const t = document.createElement("b"); t.textContent = main;
    const s = document.createElement("small"); s.textContent = sub;
    b.append(t, s);
    b.addEventListener("click", onClick);
    return b;
  }

  // 고른 조건이 바뀌면 서버에 빈 시간을 물어봐요
  async function loadTimes() {
    times = [];
    if (!pick.menu || !pick.designer || !pick.date) { render(); return; }
    const req = ++timesRequest;
    const q = new URLSearchParams({ date: pick.date, menu: pick.menu, designer: pick.designer });
    try {
      const r = await fetch("/api/availability?" + q);
      const data = await r.json();
      if (req !== timesRequest) return; // 더 새로운 요청이 있으면 무시
      times = data.times || [];
    } catch (e) {
      times = [];
    }
    if (pick.start !== null && !times.some(t => t.start === pick.start && t.available)) {
      if (opts.onStartUnavailable) opts.onStartUnavailable(pick.start);
      pick.start = null;
    }
    render();
  }

  function render() {
    const mg = $("menuGrid"); mg.innerHTML = "";
    let lastCat = null;
    for (const m of config.menu) {
      if (m.cat && m.cat !== lastCat) {  // 종류(젤 네일, 케어 …)가 바뀌면 제목을 붙여요
        const h = document.createElement("p"); h.className = "cat"; h.textContent = m.cat;
        mg.append(h);
        lastCat = m.cat;
      }
      const sub = `${durationText(m.min)} · ${priceText(m)}` + (m.member_price ? ` (정액권 ${won(m.member_price)})` : "");
      // 메뉴 칸(고르기 버튼) + 그 아래 '인스타 사진 보기' 링크를 한 묶음으로
      const cell = document.createElement("div");
      cell.className = "opt-cell";
      cell.append(optButton(m.short || m.name, sub, pick.menu === m.id, () => { pick.menu = m.id; pick.start = null; loadTimes(); }));
      const insta = document.createElement("a");
      insta.className = "insta-link";
      insta.href = m.instagram || config.shop.instagram_url || "https://www.instagram.com/";
      insta.target = "_blank";
      insta.rel = "noopener";
      const logo = document.createElement("img");
      logo.className = "ig-logo";
      logo.src = "/static/instagram.svg";
      logo.alt = "";
      insta.append(logo, document.createTextNode("사진 보기"));
      insta.setAttribute("aria-label", `${m.name} 사진 인스타그램에서 보기`);
      cell.append(insta);
      mg.append(cell);
    }
    const note = document.createElement("p");
    note.className = "hint cat-note";
    note.textContent = "가격은 비회원가 기준이에요. 정액권 회원은 차감가가 적용돼요.";
    mg.append(note);
    $("pickMenu").textContent = pick.menu ? menuOf(pick.menu).name : "";

    const dg = $("designerGrid"); dg.innerHTML = "";
    dg.append(optButton("상관없음", "가장 빠른 선생님", pick.designer === "any", () => { pick.designer = "any"; pick.start = null; loadTimes(); }));
    for (const d of config.designers) {
      dg.append(optButton(d.name, "", pick.designer === d.id, () => { pick.designer = d.id; pick.start = null; loadTimes(); }));
    }
    $("pickDesigner").textContent = pick.designer ? designerName(pick.designer) : "";

    const dr = $("dayRow"); dr.innerHTML = "";
    for (const d of config.days) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "day";
      b.disabled = d.closed;
      b.setAttribute("aria-pressed", String(pick.date === d.date));
      b.setAttribute("aria-label", d.label + (d.closed ? " 휴무" : ""));
      const w = document.createElement("small"); w.textContent = d.closed ? "휴무" : d.weekday;
      const n = document.createElement("b"); n.textContent = d.day;
      b.append(w, n);
      b.addEventListener("click", () => { pick.date = d.date; pick.start = null; loadTimes(); });
      dr.append(b);
    }
    $("pickDate").textContent = pick.date ? dayOf(pick.date).label : "";

    const tg = $("timeGrid"); tg.innerHTML = "";
    if (!pick.menu || !pick.designer || !pick.date) {
      $("timeHint").textContent = "시술, 선생님, 날짜를 먼저 골라 주세요.";
    } else {
      for (const t of times) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "time";
        b.textContent = t.label;
        b.disabled = !t.available;
        b.setAttribute("aria-pressed", String(pick.start === t.start));
        b.addEventListener("click", () => { pick.start = t.start; render(); });
        tg.append(b);
      }
      const any = times.some(t => t.available);
      $("timeHint").textContent = any
        ? `줄이 그어진 시간은 이미 예약이 있거나, ${durationText(menuOf(pick.menu).min)} 시술이 영업시간 안에 끝나지 않는 시간이에요.`
        : "이 날은 예약 가능한 시간이 없어요. 다른 날짜를 골라 주세요.";
    }
    const chosen = times.find(t => t.start === pick.start);
    $("pickTime").textContent = chosen ? chosen.label : "";
    renderSummary();
  }

  function renderSummary() {
    const dl = $("summary"); dl.innerHTML = "";
    const m = pick.menu && menuOf(pick.menu);
    const chosen = times.find(t => t.start === pick.start);
    const rows = [
      ["시술", m ? `${m.name} (${durationText(m.min)})` : "-"],
      ["가격", m ? priceText(m) + (m.member_price ? ` (정액권 ${won(m.member_price)})` : "") : "-"],
      ["선생님", pick.designer ? designerName(pick.designer) + (pick.designer === "any" ? " (자동 배정)" : "") : "-"],
      ["일시", pick.date && chosen ? `${dayOf(pick.date).label} ${chosen.label}` : "-"],
    ];
    for (const [k, v] of rows) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v;
      dl.append(dt, dd);
    }
    $("bookBtn").disabled = !(m && chosen && $("custName").value.trim() && phoneOk($("custPhone").value) && $("agree").checked);
  }

  async function submit() {
    const st = $("bookStatus");
    const btn = $("bookBtn");
    btn.disabled = true; btn.textContent = "예약하는 중…";
    const body = {
      ...pick,
      name: $("custName").value.trim(),
      phone: $("custPhone").value,
      memo: $("custMemo").value.trim(),
      agree: $("agree").checked,
    };
    try {
      const r = await fetch(opts.endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) { showStatus(st, "err", data.error || "예약하지 못했어요. 다시 눌러 주세요."); loadTimes(); return; }
      st.hidden = true;
      opts.onDone(data, data.booking.phone);
    } catch (e) {
      showStatus(st, "err", "인터넷 연결을 확인하고 다시 눌러 주세요.");
    } finally {
      btn.textContent = "예약하기";
      renderSummary();
    }
  }

  function reset() {
    pick.menu = pick.designer = pick.date = null; pick.start = null;
    times = [];
    for (const id of ["custName", "custPhone", "custMemo"]) $(id).value = "";
    $("agree").checked = false;
    $("bookStatus").hidden = true;
    render();
  }

  // 사장님 화면에서 AI·음성으로 칸을 채울 때 써요 (3단계)
  function fill(values) {
    if (values.menu !== undefined) pick.menu = values.menu;
    if (values.designer !== undefined) pick.designer = values.designer;
    if (values.date !== undefined) pick.date = values.date;
    if (values.start !== undefined) pick.start = values.start;
    if (values.name !== undefined) $("custName").value = values.name;
    if (values.phone !== undefined) $("custPhone").value = formatPhone(values.phone);
    if (values.memo !== undefined) $("custMemo").value = values.memo;
    return loadTimes();
  }

  // 서버가 대답하지 않을 때 화면 맨 위에 이유를 보여줘요 (빈 화면만 나오지 않게)
  function showLoadError(text) {
    let box = document.getElementById("loadError");
    if (!box) {
      box = document.createElement("div");
      box.id = "loadError";
      box.setAttribute("role", "alert");
      const wrap = document.querySelector("body > .wrap");
      wrap.insertBefore(box, wrap.children[1] || null);
    }
    showStatus(box, "err", text);
  }

  async function start(options) {
    opts = options;
    let r, data;
    try {
      r = await fetch("/api/config", { cache: "no-store" });
      data = await r.json().catch(() => null);
    } catch (e) {
      showLoadError("서버에 연결하지 못했어요. 인터넷 연결을 확인하고 새로고침해 주세요.");
      throw e;
    }
    if (!r.ok || !data || !data.menu) {
      showLoadError((data && data.error) || `예약 정보를 불러오지 못했어요. (오류 번호 ${r.status}) 잠시 뒤 새로고침해 주세요.`);
      throw new Error("config load failed: " + r.status);
    }
    config = data;
    // 첫 화면의 '오늘 예약 가능한 시간'을 누르고 왔으면 그 날짜를 미리 골라둬요 (/book?date=2026-12-05)
    const wantDate = new URLSearchParams(location.search).get("date");
    const day = wantDate && config.days.find(d => d.date === wantDate && !d.closed);
    if (day) pick.date = day.date;
    $("custPhone").addEventListener("input", e => { e.target.value = formatPhone(e.target.value); renderSummary(); });
    $("custName").addEventListener("input", renderSummary);
    $("agree").addEventListener("change", renderSummary);
    $("bookBtn").addEventListener("click", submit);
    render();
  }

  return { start, reset, fill, getConfig: () => config };
})();

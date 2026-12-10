// 예약 양식 — 손님 화면과 관리자의 전화 예약 입력이 같이 써요.
// 화면에 필요한 요소들은 id로 찾아요 (menuGrid, dayRow, timeGrid, custName …)
const BookingForm = (() => {
  const $ = id => document.getElementById(id);
  const pick = { menu: null, designer: "any", date: null, start: null };  // 선생님은 고르지 않고 빈 선생님 자동 배정
  let config = null;
  let times = [];
  let opts = {};
  let timesRequest = 0;
  let wantStart = null;  // 첫 화면에서 누르고 온 시간 (시술을 고르면 자동으로 선택돼요)

  const won = n => n.toLocaleString("ko-KR") + "원";
  const priceText = m => won(m.price) + (m.price_from ? "~" : "");
  // 90 → "1시간 30분", 40 → "40분"
  const durationText = min => {
    const h = Math.floor(min / 60), m = min % 60;
    return [h ? `${h}시간` : "", m ? `${m}분` : ""].filter(Boolean).join(" ");
  };
  const menuOf = id => config.menu.find(m => m.id === id);
  const dayOf = date => config.days.find(d => d.date === date);
  const timeLabel = min => {
    const h = Math.floor(min / 60), m = min % 60;
    return `${h < 12 ? "오전" : "오후"} ${h % 12 || 12}:${String(m).padStart(2, "0")}`;
  };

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
  // 시술+선생님별로 14일치 빈 시간을 한 번에 받아서 기억해둬요 → 날짜를 누르면 바로 보여요
  const cache = {};          // "시술|선생님" → { days: {날짜: [시간들]}, at: 받은 시각 }
  let loading = false;
  let lastShownKey = "", lastDate = null, dayPickedAt = 0;
  const inflight = {};       // 지금 서버에 물어보는 중인 것
  const FRESH_MS = 60 * 1000; // 1분 지나면 새로 받아요

  function keyOf() { return pick.menu + "|" + pick.designer; }

  function applyTimes() {
    const entry = cache[keyOf()];
    times = (entry && pick.date && entry.days[pick.date]) || [];
    if (pick.start !== null && entry && !times.some(t => t.start === pick.start && t.available)) {
      if (opts.onStartUnavailable) opts.onStartUnavailable(pick.start);
      pick.start = null;
    }
    // 첫 화면에서 고른 시간이 이 시술로도 비어 있으면 바로 선택해 둬요
    if (pick.start === null && wantStart !== null && times.some(t => t.start === wantStart && t.available)) {
      pick.start = wantStart;
    }
  }

  async function loadTimes(force) {
    if (!pick.menu || !pick.designer) { times = []; render(); return; }
    const key = keyOf();
    const entry = cache[key];
    applyTimes();
    render();  // 누르자마자 화면 먼저 바꾸기 (기억해둔 시간이 있으면 바로 보여요)
    if (entry && !force && Date.now() - entry.at < FRESH_MS) return;
    const req = ++timesRequest;
    loading = !entry;
    if (loading) render();
    // 같은 걸 이미 물어보는 중이면 새로 묻지 않고 그 대답을 같이 기다려요
    if (!inflight[key] || force) {
      inflight[key] = fetch("/api/availability-all?" + new URLSearchParams({ menu: pick.menu, designer: pick.designer, ...(opts.change ? { change: opts.change } : {}) }), { cache: "no-store" })
        .then(r => r.json())
        .then(data => { cache[key] = { days: data.days || {}, at: Date.now() }; })
        .catch(() => { /* 인터넷이 끊기면 기억해둔 값을 그대로 써요 */ })
        .finally(() => { delete inflight[key]; });
    }
    await inflight[key];
    if (req !== timesRequest) return; // 그사이 다른 걸 골랐으면 무시
    loading = false;
    if (keyOf() === key) { applyTimes(); render(); }
  }

  function render() {
    if (pick.date !== lastDate) { dayPickedAt = lastDate ? performance.now() : 0; lastDate = pick.date; }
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
      if (m.instagram) {  // 사진 링크가 있는 메뉴만 '사진 보기'를 보여줘요
        const insta = document.createElement("a");
        insta.className = "insta-link";
        insta.href = m.instagram;
        insta.target = "_blank";
        insta.rel = "noopener";
        const logo = document.createElement("img");
        logo.className = "ig-logo";
        logo.src = "/static/instagram.svg";
        logo.alt = "";
        insta.append(logo, document.createTextNode("사진 보기"));
        insta.setAttribute("aria-label", `${m.name} 사진 인스타그램에서 보기`);
        cell.append(insta);
      }
      mg.append(cell);
    }
    const note = document.createElement("p");
    note.className = "hint cat-note";
    note.textContent = "가격은 비회원가 기준이에요. 정액권 회원은 차감가가 적용돼요.";
    mg.append(note);
    $("pickMenu").textContent = pick.menu ? menuOf(pick.menu).name : "";

    const dr = $("dayRow");
    const keepScroll = dr.scrollLeft;  // 옆으로 넘겨둔 위치를 기억했다가 그대로 둬요
    dr.innerHTML = "";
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
      b.addEventListener("click", () => { if (pick.date !== d.date) wantStart = null; pick.date = d.date; pick.start = null; loadTimes(); });  // 기억해둔 시간으로 바로 보여줘요
      if (d.date === pick.date) {  // 새로 고른 날짜 칸만 은은하게 (다시 그려져도 이어져요)
        const t = performance.now() - dayPickedAt;
        if (dayPickedAt && t < 320) { b.classList.add("just-picked"); b.style.animationDelay = -Math.round(t) + "ms"; }
      }
      dr.append(b);
    }
    dr.scrollLeft = keepScroll;
    $("pickDate").textContent = pick.date ? dayOf(pick.date).label : "";

    const tg = $("timeGrid"); tg.innerHTML = "";
    const shownKey = [pick.menu, pick.designer, pick.date, loading].join("|");  // 날짜·시술이 바뀔 때만 시간 칸이 톡톡 나타나요
    lastShownKey = shownKey;
    if (!pick.menu || !pick.designer || !pick.date) {
      $("timeHint").textContent = wantStart !== null && pick.date
        ? `시술을 고르면 선택하신 ${timeLabel(wantStart)}이 바로 선택돼요.`
        : "시술과 날짜를 먼저 골라 주세요.";
    } else if (loading && !times.length) {
      $("timeHint").textContent = "예약 가능한 시간을 불러오는 중이에요…";
      for (let i = 0; i < 8; i++) { const s = document.createElement("span"); s.className = "skeleton"; s.setAttribute("aria-hidden", "true"); tg.append(s); }  // 반짝이는 자리표시
    } else {
      for (const t of times) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "time";
        b.textContent = t.label;
        b.disabled = !t.available;
        b.setAttribute("aria-pressed", String(pick.start === t.start));
        b.addEventListener("click", () => { pick.start = t.start; wantStart = null; render(); });
        tg.append(b);
      }
      const any = times.some(t => t.available);
      const missed = wantStart !== null && pick.start === null && times.length
        ? `선택하신 ${timeLabel(wantStart)}은 이 시술로는 예약이 어려워요. 다른 시간을 골라 주세요. ` : "";
      $("timeHint").textContent = missed + (any
        ? `줄이 그어진 시간은 이미 예약이 있거나, ${durationText(menuOf(pick.menu).min)} 시술이 영업시간 안에 끝나지 않는 시간이에요.`
        : "이 날은 예약 가능한 시간이 없어요. 다른 날짜를 골라 주세요.");
    }
    if (opts.onTimes) opts.onTimes({ menu: pick.menu, date: pick.date, times: loading ? [] : times, loading });  // 빈자리 알림 칸
    const chosen = times.find(t => t.start === pick.start);
    $("pickTime").textContent = chosen ? chosen.label : (wantStart !== null && !pick.menu ? timeLabel(wantStart) : "");
    renderSummary();
  }

  function renderSummary() {
    const dl = $("summary"); dl.innerHTML = "";
    const m = pick.menu && menuOf(pick.menu);
    const chosen = times.find(t => t.start === pick.start);
    const rows = [
      ["시술", m ? `${m.name} (${durationText(m.min)})` : "-"],
      ["가격", m ? priceText(m) + (m.member_price ? ` (정액권 ${won(m.member_price)})` : "") : "-"],
      ["일시", pick.date && chosen ? `${dayOf(pick.date).label} ${chosen.label}` : "-"],
    ];
    for (const [k, v] of rows) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v;
      dl.append(dt, dd);
    }
    // 예약 변경일 때는 이름·번호를 다시 받지 않아요 (원래 예약 그대로)
    $("bookBtn").disabled = opts.change ? !(m && chosen) : !(m && chosen && $("custName").value.trim() && phoneOk($("custPhone").value) && $("agree").checked);
  }

  async function submit() {
    const st = $("bookStatus");
    const btn = $("bookBtn");
    const label = opts.change ? "이 시간으로 변경하기" : "예약하기";
    btn.disabled = true; btn.textContent = opts.change ? "변경하는 중…" : "예약하는 중…";
    const body = opts.change ? { menu: pick.menu, date: pick.date, start: pick.start } : {
      ...pick,
      name: $("custName").value.trim(),
      phone: $("custPhone").value,
      memo: $("custMemo").value.trim(),
      agree: $("agree").checked,
      website: $("website") ? $("website").value : "",
    };
    try {
      const r = await fetch(opts.change ? "/api/my/" + encodeURIComponent(opts.change) + "/change" : opts.endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) { showStatus(st, "err", data.error || (opts.change ? "변경하지 못했어요. 다시 눌러 주세요." : "예약하지 못했어요. 다시 눌러 주세요.")); loadTimes(true); return; }
      st.hidden = true;
      for (const k in cache) delete cache[k];  // 예약이 생겼으니 기억해둔 시간은 버려요
      opts.onDone(data, data.booking.phone);
    } catch (e) {
      showStatus(st, "err", "인터넷 연결을 확인하고 다시 눌러 주세요.");
    } finally {
      btn.textContent = label;
      renderSummary();
    }
  }

  function reset() {
    pick.menu = pick.date = null; pick.designer = "any"; pick.start = null; wantStart = null;
    times = [];
    for (const id of ["custName", "custPhone", "custMemo"]) $(id).value = "";
    $("agree").checked = !!opts.agreeChecked;  // 관리자 화면은 처음부터 체크
    $("bookStatus").hidden = true;
    render();
  }

  // 관리자 화면에서 AI·음성으로 칸을 채울 때 써요 (3단계)
  function fill(values, force) {  // force: 빈 시간을 서버에 새로 물어봐요
    if (values.menu !== undefined) pick.menu = values.menu;
    if (values.date !== undefined) pick.date = values.date;
    if (values.start !== undefined) pick.start = values.start;
    if (values.name !== undefined) $("custName").value = values.name;
    if (values.phone !== undefined) $("custPhone").value = formatPhone(values.phone);
    if (values.memo !== undefined) $("custMemo").value = values.memo;
    return loadTimes(force);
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
    // 오른쪽 위 카카오톡 채널 버튼 (손님 예약 화면에만 있어요)
    const kakao = $("kakaoBtn"), ku = data.shop && data.shop.kakao_url;
    if (kakao && ku && ku.startsWith("https://pf.kakao.com/")) { kakao.href = ku; kakao.hidden = false; }
    // 첫 화면의 '오늘 예약 가능한 시간'을 누르고 왔으면 그 날짜를 미리 골라둬요 (/book?date=2026-12-05)
    const params = new URLSearchParams(location.search);
    const wantDate = params.get("date");
    const day = wantDate && config.days.find(d => d.date === wantDate && !d.closed);
    if (day) {
      pick.date = day.date;
      // 시간도 골라 왔으면 기억해둬요 (/book?date=2026-12-05&time=840 → 오후 2:00)
      const t = Number(params.get("time"));
      if (params.get("time") && Number.isInteger(t) && t >= 0 && t < 24 * 60 && t % 30 === 0) wantStart = t;
    }
    // 리뷰 사진의 [이 디자인으로 예약하기]로 왔으면 그 시술을 미리 골라둬요 (/book?menu=gel_grad)
    const wantMenu = params.get("menu");
    if (wantMenu && config.menu.some(m => m.id === wantMenu)) pick.menu = wantMenu;
    // 예약 변경: 원래 시술을 미리 골라두고, 버튼 글자를 바꿔요
    if (opts.change) {
      if (opts.changeFrom && config.menu.some(m => m.id === opts.changeFrom.menu)) pick.menu = opts.changeFrom.menu;
      $("bookBtn").textContent = "이 시간으로 변경하기";
    }
    $("custPhone").addEventListener("input", e => { e.target.value = formatPhone(e.target.value); renderSummary(); });
    $("custName").addEventListener("input", renderSummary);
    $("agree").addEventListener("change", renderSummary);
    $("bookBtn").addEventListener("click", submit);
    if (pick.menu) loadTimes(); else render();
  }

  // 관리자가 메뉴·가격을 고친 뒤 메뉴를 다시 불러와요
  async function reload() {
    const r = await fetch("/api/config", { cache: "no-store" });
    const data = await r.json();
    if (!r.ok || !data.menu) return;
    config = data;
    for (const k in cache) delete cache[k];
    if (pick.menu && !menuOf(pick.menu)) { pick.menu = null; pick.start = null; }
    if (pick.menu) loadTimes(true); else render();
  }

  return { start, reset, fill, reload, getConfig: () => config };
})();

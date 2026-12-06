// 리뷰 사진: 고르기(휴대폰에서 미리 줄여서 올려요) · 보여주기 · 크게 보기
// ReviewPhotos.picker() → { el, blobs() }   ReviewPhotos.strip(photos, { onDelete, info })   ReviewPhotos.open(url, alt, info)
// info = { menu, menu_name, rating } 이 있으면 크게 보기 아래에 [이 디자인으로 예약하기] 버튼이 생겨요
window.ReviewPhotos = (() => {
  const MAX = 3, SIDE = 1280, QUALITY = 0.82;

  // 사진을 긴 쪽 1280px JPEG로 줄여요 (그림으로 다시 그리면 위치 정보 같은 숨은 정보도 빠져요)
  function shrink(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        const k = Math.min(1, SIDE / Math.max(img.naturalWidth, img.naturalHeight));
        const c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
        const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
        g.drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob(b => (b ? resolve(b) : reject(new Error("사진을 읽을 수 없어요."))), "image/jpeg", QUALITY);
      };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("이 사진은 읽을 수 없어요. 다른 사진을 골라 주세요.")); };
      img.src = url;
    });
  }

  function picker() {
    const el = document.createElement("div"); el.className = "rv-photo-pick";
    const head = document.createElement("p"); head.className = "rv-photo-title";
    head.append("📷 사진 ");
    const sub = document.createElement("span"); sub.textContent = `선택 · 최대 ${MAX}장`; head.append(sub);
    const row = document.createElement("div"); row.className = "rv-photo-row";
    const input = document.createElement("input"); input.type = "file"; input.accept = "image/*"; input.multiple = true; input.hidden = true;
    const add = document.createElement("button"); add.type = "button"; add.className = "rv-photo-add";
    add.innerHTML = '<span aria-hidden="true">+</span>';
    const addText = document.createElement("small"); add.append(addText);
    const msg = document.createElement("p"); msg.className = "hint rv-photo-msg"; msg.hidden = true;
    const items = []; // { blob, url }
    let busy = false;

    function draw() {
      row.querySelectorAll(".rv-photo-thumb").forEach(n => n.remove());
      items.forEach((it, i) => {
        const t = document.createElement("div"); t.className = "rv-photo-thumb";
        const im = document.createElement("img"); im.src = it.url; im.alt = `올릴 사진 ${i + 1}`;
        const x = document.createElement("button"); x.type = "button"; x.className = "rv-photo-x"; x.textContent = "×";
        x.setAttribute("aria-label", `사진 ${i + 1} 빼기`);
        x.addEventListener("click", () => { URL.revokeObjectURL(it.url); items.splice(i, 1); draw(); });
        t.append(im, x); row.insertBefore(t, add);
      });
      addText.textContent = busy ? "줄이는 중…" : `${items.length}/${MAX}`;
      add.hidden = items.length >= MAX; add.disabled = busy;
    }
    add.addEventListener("click", () => input.click());
    input.addEventListener("change", async () => {
      const files = [...input.files]; input.value = "";
      msg.hidden = true;
      const room = MAX - items.length;
      if (files.length > room) { msg.textContent = `사진은 ${MAX}장까지 올릴 수 있어요. 앞의 ${room}장만 넣었어요.`; msg.hidden = false; }
      busy = true; draw();
      for (const f of files.slice(0, room)) {
        try { const blob = await shrink(f); items.push({ blob, url: URL.createObjectURL(blob) }); }
        catch (e) { msg.textContent = e.message; msg.hidden = false; }
      }
      busy = false; draw();
    });
    row.append(add);
    el.append(head, row, input, msg);
    draw();
    return { el, blobs: () => items.map(it => it.blob), busy: () => busy };
  }

  // 크게 보기 (화면 전체) + 사진 아래 [이 디자인으로 예약하기]
  let dlg, dlgImg, dlgCap, dlgBook;
  function open(url, alt, info) {
    if (!dlg) {
      dlg = document.createElement("dialog"); dlg.className = "rv-lightbox";
      const fig = document.createElement("div"); fig.className = "rv-lb-fig";
      dlgImg = document.createElement("img");
      dlgCap = document.createElement("p"); dlgCap.className = "rv-lb-cap no-break";
      dlgBook = document.createElement("a"); dlgBook.className = "btn rv-lb-book";
      fig.append(dlgImg, dlgCap, dlgBook);
      const close = document.createElement("button"); close.type = "button"; close.className = "rv-lightbox-x"; close.textContent = "×";
      close.setAttribute("aria-label", "닫기");
      close.addEventListener("click", () => dlg.close());
      dlg.addEventListener("click", e => { if (e.target === dlg || e.target === fig) dlg.close(); });
      dlg.append(fig, close); document.body.append(dlg);
    }
    dlgImg.src = url; dlgImg.alt = alt;
    dlgCap.hidden = !(info && info.menu_name);
    if (info && info.menu_name) dlgCap.textContent = (info.rating ? "★".repeat(info.rating) + "  " : "") + info.menu_name;
    dlgBook.hidden = !(info && info.menu);
    if (info && info.menu) { dlgBook.href = "/book?menu=" + encodeURIComponent(info.menu); dlgBook.textContent = "이 디자인으로 예약하기"; }
    dlg.showModal();
  }

  // 후기 사진 갤러리 칸 하나 (누르면 크게 보기)
  function tile(p) {
    const b = document.createElement("button"); b.type = "button"; b.className = "gl-tile";
    b.setAttribute("aria-label", `${p.menu_name} 후기 사진 크게 보기`);
    const im = document.createElement("img"); im.src = p.url; im.alt = `${p.menu_name} 후기 사진`; im.loading = "lazy"; im.decoding = "async";
    b.append(im);
    b.addEventListener("click", () => open(p.url, im.alt, p));
    return b;
  }

  function strip(photos, { onDelete, info } = {}) {
    const el = document.createElement("div"); el.className = "rv-photos";
    (photos || []).forEach((p, i) => {
      const cell = document.createElement("div"); cell.className = "rv-photo";
      const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label", `리뷰 사진 ${i + 1} 크게 보기`);
      const im = document.createElement("img"); im.src = p.url; im.alt = `리뷰 사진 ${i + 1}`; im.loading = "lazy"; im.decoding = "async";
      b.append(im); b.addEventListener("click", () => open(p.url, im.alt, info));
      cell.append(b);
      if (onDelete) {
        const x = document.createElement("button"); x.type = "button"; x.className = "rv-photo-x"; x.textContent = "×";
        x.setAttribute("aria-label", `사진 ${i + 1} 지우기`);
        let armed = false;
        x.addEventListener("click", () => {
          if (!armed) { armed = true; x.textContent = "지울까요?"; x.classList.add("armed"); return; }
          onDelete(p);
        });
        cell.append(x);
      }
      el.append(cell);
    });
    return el;
  }

  return { picker, strip, open, tile, shrink };
})();

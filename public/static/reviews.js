// reviews.html 화면의 동작: 손님 리뷰를 20개씩 불러와 보여줘요
const $ = id => document.getElementById(id);
let offset = 0;
const newId = Number(new URLSearchParams(location.search).get("new")) || null;  // 방금 쓴 리뷰

function stars(n) { const k = Math.round(n); return "★★★★★".slice(0, k) + "☆☆☆☆☆".slice(0, 5 - k); }

function reviewCard(r) {
  const el = document.createElement("article"); el.className = "rv-card" + (r.id === newId ? " rv-new" : "");
  const top = document.createElement("div"); top.className = "rv-top";
  const st = document.createElement("span"); st.className = "stars"; st.textContent = stars(r.rating);
  st.setAttribute("role", "img"); st.setAttribute("aria-label", `별점 ${r.rating}점`);
  const who = document.createElement("span"); who.className = "rv-name"; who.textContent = r.name;
  top.append(st, who);
  const meta = document.createElement("div"); meta.className = "rv-meta"; meta.textContent = `${r.menu_name} · ${r.visit_label}`;
  const text = document.createElement("p"); text.className = "rv-text"; text.textContent = r.text;
  if (r.id === newId) { const t = document.createElement("span"); t.className = "tag"; t.textContent = "방금 남긴 리뷰"; top.append(t); }
  el.append(top, meta, text);
  if (r.photos && r.photos.length) el.append(ReviewPhotos.strip(r.photos, { info: r }));
  return el;
}

async function load() {
  const btn = $("moreBtn"), hint = $("listHint");
  btn.disabled = true;
  try {
    const r = await fetch("/api/reviews?offset=" + offset, { cache: "no-store" });
    const data = await r.json().catch(() => null);
    if (!r.ok || !data) throw new Error((data && data.error) || "리뷰를 불러오지 못했어요.");
    if (offset === 0 && newId) {
      $("thanks").hidden = false;
      const mine = data.reviews.find(rv => rv.id === newId);
      if (mine) shopReady.then(shop => { const box = ReviewForm.naverBox(mine.text, shop && shop.naver_review_url); if (box) $("thanks").after(box); });
      history.replaceState(null, "", "/reviews");  // 새로고침해도 다시 안 뜨게
    }
    if (offset === 0) {
      $("avgNum").textContent = data.average === null ? "–" : data.average.toFixed(1);
      $("avgStars").textContent = stars(data.average || 0);
      $("countText").textContent = `리뷰 ${data.count}개`;
    }
    for (const rv of data.reviews) $("reviewList").append(reviewCard(rv));
    offset += data.reviews.length;
    hint.hidden = offset > 0;
    if (!offset) hint.textContent = "아직 리뷰가 없어요. 다녀가셨다면 첫 리뷰를 남겨 주세요!";
    btn.hidden = !data.more;
  } catch (e) {
    hint.hidden = false; hint.textContent = e instanceof TypeError ? "인터넷 연결을 확인하고 새로고침해 주세요." : e.message;
  } finally { btn.disabled = false; }
}
const shopReady = fetch("/api/config").then(r => r.ok ? r.json() : null).then(d => {
  const ku = d && d.shop && d.shop.kakao_url;
  if (ku && ku.startsWith("https://pf.kakao.com/")) { $("kakaoBtn").href = ku; $("kakaoBtn").hidden = false; }
  return d && d.shop;
}).catch(() => null);

$("moreBtn").addEventListener("click", load);
load();

// 후기 사진 갤러리: 누르면 크게 보고, 사진 아래 [이 디자인으로 예약하기]
let gOffset = 0;
async function loadGallery() {
  const btn = $("galleryMore");
  btn.disabled = true;
  try {
    const r = await fetch("/api/reviews/gallery?offset=" + gOffset, { cache: "no-store" });
    const data = await r.json().catch(() => null);
    if (!r.ok || !data) return;
    for (const p of data.photos) $("galleryGrid").append(ReviewPhotos.tile(p));
    gOffset += data.photos.length;
    $("galleryBox").hidden = gOffset === 0;
    btn.hidden = !data.more;
  } catch (e) { /* 갤러리는 못 불러와도 리뷰 목록은 그대로 보여요 */ }
  finally { btn.disabled = false; }
}
$("galleryMore").addEventListener("click", loadGallery);
loadGallery();

// home.html 화면의 동작 (보안 규칙 때문에 HTML 안이 아니라 따로 파일로 둬요)
const $ = id => document.getElementById(id);

// 가게 정보 (주소, 이벤트, 지도·인스타그램 주소)
fetch("/api/config", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(data => {
  if (!data || !data.shop) return;
  const s = data.shop;
  // 주소는 두 줄로: 도로명·번지 / 건물·층·호수
  const m = s.address.match(/^(.*?\d+(?:-\d+)?)\s+(.+)$/);
  if (m) $("address").replaceChildren(m[1], document.createElement("br"), m[2]);
  else $("address").textContent = s.address;
  // 전화번호를 누르면 바로 전화가 걸려요
  const tel = document.createElement("a");
  tel.href = "tel:" + s.phone.replace(/[^0-9+]/g, "");
  tel.textContent = s.phone;
  $("phone").replaceChildren(tel);
  $("hours").textContent = (s.closed_weekday === null ? "매일 " : "") + s.hours;
  if (s.event) { $("eventText").textContent = s.event; $("eventBox").hidden = false; }
  // 휴대폰이면 네이버 플레이스 모바일 페이지, 컴퓨터면 네이버 지도로 열어요
  const isPhone = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
  const mapUrl = isPhone ? s.map_url_mobile : s.map_url;
  if (mapUrl && mapUrl.startsWith("https://")) $("mapBtn").href = mapUrl;
  if (s.naver_review_url && s.naver_review_url.startsWith("https://")) $("naverReviewBtn").href = s.naver_review_url;
  if (s.instagram_url && s.instagram_url.startsWith("https://")) { $("instaBtn").href = s.instagram_url; $("drawerInsta").href = s.instagram_url; }
  if (s.kakao_url && s.kakao_url.startsWith("https://pf.kakao.com/")) { $("kakaoBtn").href = s.kakao_url; $("kakaoBtn").hidden = false; }
}).catch(() => {});

// 오늘 예약 가능한 시간 (누르면 오늘 날짜가 골라진 예약 화면으로)
fetch("/api/today", { cache: "no-store" }).then(async r => {
  const data = await r.json().catch(() => null);
  const box = $("todayTimes"), hint = $("todayHint");
  if (!r.ok || !data) { hint.textContent = (data && data.error) || "지금은 예약 가능한 시간을 불러올 수 없어요. 예약하러 가기를 눌러 주세요."; return; }
  $("todayLabel").textContent = data.label;
  if (data.closed) { hint.textContent = "오늘은 쉬는 날이에요. 다른 날짜로 예약해 주세요."; return; }
  // 영업시간 전체를 보여주고, 예약이 찬 시간·지난 시간은 흐리게 표시해요
  for (const t of data.slots || []) {
    const el = document.createElement(t.available ? "a" : "span");
    el.className = "chip" + (t.available ? "" : " off");
    el.textContent = t.label;
    if (t.available) el.href = "/book?" + new URLSearchParams({ date: data.date, time: t.start });
    else el.setAttribute("aria-label", t.label + " 예약 불가");
    box.append(el);
  }
  hint.textContent = data.times.length
    ? "시술에 따라 가능한 시간이 조금 달라질 수 있어요. 시간을 누르면 예약 화면으로 가요."
    : "오늘 예약은 마감됐어요. 내일 이후 날짜로 예약해 주세요.";
}).catch(() => { $("todayHint").textContent = "인터넷 연결을 확인하고 새로고침해 주세요."; });

// 왼쪽 위 메뉴 열기·닫기 (바깥 어두운 곳을 눌러도 닫혀요)
const drawer = $("menuDrawer");
$("menuBtn").addEventListener("click", () => drawer.showModal());
$("menuClose").addEventListener("click", () => drawer.close());
drawer.addEventListener("click", e => { if (e.target === drawer) drawer.close(); });

// 큰 TANRY 로고가 화면에서 사라지면 위 막대에 작은 로고를 보여줘요
const hero = $("homeHero"), bar = document.querySelector(".topbar");
if (hero && bar && "IntersectionObserver" in window) {
  new IntersectionObserver(([e]) => bar.classList.toggle("show-logo", !e.isIntersecting), { rootMargin: "-56px 0px 0px 0px" }).observe(hero);
} else if (bar) bar.classList.add("show-logo");

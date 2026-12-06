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

// 디자인 사진 슬라이드: 3.5초마다 옆으로 넘어가요. 손으로 넘겨도 되고, 누르면 크게 보기 + [이 디자인으로 예약하기]
fetch("/api/designs", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(data => {
  const slides = (data && data.slides) || [];
  if (!slides.length) return;  // 사진이 없으면 칸을 숨겨둬요
  const track = $("designTrack"), dots = $("designDots");
  slides.forEach((s, i) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "car-slide";
    b.setAttribute("aria-label", `${s.menu_name || "디자인"} 사진 크게 보기 (${i + 1}/${slides.length})`);
    const im = document.createElement("img"); im.src = s.url; im.alt = s.menu_name ? `${s.menu_name} 디자인` : "디자인 사진";
    im.loading = i < 2 ? "eager" : "lazy"; im.decoding = "async";
    b.append(im);
    if (s.menu_name || s.kind === "review") {
      const cap = document.createElement("span"); cap.className = "car-cap";
      if (s.kind === "review") { const t = document.createElement("small"); t.textContent = "손님 후기"; cap.append(t); }
      cap.append(s.menu_name || "");
      b.append(cap);
    }
    b.addEventListener("click", () => ReviewPhotos.open(s.url, im.alt, s));
    track.append(b);
    dots.append(document.createElement("i"));
  });
  $("designBox").hidden = false;

  let index = 0, timer = null, resumeAt = 0;
  const items = [...track.children], dotEls = [...dots.children];
  const showDot = () => dotEls.forEach((d, k) => d.classList.toggle("on", k === index));
  function goTo(i) { index = (i + items.length) % items.length; track.scrollTo({ left: items[index].offsetLeft - track.offsetLeft - (track.clientWidth - items[index].offsetWidth) / 2, behavior: "smooth" }); showDot(); }
  // 손으로 넘기면 지금 몇 번째인지 다시 계산
  let t2;
  track.addEventListener("scroll", () => {
    clearTimeout(t2);
    t2 = setTimeout(() => {
      const mid = track.scrollLeft + track.clientWidth / 2;
      let best = 0, dist = Infinity;
      items.forEach((el, k) => { const c = el.offsetLeft - track.offsetLeft + el.offsetWidth / 2, d = Math.abs(c - mid); if (d < dist) { dist = d; best = k; } });
      index = best; showDot();
    }, 80);
  }, { passive: true });
  showDot();
  // 움직임 줄이기를 켠 휴대폰에선 자동으로 넘기지 않아요
  if (items.length < 2 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const pause = () => { resumeAt = Date.now() + 6000; };  // 손님이 만지면 6초 쉬었다가 다시
  ["pointerdown", "touchstart", "wheel", "focusin"].forEach(ev => track.addEventListener(ev, pause, { passive: true }));
  timer = setInterval(() => {
    if (document.hidden || Date.now() < resumeAt || document.querySelector("dialog[open]")) return;
    goTo(index + 1);
  }, 3500);
}).catch(() => {});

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

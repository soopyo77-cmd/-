// home.html 화면의 동작 (보안 규칙 때문에 HTML 안이 아니라 따로 파일로 둬요)
const $ = id => document.getElementById(id);

// 가게 정보 (주소, 이벤트, 지도·인스타그램 주소)
fetch("/api/config", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(data => {
  if (!data || !data.shop) return;
  const s = data.shop;
  $("address").textContent = s.address;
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
  if (s.instagram_url && s.instagram_url.startsWith("https://")) $("instaBtn").href = s.instagram_url;
}).catch(() => {});

// 오늘 예약 가능한 시간 (누르면 오늘 날짜가 골라진 예약 화면으로)
fetch("/api/today", { cache: "no-store" }).then(async r => {
  const data = await r.json().catch(() => null);
  const box = $("todayTimes"), hint = $("todayHint");
  if (!r.ok || !data) { hint.textContent = (data && data.error) || "지금은 예약 가능한 시간을 불러올 수 없어요. 예약하러 가기를 눌러 주세요."; return; }
  $("todayLabel").textContent = data.label;
  if (data.closed) { hint.textContent = "오늘은 쉬는 날이에요. 다른 날짜로 예약해 주세요."; return; }
  if (!data.times.length) { hint.textContent = "오늘 예약은 마감됐어요. 내일 이후 날짜로 예약해 주세요."; return; }
  const max = 8;
  for (const t of data.times.slice(0, max)) {
    const a = document.createElement("a");
    a.className = "chip";
    a.href = "/book?date=" + encodeURIComponent(data.date);
    a.textContent = t.label;
    box.append(a);
  }
  if (data.times.length > max) {
    const more = document.createElement("a");
    more.className = "chip more";
    more.href = "/book?date=" + encodeURIComponent(data.date);
    more.textContent = `+${data.times.length - max}개 더`;
    box.append(more);
  }
  hint.textContent = "시술과 선생님에 따라 가능한 시간이 조금 달라질 수 있어요. 시간을 누르면 예약 화면으로 가요.";
}).catch(() => { $("todayHint").textContent = "인터넷 연결을 확인하고 새로고침해 주세요."; });

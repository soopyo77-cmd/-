// book.html 화면의 동작 (보안 규칙 때문에 HTML 안이 아니라 따로 파일로 둬요)
// 손님 화면: 공통 예약 양식(booking-form.js)을 '손님' 모드로 띄워요
BookingForm.start({
  endpoint: "/api/bookings",
  onDone(result, phone) {
    document.getElementById("doneTo").textContent = "받는 사람: " + phone;
    document.getElementById("doneSms").textContent = result.sms;
    document.getElementById("doneCode").textContent = result.booking.code || "";
    if (result.booking.my_url && result.booking.my_url.startsWith("/my/")) document.getElementById("doneMy").href = result.booking.my_url;
    document.getElementById("bookView").hidden = true;
    document.getElementById("doneView").hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}).catch(() => {});  // 불러오기에 실패하면 화면 위쪽에 이유가 나와요
document.getElementById("againBtn").addEventListener("click", () => {
  BookingForm.reset();
  document.getElementById("doneView").hidden = true;
  document.getElementById("bookView").hidden = false;
});

// 예약번호 복사 버튼
document.getElementById("copyCode").addEventListener("click", async () => {
  const btn = document.getElementById("copyCode");
  const code = document.getElementById("doneCode").textContent.trim();
  if (!code) return;
  try {
    await navigator.clipboard.writeText(code);
  } catch (e) {
    // 복사가 막힌 휴대폰에서는 글자를 선택해 둬서, 길게 눌러 복사할 수 있게 해요
    const range = document.createRange();
    range.selectNodeContents(document.getElementById("doneCode"));
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
    btn.textContent = "선택됨";
    setTimeout(() => { btn.textContent = "복사"; }, 1500);
    return;
  }
  btn.textContent = "복사됨 ✓";
  btn.classList.add("done");
  setTimeout(() => { btn.textContent = "복사"; btn.classList.remove("done"); }, 1500);
});

// 리뷰 보기 화면의 [QR코드 스캔]: 휴대폰 카메라로 가게 리뷰 QR을 읽고 리뷰 쓰는 화면으로 이동해요
// - 크롬(안드로이드)은 휴대폰에 들어 있는 QR 읽기 기능(BarcodeDetector)을 쓰고,
//   아이폰 사파리처럼 없는 곳에서는 jsQR(우리 사이트에 같이 둔 파일)로 읽어요.
(() => {
  const $ = id => document.getElementById(id);
  const dialog = $("scanDialog"), video = $("scanVideo"), msg = $("scanMsg"), canvas = $("scanCanvas");
  let stream = null, timer = null, detector = null, busy = false;

  // 우리 가게 리뷰 QR만 따라가요 (다른 사이트 주소는 열지 않아요)
  function reviewUrl(text) {
    let u;
    try { u = new URL(String(text).trim(), location.origin); } catch (e) { return null; }
    const ours = u.origin === location.origin || u.origin === "https://tnl-booking.vercel.app";
    if (!ours) return null;
    if (u.pathname === "/review" || /^\/my\/[A-Za-z0-9_-]{10,64}\/?$/.test(u.pathname)) return u.pathname + u.search + u.hash;
    return null;
  }

  function found(text) {
    const path = reviewUrl(text);
    if (!path) { msg.textContent = "티앤리 리뷰 QR이 아니에요. 가게에서 보여드린 리뷰 QR을 비춰 주세요."; return false; }
    msg.textContent = "찾았어요! 리뷰 쓰는 화면으로 이동해요…";
    stop();
    location.href = path;
    return true;
  }

  let jsQRReady = null;
  function loadJsQR() {
    if (window.jsQR) return Promise.resolve();
    if (!jsQRReady) jsQRReady = new Promise((ok, fail) => {
      const s = document.createElement("script"); s.src = "/static/vendor/jsqr/jsQR.js";
      s.onload = ok; s.onerror = fail; document.head.append(s);
    });
    return jsQRReady;
  }

  async function decode(source, w, h) {
    if (detector) {
      const codes = await detector.detect(source);
      return codes.length ? codes[0].rawValue : null;
    }
    const scale = Math.min(1, 720 / Math.max(w, h));  // 너무 큰 사진은 줄여서 빨리 읽어요
    canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const code = window.jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
    return code ? code.data : null;
  }

  async function prepare() {
    if ("BarcodeDetector" in window) {
      try {
        const formats = await BarcodeDetector.getSupportedFormats();
        if (formats.includes("qr_code")) { detector = new BarcodeDetector({ formats: ["qr_code"] }); return; }
      } catch (e) { /* 아래 jsQR로 */ }
    }
    await loadJsQR();
  }

  async function tick() {
    if (!stream || busy || video.readyState < 2) return;
    busy = true;
    try {
      const text = await decode(video, video.videoWidth, video.videoHeight);
      if (text) found(text);
    } catch (e) { /* 이번 장면은 건너뛰어요 */ }
    busy = false;
  }

  function stop() {
    clearInterval(timer); timer = null;
    if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
    video.srcObject = null;
  }

  async function start() {
    msg.textContent = "카메라를 켜는 중…";
    $("scanPhotoBtn").hidden = true;
    dialog.showModal();
    try { await prepare(); } catch (e) { msg.textContent = "QR 읽기 준비에 실패했어요. 새로고침 후 다시 눌러 주세요."; return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      msg.textContent = "이 브라우저에서는 화면 안 카메라를 쓸 수 없어요. 아래 버튼으로 사진을 찍거나, 휴대폰 기본 카메라 앱으로 QR을 비춰 주세요.";
      $("scanPhotoBtn").hidden = false;
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      if (!dialog.open) { stop(); return; }
      video.srcObject = stream;
      await video.play();
      msg.textContent = "가게에서 보여드린 리뷰 QR을 네모 안에 비춰 주세요.";
      timer = setInterval(tick, 200);
    } catch (e) {
      stop();
      msg.textContent = e && e.name === "NotAllowedError"
        ? "카메라 사용이 허용되지 않았어요. 브라우저 설정에서 이 사이트의 카메라를 허용하거나, 아래 버튼으로 사진을 찍어 주세요."
        : "카메라를 켜지 못했어요. 아래 버튼으로 사진을 찍거나, 휴대폰 기본 카메라 앱으로 QR을 비춰 주세요.";
      $("scanPhotoBtn").hidden = false;
    }
  }

  // 카메라 화면을 못 쓰면: 사진을 찍어서 읽기
  $("scanPhoto").addEventListener("change", async e => {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    msg.textContent = "사진에서 QR을 찾는 중…";
    try {
      const bmp = await createImageBitmap(file);
      const text = await decode(bmp, bmp.width, bmp.height);
      if (!text) msg.textContent = "사진에서 QR을 찾지 못했어요. QR이 크고 선명하게 나오게 다시 찍어 주세요.";
      else found(text);
    } catch (err) { msg.textContent = "사진을 읽지 못했어요. 다시 찍어 주세요."; }
  });

  // 카메라를 처음 쓸 때는 먼저 이유를 알려주고, 손님이 [카메라 켜기]를 누르면 켜요
  async function cameraAllowed() {
    try { return (await navigator.permissions.query({ name: "camera" })).state === "granted"; }
    catch (e) { return false; }  // 물어볼 수 없는 브라우저는 안내를 보여줘요
  }
  const camPop = $("camPop");
  $("scanBtn").addEventListener("click", async () => {
    if (await cameraAllowed()) { start(); return; }
    camPop.showModal();
  });
  $("camNo").addEventListener("click", () => camPop.close());
  $("camYes").addEventListener("click", () => { camPop.close(); setTimeout(start, 200); });
  $("scanClose").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", stop);
  window.addEventListener("pagehide", stop);
})();

/* 최신 전환 효과 도우미 (머리 부분에서 먼저 읽어요)
   1) 화면 넘김 방향: 뒤로 가기면 왼쪽에서, 앞으로 가면 오른쪽에서 밀려 들어와요 (View Transition types)
   2) 숫자 카운트업: 관리자 화면의 매출·숫자가 0에서 올라가며 바뀌어요 */
(function () {
  function dir(from, to) {
    try {
      const nav = window.navigation;
      if (!nav || !nav.activation) return "forward";
      const a = nav.activation;
      if (a.navigationType === "traverse" && a.from && a.entry && a.entry.index < a.from.index) return "back";
    } catch (e) {}
    return "forward";
  }
  window.addEventListener("pagereveal", e => {
    if (e.viewTransition && e.viewTransition.types) e.viewTransition.types.add(dir());
  });

  // ----- 숫자 카운트업 -----
  const busy = new WeakSet();
  function countUp(el) {
    if (busy.has(el)) return;
    const text = el.textContent, m = text.match(/[\d,]+/);
    if (!m) return;
    const target = parseInt(m[0].replace(/,/g, ""), 10);
    if (!isFinite(target) || target === 0 || el.dataset.shown === text) return;
    const comma = m[0].includes(","), pre = text.slice(0, m.index), post = text.slice(m.index + m[0].length);
    const t0 = performance.now(), dur = 700;
    busy.add(el);
    (function step(now) {
      const p = Math.min(1, (now - t0) / dur), eased = 1 - Math.pow(1 - p, 3);
      const v = Math.round(target * eased);
      el.textContent = pre + (comma ? v.toLocaleString("ko-KR") : String(v)) + post;
      if (p < 1) requestAnimationFrame(step); else { el.textContent = text; el.dataset.shown = text; busy.delete(el); }
    })(t0);
  }
  function watch() {
    document.querySelectorAll(".week-sum b, .owner-page .stat b").forEach(el => {
      new MutationObserver(() => countUp(el)).observe(el, { childList: true, characterData: true, subtree: true });
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", watch); else watch();
})();

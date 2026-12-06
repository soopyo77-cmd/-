// 모든 팝업창(dialog): 열 때는 스프링처럼 부드럽게 튀어나오고(style.css), 닫을 때는 살짝 작아지며 사라져요.
// dialog.close()를 부르면 닫히는 움직임을 먼저 보여주고 진짜로 닫아요. Esc·뒤로 가기로 닫을 때도 똑같아요.
(() => {
  if (!window.HTMLDialogElement) return;
  const proto = HTMLDialogElement.prototype;
  const nativeClose = proto.close;
  proto.close = function (value) {
    if (!this.open || this.hasAttribute("data-closing")) return;
    this.setAttribute("data-closing", "");
    setTimeout(() => {
      this.removeAttribute("data-closing");
      nativeClose.call(this, value);
    }, this.classList.contains("drawer") ? 240 : 190);
  };
  // Esc로 닫을 때: 화면 쪽에서 막지 않았으면(취소하는 중 등) 부드럽게 닫아요
  document.addEventListener("cancel", e => {
    const d = e.target;
    if (!(d instanceof HTMLDialogElement)) return;
    d.addEventListener("cancel", ev => { if (!ev.defaultPrevented) { ev.preventDefault(); d.close(); } }, { once: true });
  }, true);
})();

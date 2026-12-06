// 모든 화면: 문장이 마침표로 끝나면 다음 문장은 새 줄에서 시작해요.
// "있어요. 시간을" → "있어요." ↵ "시간을"  (숫자 뒤 마침표 "4.9", "1. 제목"은 그대로)
// 나중에 바뀌는 글(안내·오류 문구)도 자동으로 맞춰요. 손님이 쓴 리뷰 글과 입력칸은 건드리지 않아요.
(() => {
  const RE = /([가-힣)」])\.[  ]+(?=\S)/g;
  const SKIP = "script, style, textarea, select, option, button, input, [contenteditable], .rv-text, .no-break";

  const TAIL = /([가-힣)」])\.[ \u00a0]+$/; // "있어요. <b>굵은 글</b>"처럼 다음 글이 다른 태그에 있을 때

  function fix(node) {
    if (node.nextSibling && node.nextSibling.nodeName !== "BR" && TAIL.test(node.nodeValue)) {
      const parent = node.parentElement;
      if (parent && !parent.closest(SKIP)) { node.nodeValue = node.nodeValue.replace(TAIL, "$1."); node.after(document.createElement("br")); }
    }
    if (!RE.test(node.nodeValue)) return;
    RE.lastIndex = 0;
    const parent = node.parentElement;
    if (!parent || parent.closest(SKIP)) return;
    const parts = node.nodeValue.split(RE); // [앞글, 글자, 뒷글, 글자, ...]
    const frag = document.createDocumentFragment();
    let text = parts[0];
    for (let i = 1; i < parts.length; i += 2) {
      frag.append(text + parts[i] + ".", document.createElement("br"));
      text = parts[i + 1];
    }
    frag.append(text);
    node.replaceWith(frag);
  }

  function scan(root) {
    if (root.nodeType === 3) { fix(root); return; }
    if (root.nodeType !== 1 || root.closest(SKIP)) return;
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walk.nextNode()) nodes.push(walk.currentNode);
    nodes.forEach(fix);
  }

  function start() {
    scan(document.body);
    new MutationObserver(list => {
      for (const m of list) {
        if (m.type === "characterData") fix(m.target);
        else m.addedNodes.forEach(scan);
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();

"""地图页移动端补丁：触摸拖动 / 双指缩放 / 双击放大 / 侧栏抽屉。

源地图页只监听鼠标事件，手机上没有 canvas 拖动与缩放；这里在不改原脚本的前提下
追加一层触摸交互，并把 286px 固定侧栏在窄屏改成可开关的抽屉。
"""

MARK = "/* FH6_MOBILE_PATCH */"

CSS = """
/* FH6_MOBILE_PATCH */
#cv{touch-action:none;-webkit-user-select:none;user-select:none}
#mtoggle{display:none;position:fixed;left:12px;top:12px;z-index:60;align-items:center;gap:6px;
  height:40px;padding:0 14px;border-radius:99px;border:1px solid #2a3a4a;
  background:rgba(17,24,35,.94);color:#e8eef6;font:500 13px/1 system-ui,sans-serif;
  box-shadow:0 6px 20px rgba(0,0,0,.35);cursor:pointer}
#mmask{display:none;position:fixed;inset:0;z-index:35;background:rgba(0,0,0,.45)}
body.nav-open #mmask{display:block}
body.nav-open #mtoggle{display:none}
body.nav-open #backlink{display:none}
@media(max-width:820px){
  #app{display:block}
  #stage{height:100%}
  aside{position:fixed;left:0;top:0;bottom:0;z-index:40;width:min(86vw,330px);
    transform:translateX(-102%);transition:transform .22s ease;box-shadow:0 0 60px rgba(0,0,0,.55)}
  body.nav-open aside{transform:none}
  #mtoggle{display:inline-flex}
  .legend{display:none}
  .hud{right:12px;bottom:14px;gap:8px}
  .hud .btn{min-width:44px;height:44px;border-radius:12px;font-size:16px}
  .hud .scale{display:none}
  #backlink{top:auto !important;bottom:14px;right:12px;left:auto;padding:6px 10px;font-size:12px;
    height:auto;z-index:20 !important;opacity:.92}
  .card{left:10px;right:10px;top:auto;bottom:70px;width:auto;max-width:none;max-height:calc(100% - 135px);overflow-y:auto}
}
"""

JS = r"""
/* FH6_MOBILE_PATCH */
(function () {
  if (window.__fh6Mobile) return;
  window.__fh6Mobile = true;

  var cv = document.getElementById('cv');
  var stage = document.getElementById('stage');
  if (!cv || !stage) return;

  /* 侧栏抽屉 */
  var btn = document.createElement('button');
  btn.id = 'mtoggle';
  btn.type = 'button';
  btn.innerHTML = '<span style="font-size:15px">☰</span> 筛选 / 图例';
  document.body.appendChild(btn);
  var mask = document.createElement('div');
  mask.id = 'mmask';
  document.body.appendChild(mask);
  function closeNav() {
    document.body.classList.remove('nav-open');
    setTimeout(function () { if (typeof resize === 'function') resize(); }, 240);
  }
  btn.addEventListener('click', function (e) {
    e.stopPropagation();
    document.body.classList.toggle('nav-open');
    setTimeout(function () { if (typeof resize === 'function') resize(); }, 240);
  });
  mask.addEventListener('click', closeNav);

  function pt(t) {
    var r = cv.getBoundingClientRect();
    return { x: t.clientX - r.left, y: t.clientY - r.top };
  }

  var mode = null, start = null, pinch = null, moved = false, lastTap = 0, lastPt = null;

  cv.addEventListener('touchstart', function (e) {
    if (document.body.classList.contains('nav-open')) { closeNav(); return; }
    if (e.touches.length === 1) {
      e.preventDefault();
      mode = 'pan'; start = pt(e.touches[0]); moved = false; lastPt = start;
    } else if (e.touches.length === 2) {
      e.preventDefault();
      var a = pt(e.touches[0]), b = pt(e.touches[1]);
      mode = 'pinch'; moved = true;
      pinch = { d: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)), k: view.k,
                cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2 };
    }
  }, { passive: false });

  cv.addEventListener('touchmove', function (e) {
    if (!mode) return;
    e.preventDefault();
    if (mode === 'pan' && e.touches.length === 1) {
      var p = pt(e.touches[0]);
      var dx = p.x - start.x, dy = p.y - start.y;
      if (Math.abs(dx) + Math.abs(dy) > 5) moved = true;
      view.x += dx; view.y += dy;
      start = p; lastPt = p;
      draw();
    } else if (mode === 'pinch' && e.touches.length === 2) {
      var a = pt(e.touches[0]), b = pt(e.touches[1]);
      var d = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
      var cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
      var k = Math.min(60, Math.max(0.05, pinch.k * (d / pinch.d)));
      var wx = (cx - view.x) / view.k, wy = (cy - view.y) / view.k;
      view.k = k;
      view.x = cx - wx * k + (cx - pinch.cx);
      view.y = cy - wy * k + (cy - pinch.cy);
      pinch.cx = cx; pinch.cy = cy; pinch.d = d; pinch.k = k;
      draw();
    }
  }, { passive: false });

  cv.addEventListener('touchend', function (e) {
    if (mode === 'pan' && !moved && lastPt) {
      var now = Date.now();
      if (now - lastTap < 300) {
        if (typeof zoomAt === 'function') zoomAt(lastPt.x, lastPt.y, view.k * 1.8);
        lastTap = 0;
      } else {
        lastTap = now;
        var hit = (typeof pick === 'function') ? pick(lastPt.x, lastPt.y) : null;
        if (hit && typeof show === 'function') show(hit);
        else { var card = document.getElementById('card'); if (card) card.style.display = 'none'; }
      }
    }
    if (!e.touches || e.touches.length === 0) { mode = null; pinch = null; }
    else if (e.touches.length === 1) { mode = 'pan'; start = pt(e.touches[0]); moved = true; }
  }, { passive: false });

  cv.addEventListener('touchcancel', function () { mode = null; pinch = null; });

  /* 手机竖屏：底图方形，按「填满高度」铺开，避免上下大黑边；用户可再拖动/缩放 */
  function fitCover() {
    if (innerWidth > 820) return;
    var w = stage.clientWidth, h = stage.clientHeight;
    var bounds = typeof MAP_RECT === 'object' ? MAP_RECT : {x:0,y:0,width:4096,height:4096};
    var s = Math.max(w / bounds.width, h / bounds.height);
    view.k = s; view.x = (w - bounds.width * s) / 2 - bounds.x * s; view.y = (h - bounds.height * s) / 2 - bounds.y * s;
    draw();
  }
  setTimeout(fitCover, 80);
  addEventListener('load', function () { setTimeout(fitCover, 60); });

  addEventListener('orientationchange', function () {
    setTimeout(function () { if (typeof resize === 'function') resize(); }, 260);
  });
})();
"""


def _strip(html: str) -> str:
    """移除旧版本注入的 JS（早期版本忘了包 <script>），便于重新注入。"""
    sig = "(function () {\n  if (window.__fh6Mobile)"
    i = html.find(sig)
    if i == -1:
        return html
    j = html.find("})();", i)
    if j == -1:
        return html
    j += 5
    start = i
    pre = html[max(0, i - 60):i]
    if "<script>" in pre:
        start = html.rfind("<script>", 0, i)
    else:
        k = html.rfind(MARK, 0, i)
        if k != -1 and i - k < 60:
            start = k
    return html[:start] + html[j:]


def _strip_css(html: str) -> str:
    i = html.find(MARK)
    if i == -1:
        return html
    j = html.find("</style>", i)
    if j == -1:
        return html
    return html[:i] + html[j:]


def patch(html: str) -> str:
    """注入移动端 CSS/JS（幂等，可刷新旧补丁）。"""
    html = _strip_css(_strip(html))
    html = html.replace("</style>", CSS + "\n</style>", 1)
    html = html.replace("</body>", "<script>\n" + JS + "\n</script>\n</body>", 1)
    return html

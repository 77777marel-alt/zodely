document.documentElement.classList.add("js");
// Zodely: 1) показывает текст на дату устройства посетителя (Латинская Америка позже Испании);
// 2) запоминает знак и подсвечивает его на главной. Всё в try/catch: хранилище может быть закрыто.
(function () {
  function iso(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  var days = document.querySelectorAll('article.day[data-day]');
  if (days.length > 1) {
    var today = iso(new Date());
    var match = document.querySelector('article.day[data-day="' + today + '"]');
    if (match) days.forEach(function (a) { a.hidden = a !== match; });
  }
  var page = document.querySelector('[data-sign-page]');
  try {
    if (page) localStorage.setItem('zodely_sign', page.getAttribute('data-sign-page'));
    var mine = localStorage.getItem('zodely_sign');
    var grid = document.querySelector('[data-sign-grid]');
    if (grid && mine) {
      var el = grid.querySelector('[data-sign="' + mine + '"]');
      if (el) { el.classList.add('mine'); grid.insertBefore(el, grid.firstChild); }
    }
  } catch (e) {}
})();

// форма заказа: время рождения «не знаю» и отметка времени для защиты от ботов
(function () {
  document.querySelectorAll("[data-ts]").forEach(function (i) { i.value = String(Date.now()); });
  document.querySelectorAll("[data-time-unknown]").forEach(function (cb) {
    var box = cb.closest("fieldset"), t = box && box.querySelector("[data-time]");
    if (!t) return;
    var sync = function () { t.required = !cb.checked; t.disabled = cb.checked; if (cb.checked) t.value = ""; };
    cb.addEventListener("change", sync); sync();
  });
})();

// плавное появление блоков ниже первого экрана
(function () {
  if (!("IntersectionObserver" in window)) return;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var els = document.querySelectorAll("main > section:not(.hh):not(.sh), main > nav.all, main > aside, main > .mine-card, .grid > .sign");
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
  }, { rootMargin: "0px 0px -6% 0px" });
  els.forEach(function (el, i) {
    if (el.getBoundingClientRect().top < innerHeight) return;
    el.classList.add("rv");
    if (el.classList.contains("sign")) el.style.transitionDelay = (i % 4) * 60 + "ms";
    io.observe(el);
  });
})();

// личное приветствие на главной: знак, который человек уже открывал
(function () {
  var card = document.querySelector("[data-mine-card]"), data = document.getElementById("mine-data");
  if (!card || !data) return;
  try {
    var mine = localStorage.getItem("zodely_sign"); if (!mine) return;
    var d = JSON.parse(data.textContent)[mine]; if (!d) return;
    card.href = d.u;
    card.querySelector("[data-mi]").src = d.img || "";
    if (!d.img) card.querySelector("[data-mi]").remove();
    card.querySelector("[data-mk]").textContent = d.k;
    card.querySelector("[data-mh]").textContent = d.h;
    card.querySelector("[data-mt]").textContent = d.t;
    card.hidden = false;
  } catch (e) {}
})();

// Звёздное небо с падающими звёздами в блоке Таро (как на SELÉNE)
(function () {
  var boxes = document.querySelectorAll(".tq");
  if (!boxes.length || !window.requestAnimationFrame) return;
  var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  boxes.forEach(function (box) {
    var cv = document.createElement("canvas");
    cv.className = "tq-sky"; cv.setAttribute("aria-hidden", "true");
    box.insertBefore(cv, box.firstChild);
    var ctx = cv.getContext("2d"), W = 0, H = 0, dpr = Math.min(window.devicePixelRatio || 1, 2);
    var stars = [], shots = [], run = false, next = 0;
    function size() {
      var r = box.getBoundingClientRect(); W = r.width; H = r.height;
      cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var n = Math.round(W * H / 2600); stars = [];
      for (var i = 0; i < n; i++) {
        var big = Math.random() < 0.12;
        stars.push({ x: Math.random() * W, y: Math.random() * H,
          r: big ? 1.1 + Math.random() * 0.9 : 0.35 + Math.random() * 0.65,
          gold: Math.random() < 0.3, a: 0.35 + Math.random() * 0.6,
          sp: 0.6 + Math.random() * 1.8, ph: Math.random() * 6.28, big: big });
      }
    }
    function shoot(t) {
      var ang = (20 + Math.random() * 18) * Math.PI / 180, v = 0.45 + Math.random() * 0.25;
      shots.push({ x: Math.random() * W * 0.8, y: -10 + Math.random() * H * 0.35,
        vx: Math.cos(ang) * v, vy: Math.sin(ang) * v, len: 120 + Math.random() * 70, t0: t, life: 900 + Math.random() * 500 });
      next = t + 2200 + Math.random() * 3500;
    }
    function draw(t) {
      ctx.clearRect(0, 0, W, H);
      for (var i = 0; i < stars.length; i++) {
        var s = stars[i], a = s.a * (0.55 + 0.45 * Math.sin(t / 1000 * s.sp + s.ph));
        var col = s.gold ? "243,221,168" : "255,255,255";
        if (s.big) {
          var g = ctx.createRadialGradient(s.x, s.y, 0, s.x, s.y, s.r * 5);
          g.addColorStop(0, "rgba(" + col + "," + (a * 0.55) + ")"); g.addColorStop(1, "rgba(" + col + ",0)");
          ctx.fillStyle = g; ctx.beginPath(); ctx.arc(s.x, s.y, s.r * 5, 0, 6.28); ctx.fill();
        }
        ctx.fillStyle = "rgba(" + col + "," + a + ")";
        ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 6.28); ctx.fill();
      }
      if (t > next) shoot(t);
      shots = shots.filter(function (m) {
        var k = (t - m.t0) / m.life; if (k > 1) return false;
        var d = (t - m.t0), hx = m.x + m.vx * d, hy = m.y + m.vy * d;
        var tx = hx - m.vx / Math.hypot(m.vx, m.vy) * m.len, ty = hy - m.vy / Math.hypot(m.vx, m.vy) * m.len;
        var al = k < 0.15 ? k / 0.15 : 1 - (k - 0.15) / 0.85;
        var g = ctx.createLinearGradient(hx, hy, tx, ty);
        g.addColorStop(0, "rgba(255,248,230," + al + ")"); g.addColorStop(1, "rgba(255,248,230,0)");
        ctx.strokeStyle = g; ctx.lineWidth = 1.8; ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(tx, ty); ctx.stroke();
        ctx.fillStyle = "rgba(255,250,240," + al + ")"; ctx.beginPath(); ctx.arc(hx, hy, 1.8, 0, 6.28); ctx.fill();
        return true;
      });
      if (run) requestAnimationFrame(draw);
    }
    size();
    window.addEventListener("resize", function () { size(); if (still) draw(0); });
    if (still) { draw(0); return; }
    next = performance.now() + 800;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (en) {
        var v = en[0].isIntersecting;
        if (v && !run) { run = true; requestAnimationFrame(draw); } else if (!v) run = false;
      }).observe(box);
    } else { run = true; requestAnimationFrame(draw); }
  });
})();

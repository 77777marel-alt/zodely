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

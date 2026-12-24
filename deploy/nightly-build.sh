#!/bin/bash
# Ночная сборка Zodely: новая папка → проверки → переключение current → reload Caddy.
# При ошибке сайт остаётся на прошлой сборке. Запуск: root, cron 00:30 по Афинам.
set -uo pipefail
BASE=/srv/zodely
TS=$(TZ=Europe/Athens date +%Y%m%d-%H%M%S)
OUT=$BASE/builds/$TS
LOG=$BASE/data/build.log
# отпечатки страниц прошлой сборки: по ним генератор ставит настоящие даты изменения в sitemap
STATE=$BASE/data/sitemap-state.json
echo "=== $(date -Is) сборка $TS" >> "$LOG"
if ! runuser -u app -- bash -c "cd $BASE/app/generator && $BASE/venv/bin/python build.py --out $OUT --state $STATE" >> "$LOG" 2>&1; then
  echo "ОШИБКА сборки, сайт остался на прошлой версии" >> "$LOG"
  rm -rf "$OUT" "$STATE.new" "$STATE.changed"
  exit 1
fi
# минимальная проверка результата
n=$(find "$OUT" -name index.html | wc -l)
if [ "$n" -lt 500 ] || [ ! -f "$OUT/redirects.caddy" ]; then
  echo "ОШИБКА: мало страниц ($n), переключение отменено" >> "$LOG"; rm -rf "$OUT" "$STATE.new" "$STATE.changed"; exit 1
fi
ln -sfn "$OUT" $BASE/current.new && mv -Tf $BASE/current.new $BASE/current
if caddy validate --config /etc/caddy/Caddyfile >> "$LOG" 2>&1; then
  systemctl reload caddy
else
  echo "ОШИБКА caddy validate — смотреть redirects.caddy" >> "$LOG"
fi
# сайт уже на новой сборке: запомнить отпечатки и сообщить IndexNow о новых и изменённых страницах
if [ -f "$STATE.new" ]; then
  mv -f "$STATE.new" "$STATE"
  runuser -u app -- $BASE/venv/bin/python $BASE/app/deploy/indexnow.py "$STATE.changed" $BASE/app/deploy/indexnow-key.txt >> "$LOG" 2>&1 || true
  rm -f "$STATE.changed"
fi
# хранить 7 последних сборок
ls -1dt $BASE/builds/*/ 2>/dev/null | tail -n +8 | xargs -r rm -rf
echo "OK: $n страниц" >> "$LOG"
tail -n 400 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; chown app:app "$LOG"

#!/bin/bash
# Ночная сборка Zodely: новая папка → проверки → переключение current → reload Caddy.
# При ошибке сайт остаётся на прошлой сборке. Запуск: root, cron 00:30 по Афинам.
set -uo pipefail
BASE=/srv/zodely
TS=$(TZ=Europe/Athens date +%Y%m%d-%H%M%S)
OUT=$BASE/builds/$TS
LOG=$BASE/data/build.log
echo "=== $(date -Is) сборка $TS" >> "$LOG"
if ! runuser -u app -- bash -c "cd $BASE/app/generator && $BASE/venv/bin/python build.py --out $OUT" >> "$LOG" 2>&1; then
  echo "ОШИБКА сборки, сайт остался на прошлой версии" >> "$LOG"
  rm -rf "$OUT"
  exit 1
fi
# минимальная проверка результата
n=$(find "$OUT" -name index.html | wc -l)
if [ "$n" -lt 500 ] || [ ! -f "$OUT/redirects.caddy" ]; then
  echo "ОШИБКА: мало страниц ($n), переключение отменено" >> "$LOG"; rm -rf "$OUT"; exit 1
fi
ln -sfn "$OUT" $BASE/current.new && mv -Tf $BASE/current.new $BASE/current
if caddy validate --config /etc/caddy/Caddyfile >> "$LOG" 2>&1; then
  systemctl reload caddy
else
  echo "ОШИБКА caddy validate — смотреть redirects.caddy" >> "$LOG"
fi
# хранить 7 последних сборок
ls -1dt $BASE/builds/*/ 2>/dev/null | tail -n +8 | xargs -r rm -rf
echo "OK: $n страниц" >> "$LOG"
tail -n 400 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; chown app:app "$LOG"

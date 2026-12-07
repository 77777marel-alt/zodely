#!/bin/bash
# Выкладка Zodely на общий сервер Fornex. Запускается workflow «Deploy to Fornex» от root.
# Трогает только своё: /srv/zodely, /etc/caddy/sites/zodely.caddy, пул PHP-FPM zodely, /etc/cron.d/zodely.
set -euo pipefail
BASE=/srv/zodely
REL=/tmp/zodely-release.tgz

echo "== пакеты"
need=""
command -v php-fpm8.3 >/dev/null || need="$need php8.3-fpm"
command -v php >/dev/null || need="$need php8.3-cli"
php -m 2>/dev/null | grep -qi '^curl$' || need="$need php8.3-curl"
php -m 2>/dev/null | grep -qi '^mbstring$' || need="$need php8.3-mbstring"
dpkg -s python3-venv >/dev/null 2>&1 || need="$need python3-venv"
if [ -n "$need" ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq $need
fi

echo "== папки"
mkdir -p $BASE/builds $BASE/data $BASE/secrets
chown app:app $BASE $BASE/builds $BASE/data $BASE/secrets
chmod 700 $BASE/data $BASE/secrets

echo "== код"
rm -rf $BASE/app.new && mkdir -p $BASE/app.new
tar xzf $REL -C $BASE/app.new
cp $BASE/app.new/server/config.sample.php $BASE/app.new/server/config.php
chown -R app:app $BASE/app.new
rm -rf $BASE/app.old; [ -d $BASE/app ] && mv $BASE/app $BASE/app.old
mv $BASE/app.new $BASE/app
chmod +x $BASE/app/deploy/*.sh

echo "== python"
[ -x $BASE/venv/bin/python ] || runuser -u app -- python3 -m venv $BASE/venv
runuser -u app -- $BASE/venv/bin/pip install -q --disable-pip-version-check -r $BASE/app/requirements.txt

echo "== секреты (только если пришли новые)"
for f in resend-key stripe-webhook-secret; do
  if [ -s /tmp/zodely-$f ]; then
    install -o app -g app -m 600 /tmp/zodely-$f $BASE/secrets/$f.txt
    echo "$f обновлён ($(wc -c < $BASE/secrets/$f.txt) байт)"
  fi
  rm -f /tmp/zodely-$f
done
[ -s $BASE/secrets/unsub-key.txt ] || { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > $BASE/secrets/unsub-key.txt; chown app:app $BASE/secrets/unsub-key.txt; chmod 600 $BASE/secrets/unsub-key.txt; }
for f in resend-key stripe-webhook-secret unsub-key; do
  printf '%-24s %s\n' "$f" "$([ -s $BASE/secrets/$f.txt ] && echo есть || echo НЕТ)"
done

echo "== PHP-FPM"
install -m 644 $BASE/app/deploy/php-fpm-zodely.conf /etc/php/8.3/fpm/pool.d/zodely.conf
php-fpm8.3 -t
systemctl enable -q php8.3-fpm
systemctl reload php8.3-fpm || systemctl restart php8.3-fpm

echo "== первая/новая сборка сайта"
bash $BASE/app/deploy/nightly-build.sh || { tail -40 $BASE/data/build.log; exit 1; }
tail -3 $BASE/data/build.log

echo "== Caddy"
install -m 644 $BASE/app/deploy/zodely.caddy /etc/caddy/sites/zodely.caddy
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy

echo "== cron"
cat > /etc/cron.d/zodely <<'CRON'
# Zodely: ночная сборка 00:30 по Афинам (сервер в Europe/Athens), письма раз в час
30 0 * * * root /srv/zodely/app/deploy/nightly-build.sh
5 * * * * app php /srv/zodely/app/server/cron/daily.php >> /srv/zodely/data/cron.log 2>&1
CRON
chmod 644 /etc/cron.d/zodely

echo "== проверка"
sleep 2
for u in /es/ /fr/ /el/ /es/servicios/ /static/site.css; do
  printf '%-22s %s\n' "$u" "$(curl -s -o /dev/null -w '%{http_code}' --resolve zodely.com:443:127.0.0.1 https://zodely.com$u -k)"
done
printf '%-22s %s\n' "POST order (пустой)" "$(curl -s -o /dev/null -w '%{http_code}' --resolve zodely.com:443:127.0.0.1 -k -X POST https://zodely.com/api/order.php)"
printf '%-22s %s\n' "webhook без подписи" "$(curl -s -w ' %{http_code}' --resolve zodely.com:443:127.0.0.1 -k -X POST https://zodely.com/api/stripe-webhook.php)"
printf '%-22s %s\n' "lib снаружи" "$(curl -s -o /dev/null -w '%{http_code}' --resolve zodely.com:443:127.0.0.1 -k --path-as-is https://zodely.com/api/../lib/zodely.php)"
echo "соседи: specvane $(curl -s -o /dev/null -w '%{http_code}' 127.0.0.1:3000/en)"
echo "== здоровье"
uptime; free -h | head -2; df -h / | tail -1

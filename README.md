# Zodely — генератор сайта гороскопов

Статичный сайт zodely.com: каждую ночь скрипт считает небо и собирает HTML-страницы на испанском, французском и греческом.
ТЗ — `Zodely-TZ.md` (и в файлах проекта Claude).

## Что уже готово (7.12.2026)

| Часть | Файл | Состояние |
| --- | --- | --- |
| Расчёт неба | `generator/sky.py` | Луна (знак, фаза, %, время смены знака), Солнце и планеты, ретроградность, станции, входы в знаки, аспекты Луны с точным временем, аспекты планет |
| Проверка расчётов | `generator/verify_sky.py` | 30 случайных дат против эфемерид NASA JPL DE421. Расхождение — до 20″ (порог по Луне 1°). При ошибке сборка останавливается |
| Банк фраз | `generator/phrases/es.yaml`, `fr.yaml`, `el.yaml` | День, неделя и месяц: 12 солнечных домов, фазы, новолуния и полнолуния по домам, ретроградные планеты, аспекты, подсказки по дням. Работает сразу для всех 12 знаков |
| Сборка текста | `generator/text.py` | День 220–320 слов, неделя 290–510 (в среднем ~410), месяц 760–910. Факты с датами и часами в каждом тексте |
| События периода | `generator/sky.py` → `period_events` | Точные аспекты планет, входы в знаки, развороты (станции), четверти Луны, путь Луны по дням. Кэш в `cache/` |
| Автопроверки | `generator/checks.py` | Нет одинаковых абзацев у разных знаков в один день, нет повторов с соседним днём, нет пустых мест. Месяц прогона: 0 ошибок |
| Генератор | `generator/build.py` | Корень (выбор языка), главная, знак сегодня / завтра / неделя / месяц ×12, страницы с датой (D−13…D+7), «Луна сегодня», юридические страницы — на трёх языках. Архив месяцев с декабря 2026, hreflang, canonical, Schema.org, sitemap (+ отдельная карта дат), robots, `redirects.caddy` (301 для дат старше 14 дней). ~700 страниц за 30 с |
| Юридическое | `generator/legal/*.yaml`, `legal/business.yaml` | Условия, конфиденциальность (GDPR), cookies, возврат, реквизиты — на каждом языке свой текст, noindex. Реквизиты (ΑΦΜ, ΓΕΜΗ, телефон, хостер) — в `business.yaml`, только на странице реквизитов |
| Платные услуги | `generator/services/*.yaml`, `services/prices.yaml` | Раздел услуг, 4 страницы (натальная карта 19 €, совместимость 39 €, месяц 19 €, год 39 €), «спасибо» — на трёх языках. Форма заказа, Schema.org Service + Offer + FAQPage. Натальная карта — noindex (по ТЗ её держит в поиске SELÉNE). Ссылки на услуги: подвал, главная, страницы знаков, месяц → личный прогноз на месяц |
| Заказы и оплата | `server/` (PHP) | `api/order.php` — проверка формы, защита от ботов, `orders.csv`, переход на Stripe Payment Link с кодом `ZD-ГГММДД-XXXX`. `api/stripe-webhook.php` — проверка подписи, `paid.csv`, письмо клиенту и Максиму. `cron/daily.php` — письмо через 30 дней с −20 %, удаление неоплаченных заявок старше 30 дней. `api/unsubscribe.php` — отписка. Письма через Resend |
| Оформление | `generator/templates/`, `static/` | Вариант A «Прогноз» утверждён 07.12.2026. Шрифт Manrope (latin, latin-ext, greek) лежит в `static/fonts`, без Google Fonts |

## Как запустить

```
pip install -r requirements.txt
cd generator
python3 sky.py 2026-12-07 Europe/Madrid      # небо на день
python3 text.py el aries 2026-12-07          # текст гороскопа
python3 checks.py 2026-12-07 31              # автопроверка за месяц
python3 build.py --date 2026-12-07 --out ../dist/test
```

## Дальше по ТЗ

1. Максим: прогнать файлы из папки `на проверку` через ChatGPT и прислать правки.
2. Карта дня Таро (нужны фото 78 карт), картинки знаков 1200×675 под Discover, финальные иконки знаков.
3. Лунный календарь по месяцам и справочные страницы «Луна в знаке».
4. Окно cookies не нужно, пока нет аналитики; добавить перед AdSense.
5. Stripe: создать аккаунт «Zodely», 4 Payment Links, webhook, промокод ZODELY20; ключ Resend (см. «Заказы на сервере»).
6. Сервер: пользователь Linux, блок в Caddy, cron 00:30, переключение current, кэш Cloudflare, IndexNow.

Недоделано и известно: иконки знаков временные; картинки 1200×675 под Discover и фото карт Таро — ещё нет; ссылка подвала для греческого ведёт на maxwebcreative.com/ (уточнить адрес греческой версии).

## Caddy (на сервере)

```
zodely.com {
    root * /srv/zodely/current
    import /srv/zodely/current/redirects.caddy
    file_server
    header /static/* Cache-Control "public, max-age=31536000, immutable"
    header /*.html Cache-Control "public, max-age=600"
}
```

## Заказы на сервере (PHP)

```
/srv/zodely/app/server/          ← папка server/ из репозитория
    config.php                   ← копия config.sample.php с настоящими ссылками Stripe (в git не хранится)
/srv/zodely/data/                ← orders.csv, paid.csv, followups.csv, unsubscribed.csv (0700, владелец — пользователь PHP-FPM)
/srv/zodely/secrets/             ← 0700
    stripe-webhook-secret.txt    ← whsec_… (вставляет Максим), 0600
    resend-key.txt               ← re_… (вставляет Максим), 0600
    unsub-key.txt                ← случайная строка: openssl rand -hex 32, 0600
```

Добавить в блок Caddy перед `file_server`:

```
    handle /api/* {
        root * /srv/zodely/app/server
        php_fastcgi unix//run/php/php-fpm.sock
    }
```

Cron (каждый час в :05):

```
5 * * * * php /srv/zodely/app/server/cron/daily.php >> /srv/zodely/data/cron.log 2>&1
```

Stripe:
- 4 Payment Links (EUR), в каждой: «After payment → Don't show confirmation page → Redirect» на `https://zodely.com/api/thanks.php` (он сам отправит на «спасибо» нужного языка), «Allow promotion codes». Одна ссылка на услугу для всех языков; язык страницы оплаты задаёт `locale`.
- Webhook: `https://zodely.com/api/stripe-webhook.php`, события `checkout.session.completed` и `checkout.session.async_payment_succeeded`.
- Купон −20 %, код `ZODELY20`.

Проверка без Stripe (локально): `php -S 127.0.0.1:8795 router.php` — заявка, подпись webhook, отписка и cron проверены 07.12.2026.

## Даты в карте сайта и IndexNow (24.12.2026)
- `build.py --state <файл>`: генератор считает отпечаток текста каждой страницы и сравнивает с прошлой сборкой. В `sitemap-*.xml` и в `dateModified` стоит день, когда текст страницы правда изменился, дат из будущего нет. Без `--state` дата равна дню сборки.
- На сервере отпечатки лежат в `/srv/zodely/data/sitemap-state.json`. `deploy/nightly-build.sh` после переключения сайта на новую сборку сохраняет их и запускает `deploy/indexnow.py`: тот отправляет в IndexNow (Bing, Yandex и другие, Google в нём не участвует) адреса из карты сайта, которые появились или изменились. Ответ пишется в `data/build.log` строкой «IndexNow: …». Пока IndexNow ни разу не принял список, отправляется вся карта сайта; не принятое в обычный день уходит со следующей сборкой.
- Ключ IndexNow не секрет: `deploy/indexnow-key.txt` и тот же ключ на сайте в `/<ключ>.txt` (файл в `generator/static_pages/`).

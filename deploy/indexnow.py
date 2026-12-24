#!/usr/bin/env python3
"""Сообщает поисковикам IndexNow (Bing, Yandex и другие; Google в нём не участвует) о новых и изменённых страницах.

Запуск: indexnow.py <файл со списком адресов> <файл с ключом>
Список пишет генератор (build.py --state). Ключ не секрет: тот же ключ лежит на сайте в /<ключ>.txt.
Код завершения 0: принято или отправлять нечего. Код 1: не принято, nightly-build.sh оставит список и отправит его
в следующий раз. Сборку сайта это не ломает. В журнал пишется одна строка на запрос.
"""
import json
import sys
import urllib.error
import urllib.request

HOST = "zodely.com"
ENDPOINT = "https://api.indexnow.org/indexnow"
CHUNK = 10000  # предел IndexNow на один запрос


def main() -> int:
    try:
        urls = [u.strip() for u in open(sys.argv[1], encoding="utf-8") if u.strip().startswith(f"https://{HOST}/")]
        key = open(sys.argv[2], encoding="utf-8").read().strip()
    except (IndexError, OSError) as e:
        print(f"IndexNow: нет списка или ключа ({e})")
        return 1
    if not urls:
        print("IndexNow: новых и изменённых адресов нет")
        return 0
    for i in range(0, len(urls), CHUNK):
        part = urls[i:i + CHUNK]
        body = json.dumps({"host": HOST, "key": key, "keyLocation": f"https://{HOST}/{key}.txt", "urlList": part}).encode("utf-8")
        req = urllib.request.Request(ENDPOINT, data=body, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:  # сеть, DNS, таймаут
            print(f"IndexNow: не отправлено, {type(e).__name__}: {e}")
            return 1
        # 200 принято, 202 принято, ключ ещё проверяется; 403 ключ не найден на сайте; 422 адреса не этого сайта; 429 слишком часто
        print(f"IndexNow: отправлено {len(part)} адресов, ответ {code}")
        if code not in (200, 202):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Zodely — ночная сборка статичных страниц.

python3 build.py --date 2026-12-07 --out ../dist/2026-12-07_0030

Шаги:
1. проверка расчётов неба (verify_sky, если установлен skyfield-data);
2. небо на нужные дни для каждого языка;
3. тексты + автопроверки (checks.py) — при ошибке сборка останавливается;
4. страницы: корень (выбор языка), главная языка, знак сегодня/завтра, Луна сегодня;
5. sitemap-индекс + карты по языкам, robots.txt.

Переключение current → новая сборка, очистка кэша Cloudflare и IndexNow делает deploy.sh на сервере.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil

import yaml
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

import sky
import text
from signs_meta import META

ROOT = Path(__file__).parent
SITE = "https://zodely.com"
LANGS = ["es", "fr", "el", "ru"]    # порядок = порядок в переключателе; nl добавляется сюда же
START_MONTH = dt.date(2026, 12, 1)   # с какого месяца держим архив страниц месяца
CACHE = ROOT.parent / "cache"


def url(code: str, path: str) -> str:
    return f"/{code}/{path}" if path else f"/{code}/"


def month_slug(L: dict, m: dt.date) -> str:
    return f"{L['months_slug'][m.month - 1]}-{m.year}"


def page_urls(kind: str, sign: str | None = None, month: dt.date | None = None) -> dict:
    """Один и тот же тип страницы на всех языках — для hreflang."""
    out = {}
    for code in LANGS:
        L = text.lang(code)
        if kind == "home":
            out[code] = url(code, "")
        else:
            p = L["paths"][kind]
            out[code] = url(code, p.format(sign=L["signs"][sign]["slug"], month=month_slug(L, month) if month else "",
                                           date=date_slug(L, month) if month else "") if sign else p)
    return out


def events_cached(start: dt.date, days: int, tz: str) -> dict:
    """События периода с кэшем на диске: прошлые месяцы не пересчитываются каждую ночь."""
    import pickle
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"ev-{start.isoformat()}-{days}-{tz.replace('/', '_')}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    E = sky.period_events(start, days, tz)
    f.write_bytes(pickle.dumps(E))
    return E


def months_list(day: dt.date) -> list:
    """Архив месяцев от START_MONTH до текущего; с 20-го числа — и следующий месяц."""
    out, m = [], START_MONTH
    last = day.replace(day=1)
    if day.day >= 20:
        last = (last + dt.timedelta(days=32)).replace(day=1)
    while m <= last:
        out.append(m)
        m = (m + dt.timedelta(days=32)).replace(day=1)
    return out


def report_img(k: str):
    """Картинка платного отчёта (WebP 480/960 + JPG для og), если она уже есть."""
    if (ROOT / "static" / "img" / "reports" / f"{k}-960.webp").exists():
        return {"w480": f"/static/img/reports/{k}-480.webp", "w960": f"/static/img/reports/{k}-960.webp",
                "og": f"/static/img/reports/{k}.jpg"}
    return None


def sign_img(sg: str):
    """Картинка знака (WebP 1200/600 + JPG для og:image), если она уже есть."""
    if (ROOT / "static" / "img" / "signs" / f"{sg}-1200.webp").exists():
        return {"w1200": f"/static/img/signs/{sg}-1200.webp", "w600": f"/static/img/signs/{sg}-600.webp",
                "og": f"/static/img/og/{sg}.jpg"}
    return None


# ---------- лунный календарь и «Луна в знаке» ----------
_MOON = {}


def moon_lang(code: str) -> dict:
    if code not in _MOON:
        _MOON[code] = yaml.safe_load((ROOT / "moon" / f"{code}.yaml").read_text(encoding="utf-8"))
    return _MOON[code]


def moon_months(day: dt.date) -> list:
    """Календари: от START_MONTH до текущего месяца + 2 вперёд."""
    out, m = [], START_MONTH
    last = day.replace(day=1)
    for _ in range(2):
        last = (last + dt.timedelta(days=32)).replace(day=1)
    while m <= last:
        out.append(m)
        m = (m + dt.timedelta(days=32)).replace(day=1)
    return out


def moon_cal_urls(m: dt.date) -> dict:
    return {c: url(c, moon_lang(c)["paths"]["calendar"].format(month=month_slug(text.lang(c), m))) for c in LANGS}


def moon_sign_urls(sg: str) -> dict:
    return {c: url(c, moon_lang(c)["paths"]["sign"].format(slug=moon_lang(c)["slugs"][sg])) for c in LANGS}


_MOON_SKY = {}


def moon_month_sky(m: dt.date, tz: str) -> dict:
    """Луна по дням месяца (местное время): знак на 00:00, входы в знаки, фаза и освещённость в полдень, главные фазы."""
    key = (m, tz)
    if key in _MOON_SKY:
        return _MOON_SKY[key]
    import astronomy as A
    from zoneinfo import ZoneInfo
    z = ZoneInfo(tz)
    n = month_days(m)
    start = dt.datetime(m.year, m.month, 1, tzinfo=z)
    end = start + dt.timedelta(days=n)
    changes = [(t.astimezone(z), sg) for t, sg in sky.sign_changes("moon", start, end)]
    luns = [(t.astimezone(z), k, sg) for t, k, sg in sky.lunations(start, end)]
    days = []
    for i in range(n):
        d0 = start + dt.timedelta(days=i)
        noon = d0 + dt.timedelta(hours=12)
        t = sky._t(noon)
        days.append({"date": d0.date(), "sign": sky.sign_of(sky.longitude("moon", d0)),
                     "angle": A.MoonPhase(t), "illum": round(A.Illumination(A.Body.Moon, t).phase_fraction * 100),
                     "ingress": [(tt, sg) for tt, sg in changes if tt.date() == d0.date()],
                     "lunation": next((k for tt, k, _ in luns if tt.date() == d0.date()), None)})
    _MOON_SKY[key] = {"days": days, "lunations": luns}
    return _MOON_SKY[key]


# ---------- Таро: карта дня и 22 Старших аркана ----------
TAROT_ON = True    # включено 08.12.2026 (22 карты готовы)
TAROT_KEYS = ["fool", "magician", "high-priestess", "empress", "emperor", "hierophant", "lovers", "chariot",
              "strength", "hermit", "wheel", "justice", "hanged-man", "death", "temperance", "devil", "tower",
              "star", "moon", "sun", "judgement", "world"]
_TAROT = {}


def tarot_lang(code: str) -> dict:
    if code not in _TAROT:
        _TAROT[code] = yaml.safe_load((ROOT / "tarot" / f"{code}.yaml").read_text(encoding="utf-8"))
    return _TAROT[code]


def tarot_of_day(d: dt.date) -> str:
    """Карта дня: перестановка 22 карт на каждый 22-дневный цикл, без повторов внутри цикла, одна на все языки."""
    import random
    n = d.toordinal()
    cyc, pos = divmod(n, len(TAROT_KEYS))
    order = TAROT_KEYS[:]
    random.Random(f"zodely-tarot-{cyc}").shuffle(order)
    return order[pos]


def tarot_img(key: str):
    i = TAROT_KEYS.index(key)
    base = f"/static/img/tarot/{i:02d}-{key}"
    if (ROOT / "static" / "img" / "tarot" / f"{i:02d}-{key}-480.webp").exists():
        return {"w240": base + "-240.webp", "w480": base + "-480.webp", "og": base + ".jpg"}
    return None


def tarot_card_urls(key: str) -> dict:
    return {c: url(c, tarot_lang(c)["paths"]["card"].format(slug=tarot_lang(c)["cards"][key]["slug"])) for c in LANGS}


def tarot_page_urls(kind: str) -> dict:
    return {c: url(c, tarot_lang(c)["paths"][kind]) for c in LANGS}


def tarot_card(code: str, key: str) -> dict:
    c = dict(tarot_lang(code)["cards"][key])
    c["key"] = key
    c["url"] = tarot_card_urls(key)[code]
    c["img"] = tarot_img(key)
    return c


# ---------- гороскоп на год ----------
YEAR = 2027
_YEAR = {}
_YEAR_SKY = {}


def year_lang(code: str) -> dict:
    if code not in _YEAR:
        _YEAR[code] = yaml.safe_load((ROOT / "year" / f"{code}.yaml").read_text(encoding="utf-8"))
    return _YEAR[code]


def year_urls(sg: str, y: int = YEAR) -> dict:
    return {c: url(c, text.lang(c)["paths"]["sign_month"].format(sign=text.lang(c)["signs"][sg]["slug"], month=str(y)))
            for c in LANGS}


def year_sky(y: int, tz: str) -> dict:
    """События года в местном времени: входы в знаки, станции, затмения, середины месяцев."""
    key = (y, tz)
    if key in _YEAR_SKY:
        return _YEAR_SKY[key]
    import astronomy as A
    from zoneinfo import ZoneInfo
    z = ZoneInfo(tz)
    s = dt.datetime(y, 1, 1, tzinfo=z)
    e = dt.datetime(y + 1, 1, 1, tzinfo=z)
    loc = lambda t: t.astimezone(z)
    ing = {b: [(loc(t), sg) for t, sg in sky.sign_changes(b, s, e, step_h=6)] for b in ("sun", "venus", "mars", "mercury", "jupiter", "saturn")}
    st = {b: [(loc(t), k) for t, k in sky.station_changes(b, s, e)] for b in ("mercury", "mars", "jupiter", "saturn")}
    ecl = []
    t0 = sky._t(s)
    le = A.SearchLunarEclipse(t0)
    while True:
        t = le.peak.Utc().replace(tzinfo=dt.timezone.utc)
        if t >= e:
            break
        ecl.append((loc(t), "lunar", str(le.kind).split(".")[-1].lower(), sky.sign_of(sky.longitude("moon", t))))
        le = A.NextLunarEclipse(le.peak)
    se = A.SearchGlobalSolarEclipse(t0)
    while True:
        t = se.peak.Utc().replace(tzinfo=dt.timezone.utc)
        if t >= e:
            break
        ecl.append((loc(t), "solar", str(se.kind).split(".")[-1].lower(), sky.sign_of(sky.longitude("sun", t))))
        se = A.NextGlobalSolarEclipse(se.peak)
    mid = {m: {b: sky.sign_of(sky.longitude(b, dt.datetime(y, m, 15, 12, tzinfo=z))) for b in ("sun", "venus", "mars")}
           for m in range(1, 13)}
    start_signs = {b: sky.sign_of(sky.longitude(b, s)) for b in ("jupiter", "saturn", "mars", "mercury")}
    _YEAR_SKY[key] = {"ing": ing, "st": st, "ecl": sorted(ecl), "mid": mid, "start": start_signs, "z": z}
    return _YEAR_SKY[key]


# ---------- календарь 2027: Меркурий, затмения, луны ----------
_CAL = {}


def cal_lang(code: str) -> dict:
    if code not in _CAL:
        _CAL[code] = yaml.safe_load((ROOT / "cal2027" / f"{code}.yaml").read_text(encoding="utf-8"))
    return _CAL[code]


def cal_urls(kind: str) -> dict:
    return {c: url(c, cal_lang(c)["paths"][kind]) for c in LANGS}


def lunations_range(s, e):
    out, t = [], s
    while t < e:
        t2 = min(t + dt.timedelta(days=80), e)
        out += sky.lunations(t, t2)
        t = t2
    return out


def mercury_shadow(t_retro, t_direct):
    """Тень: до ретро — когда Меркурий впервые доходит до долготы будущей прямой станции; после — когда возвращается к долготе ретро-станции."""
    l_retro = sky.longitude("mercury", t_retro)
    l_direct = sky.longitude("mercury", t_direct)
    d = lambda a, b: (a - b + 180) % 360 - 180
    t = t_retro
    while d(sky.longitude("mercury", t), l_direct) > 0:
        t -= dt.timedelta(hours=12)
    pre = t
    t = t_direct
    while d(sky.longitude("mercury", t), l_retro) < 0:
        t += dt.timedelta(hours=12)
    return pre, t


# ---------- совместимость знаков ----------
_COMPAT = {}
REL = {0: "same", 1: "semisextile", 2: "sextile", 3: "square", 4: "trine", 5: "quincunx", 6: "opposition"}
REL_SCORE = {"same": 78, "semisextile": 62, "sextile": 84, "square": 58, "trine": 90, "quincunx": 52, "opposition": 72}
ELEM = {"aries": "fire", "leo": "fire", "sagittarius": "fire", "taurus": "earth", "virgo": "earth", "capricorn": "earth",
        "gemini": "air", "libra": "air", "aquarius": "air", "cancer": "water", "scorpio": "water", "pisces": "water"}


def compat_lang(code: str) -> dict:
    if code not in _COMPAT:
        _COMPAT[code] = yaml.safe_load((ROOT / "compat" / f"{code}.yaml").read_text(encoding="utf-8"))
    return _COMPAT[code]


def compat_pair(a: str, b: str):
    ia, ib = sky.SIGNS.index(a), sky.SIGNS.index(b)
    return (a, b) if ia <= ib else (b, a)


def compat_urls(a: str, b: str) -> dict:
    a, b = compat_pair(a, b)
    return {c: url(c, compat_lang(c)["paths"]["pair"].format(a=text.lang(c)["signs"][a]["slug"], b=text.lang(c)["signs"][b]["slug"])) for c in LANGS}


def compat_score(a: str, b: str) -> int:
    import zlib
    a, b = compat_pair(a, b)
    d = (sky.SIGNS.index(b) - sky.SIGNS.index(a)) % 12
    rel = REL[min(d, 12 - d)]
    return REL_SCORE[rel] + zlib.crc32(f"{a}-{b}".encode()) % 7 - 3


def date_slug(L: dict, d: dt.date) -> str:
    months = L.get("months_gen_slug", L["months_slug"])
    return f"{d.day}-{months[d.month - 1]}-{d.year}"


DATE_BEFORE, DATE_AFTER, DATE_REDIRECT = 13, 7, 14   # страницы с датой: D−13 … D+7; старше 14 дней — 301 на месяц


def month_days(m: dt.date) -> int:
    return ((m + dt.timedelta(days=32)).replace(day=1) - m).days


def sky_rows(code: str, sign: str | None, S: dict) -> list:
    L = text.lang(code)
    rows = []
    for b in sky.BODIES:
        d = S["bodies"][b]
        rows.append({
            "name": L["bodies"][b],
            "sign": L["signs"][d["sign"]]["name"],
            "deg": int(d["deg"]),
            "retro": d["retro"],
            "house": sky.solar_house(d["sign"], sign) if sign else None,
        })
    return rows


def moon_path(illum: float, waxing: bool, r: float = 38, c: float = 44) -> str:
    """SVG-контур освещённой части Луны (справа — растущая, слева — убывающая)."""
    k = max(0.0, min(1.0, illum / 100))
    rx = round(r * abs(1 - 2 * k), 2)
    top, bot = f"{c},{c - r}", f"{c},{c + r}"
    if waxing:
        return f"M{top}A{r},{r} 0 0 1 {bot}A{rx},{r} 0 0 {1 if k > 0.5 else 0} {top}Z"
    return f"M{top}A{r},{r} 0 0 0 {bot}A{rx},{r} 0 0 {0 if k > 0.5 else 1} {top}Z"


def sky_summary(code: str, S: dict) -> dict:
    L = text.lang(code)
    ui = L["ui"]
    m = S["moon"]
    ing = [(text.hhmm(t, code), L["signs"][s]["name"]) for t, s in m["ingress"]]
    phase_key = text.phase_for_text(m)
    nxt_kind = "next_new" if m["next_new"] <= m["next_full"] else "next_full"
    nt = m[nxt_kind]
    return {
        "moon_sign": L["signs"][m["sign_at_start"]]["name"],
        "moon_in": L["signs"][m["sign_at_start"]]["in"],
        "ingress": ing,
        "phase": L["phases"][phase_key],
        "illum": m["illumination"],
        "moon_path": moon_path(m["illumination"], m["waxing"]),
        "retro": [L["bodies"][b] for b in S["retrograde"]],
        "sun_sign": L["signs"][S["bodies"]["sun"]["sign"]]["name"],
        "next_label": ui[nxt_kind],
        "next_value": f"{ui['weekdays_short'][nt.weekday()]} {nt.day}/{nt.month}, {text.hhmm(nt, code)}",
        "near": ((L["phases"]["new"], f"{ui['weekdays_short'][nt.weekday()]} {nt.day}/{nt.month}, {text.hhmm(nt, code)}")
                 if nxt_kind == "next_new" and m["illumination"] <= 3 else
                 (L["phases"]["full"], f"{ui['weekdays_short'][nt.weekday()]} {nt.day}/{nt.month}, {text.hhmm(nt, code)}")
                 if nxt_kind == "next_full" and m["illumination"] >= 97 else None),
    }


_FP_LD = re.compile(r'<script type="application/ld\+json">.*?</script>', re.S)
# версии css/js и «не позже сегодняшнего дня» в поле даты рождения: меняются сами, текст страницы тот же
_FP_VER = re.compile(r'\?v=[0-9a-f]{8}| max="\d{4}-\d{2}-\d{2}"')


def jsonld(*objs) -> str:
    return json.dumps(list(objs) if len(objs) > 1 else objs[0], ensure_ascii=False)


SVC_PRICES = yaml.safe_load((ROOT / "services" / "prices.yaml").read_text(encoding="utf-8"))


def svc_lang(code: str) -> dict:
    return yaml.safe_load((ROOT / "services" / f"{code}.yaml").read_text(encoding="utf-8"))


def svc_urls(key: str) -> dict:
    """key: hub | thanks | или ключ услуги из services/prices.yaml"""
    res = {}
    for c in LANGS:
        V = svc_lang(c)
        res[c] = url(c, V[key]["slug"] if key in ("hub", "thanks") else V["products"][key]["slug"])
    return res


def build(day: dt.date, out: Path, verify: bool = True, state_path: Path | None = None) -> int:
    if verify:
        try:
            import verify_sky
            if verify_sky.main(30) != 0:
                print("Сборка остановлена: расчёт неба не прошёл проверку.")
                return 1
        except ImportError:
            print("verify_sky пропущен: нет skyfield / skyfield-data")

    import checks
    bad = 0
    for code in LANGS:
        errs, _ = checks.check(code, day - dt.timedelta(days=1), 3)
        e2, _ = checks.check_period(code, day - dt.timedelta(days=day.weekday()), "week", 1)
        errs += e2
        for e in errs:
            print("ОШИБКА", code, e)
        bad += len(errs)
    if bad:
        print("Сборка остановлена: автопроверка текстов.")
        return 1

    env = Environment(loader=FileSystemLoader(ROOT / "templates"),
                      autoescape=select_autoescape(["html"]), trim_blocks=True, lstrip_blocks=True)
    import hashlib
    env.globals["css_v"] = {n: hashlib.md5((ROOT / "static" / n).read_bytes()).hexdigest()[:8] for n in ("site.css", "fonts.css", "site.js")}
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    now_iso = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    sitemap = {code: [] for code in LANGS}
    sitemap_dates = {code: [] for code in LANGS}
    redirects = []

    # Настоящая дата изменения страницы. Отпечаток считается по тексту страницы без служебных блоков
    # (JSON-LD с временем сборки, версии css/js). Отпечаток не изменился с прошлой сборки — дата прежняя.
    # Прошлые отпечатки лежат в файле --state; без него (первая сборка, проверка на компьютере) дата = день сборки.
    old_state = {}
    if state_path and Path(state_path).exists():
        try:
            old_state = json.loads(Path(state_path).read_text(encoding="utf-8"))
        except Exception as e:
            print(f"sitemap-state не прочитан ({e}), даты считаются заново")
    page_state = {}
    today = day.isoformat()

    def write(path: str, html: str):
        fp = hashlib.md5(_FP_VER.sub("", _FP_LD.sub("", html)).encode("utf-8")).hexdigest()
        prev = old_state.get(path)
        mod = min(prev[1], today) if prev and prev[0] == fp else today
        page_state[path] = [fp, mod]
        if mod != today:
            html = html.replace(f'"dateModified": "{now_iso}"', f'"dateModified": "{mod}T00:00:00+00:00"')
        f = out / path.lstrip("/") / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8")

    def lastmod(u: str) -> str:
        return page_state[u][1] if u in page_state else today

    org = {"@type": "Organization", "name": "Zodely", "url": SITE + "/"}

    for code in LANGS:
        L = text.lang(code)
        ui = L["ui"]
        days = {day + dt.timedelta(days=i): sky.sky_for_day(day + dt.timedelta(days=i), L["tz"])
                for i in range(-DATE_BEFORE - 1, DATE_AFTER + 2)}
        S = days[day]
        summary = sky_summary(code, S)
        signs_nav = [{"key": s, "name": L["signs"][s]["name"], "dates": L["signs"][s]["dates"],
                      "color": META[s][0], "tint": META[s][1], "icon": META[s][2], "img": sign_img(s),
                      "today": url(code, L["paths"]["sign_today"].format(sign=L["signs"][s]["slug"]))}
                     for s in sky.SIGNS]
        PROMO = {"es": "luna-clara", "el": "selene", "fr": "azur", "ru": "selene"}[code]
        promo_img = f"/static/img/promo/{PROMO}.webp" if (ROOT / "static" / "img" / "promo" / f"{PROMO}.webp").exists() else None
        LG = yaml.safe_load((ROOT / "legal" / f"{code}.yaml").read_text(encoding="utf-8"))
        legal_links = [(pg["title"], url(code, LG["base"] + pg["slug"] + "/")) for pg in LG["pages"].values()]
        common = dict(L=L, ui=ui, code=code, legal_links=legal_links, langs=LANGS, site=SITE, summary=summary,
                      signs_nav=signs_nav, date_long=text.format_date(L, day), now=now_iso,
                      home_url=url(code, ""), meta=META, moon_url=url(code, L["paths"]["moon_today"]),
                      tarot=L["tarot_site"], maxweb=L["maxweb_url"], promo_img=promo_img)
        V = svc_lang(code)
        hours = SVC_PRICES["deadline_hours"]
        hub_url = url(code, V["hub"]["slug"])
        common["cta_general"] = {"text": V["hub"]["cta_text"], "btn": V["hub"]["cta_btn"], "url": hub_url}
        _OFF = {"es": ("Tu informe personal, hecho a mano", "Listo en {h} horas · PDF por email", "Informes"),
                "fr": ("Votre rapport personnel, préparé à la main", "Prêt en {h} heures · PDF par e-mail", "Rapports"),
                "el": ("Η προσωπική σου αναφορά, φτιαγμένη στο χέρι", "Έτοιμη σε {h} ώρες · PDF στο email", "Αναφορές"),
                "ru": ("Твой личный отчёт, написанный вручную", "Готов за {h} ч · PDF на почту", "Отчёты")}[code]
        common["svc_offer"] = {"h": _OFF[0], "sub": _OFF[1].format(h=hours), "url": hub_url,
                               "cards": [{"key": k, "name": V["products"][k]["name"], "short": V["products"][k]["short"],
                                          "price": SVC_PRICES["products"][k]["price"], "url": url(code, V["products"][k]["slug"]), "img": report_img(k)}
                                         for k in SVC_PRICES.get("offer", SVC_PRICES["order"])]}
        common["svc_nav"] = (_OFF[2], hub_url)
        common["hero"] = {"es": {"kick": "Astrología con el cielo real", "lead": "Amor, trabajo y bienestar para los 12 signos, calculados cada día con la posición real de los planetas y la Luna.", "b1": "Elige tu signo", "b2": "Informe personal"},
                          "fr": {"kick": "L’astrologie avec le vrai ciel", "lead": "Amour, travail et bien-être pour les 12 signes, calculés chaque jour avec la position réelle des planètes et de la Lune.", "b1": "Choisir mon signe", "b2": "Rapport personnel"},
                          "el": {"kick": "Αστρολογία με τον πραγματικό ουρανό", "lead": "Έρωτας, εργασία και ευεξία για τα 12 ζώδια, υπολογισμένα κάθε μέρα με τις πραγματικές θέσεις των πλανητών και της Σελήνης.", "b1": "Διάλεξε το ζώδιό σου", "b2": "Προσωπική αναφορά"},
                          "ru": {"kick": "Астрология по реальному небу", "lead": "Любовь, работа и самочувствие для всех 12 знаков, рассчитанные каждый день по реальному положению планет и Луны.", "b1": "Выбрать свой знак", "b2": "Личный отчёт"}}[code]
        common["hero_img"] = (ROOT / "static" / "img" / "hero" / "hero-1600.webp").exists()
        cta_month = {"text": V["hub"]["cta_month"].format(price=SVC_PRICES["products"]["month"]["price"], hours=hours),
                     "btn": V["hub"]["cta_month_btn"], "url": url(code, V["products"]["month"]["slug"])}

        cur_month = day.replace(day=1)

        def tabs_for(sg, kind, month=None):
            slug = L["signs"][sg]["slug"]
            return [(ui["today"], url(code, L["paths"]["sign_today"].format(sign=slug)), kind == "sign_today"),
                    (ui["tomorrow"], url(code, L["paths"]["sign_tomorrow"].format(sign=slug)), kind == "sign_tomorrow"),
                    (ui["week"], url(code, L["paths"]["sign_week"].format(sign=slug)), kind == "sign_week"),
                    (ui["month"], url(code, L["paths"]["sign_month"].format(sign=slug, month=month_slug(L, cur_month))),
                     kind == "sign_month" and month == cur_month),
                    (str(YEAR), year_urls(sg)[code], kind == "sign_year")]

        TA = tarot_lang(code)
        TU = TA["ui"]
        tday_key = tarot_of_day(day)
        common["TU"] = TU
        common["tday"] = {"card": tarot_card(code, tday_key), "day_url": tarot_page_urls("day")[code]} if TAROT_ON else None
        # блок «Есть вопрос? Таро»: три красивые карты + текст, ведёт на таро-сайт Максима
        _TQ = {"es": ("¿Tienes una pregunta? Pregúntale al tarot",
                      "Una lectura hecha a mano por una persona, no por una máquina: amor, trabajo o una decisión difícil. Escribe tu pregunta y recibe tu lectura por escrito.",
                      "o saca gratis la carta del día"),
               "fr": ("Une question ? Demandez au tarot",
                      "Un tirage fait à la main par une vraie personne, pas par une machine : amour, travail ou décision difficile. Posez votre question et recevez votre lecture par écrit.",
                      "ou tirez gratuitement la carte du jour"),
               "el": ("Έχεις μια ερώτηση; Ρώτα την Ταρώ",
                      "Ανάγνωση φτιαγμένη με το χέρι από άνθρωπο, όχι από μηχανή: αγάπη, εργασία ή μια δύσκολη απόφαση. Γράψε την ερώτησή σου και λάβε την ανάγνωση γραπτώς.",
                      "ή τράβηξε δωρεάν την κάρτα της ημέρας"),
               "ru": ("Есть вопрос? Спроси у таро", "Расклад, сделанный вручную живым человеком, а не машиной: любовь, работа или трудное решение. Задай свой вопрос и получи ответ письменно.", "или бесплатно вытяни карту дня")}[code]
        _tqi = [tarot_img(k) for k in ("lovers", "star", "wheel")]
        common["tq"] = {"h": _TQ[0], "p": _TQ[1], "free": _TQ[2], "cards": [{"s": i["w240"], "l": i["w480"]} for i in _tqi if i]} if TAROT_ON else None
        _ex = {"es": ("Más en Zodely", "Calendario lunar"), "fr": ("Aussi sur Zodely", "Calendrier lunaire"), "el": ("Επίσης στο Zodely", "Σεληνιακό ημερολόγιο"), "ru": ("Ещё на Zodely", "Лунный календарь")}[code]
        common["explore"] = (_ex[0], [(compat_lang(code)["ui"]["hub_h1"], url(code, compat_lang(code)["paths"]["hub"])),
                                      (cal_lang(code)["ui"]["hub_h1"], cal_urls("hub")[code]),
                                      (tarot_lang(code)["ui"]["hub_h1"], tarot_page_urls("hub")[code]),
                                      (_ex[1], moon_cal_urls(day.replace(day=1))[code])])
        common["year_nav"] = (year_lang(code)["ui"]["home_h"], [(L["signs"][s2]["name"], year_urls(s2)[code]) for s2 in sky.SIGNS])

        # главная языка: данные для личного приветствия (знак, который человек уже открывал)
        _MU = {"es": ("Tu signo", "{n}, tu día hoy", "Leer mi horóscopo"), "fr": ("Votre signe", "{n}, votre journée", "Lire mon horoscope"),
               "el": ("Το ζώδιό σου", "{n}, η μέρα σου σήμερα", "Διάβασε την πρόβλεψή σου"), "ru": ("Твой знак", "{n}, твой день", "Читать мой гороскоп")}[code]
        common["mine_ui"] = {"btn": _MU[2]}
        _mine = {}
        for s2 in sky.SIGNS:
            _t = re.sub(r"<[^>]+>", "", text.day_text(code, s2, days[day])["paragraphs"].get("intro", ""))
            _cut = re.search(r"^(.{60,240}?[.!;])\s", _t + " ")
            _mine[s2] = {"k": _MU[0], "h": _MU[1].format(n=L["signs"][s2]["name"]), "t": (_cut.group(1) if _cut else _t[:200]),
                         "u": url(code, L["paths"]["sign_today"].format(sign=L["signs"][s2]["slug"])),
                         "img": (sign_img(s2) or {}).get("w600")}
        common["mine_json"] = json.dumps(_mine, ensure_ascii=False).replace("</", "<\\/")
        alt = page_urls("home")
        crumbs = {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + alt[code]}]}
        write(alt[code], env.get_template("home.html").render(
            **common, alt=alt, canonical=SITE + alt[code],
            title=ui["home_title"], description=ui["home_intro"],
            ld=jsonld({"@context": "https://schema.org", "@type": "WebSite", "name": "Zodely", "url": SITE + "/",
                       "inLanguage": L["locale"], "publisher": org}, crumbs)))
        sitemap[code].append((alt[code], day))

        # знак: сегодня / завтра / страницы с датой
        def dated_url(sg, d):
            return url(code, L["paths"]["sign_date"].format(sign=L["signs"][sg]["slug"], date=date_slug(L, d)))

        day_pages = [("sign_today", day), ("sign_tomorrow", day + dt.timedelta(days=1))]
        day_pages += [("sign_date", day + dt.timedelta(days=i)) for i in range(-DATE_BEFORE, DATE_AFTER + 1)
                      if day + dt.timedelta(days=i) >= START_MONTH]
        for kind, d in day_pages:
            for sg in sky.SIGNS:
                alt = page_urls(kind, sg, d if kind == "sign_date" else None)
                name = L["signs"][sg]["name"]
                acc = L["signs"][sg].get("acc", name)
                tkey = {"sign_today": "title_today", "sign_tomorrow": "title_tomorrow", "sign_date": "title_date"}[kind]
                mkey = "meta_date" if kind == "sign_date" else "meta_today"
                fmt = lambda bd: dict(sign=name, sign_acc=acc, date=text.format_date(L, bd, long=False),
                                      date_long=text.format_date(L, bd))
                blocks = []
                show = [d - dt.timedelta(days=1), d] if (kind == "sign_today" and L["prev_day_for_visitors"]) else [d]
                for bd in show:
                    T = text.day_text(code, sg, days[bd])
                    blocks.append({"date": bd.isoformat(), "default": bd == d, "sky": sky_summary(code, days[bd]),
                                   "date_long": text.format_date(L, bd),
                                   "h1": text.fix(code, ui[tkey].format(**fmt(bd))),
                                   "p": T["paragraphs"], "facts": T["facts"]})
                title = text.fix(code, ui[tkey].format(**fmt(d)))
                desc = text.fix(code, ui[mkey].format(moon_in=sky_summary(code, days[d])["moon_in"], **fmt(d)))
                crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                    {"@type": "ListItem", "position": 2, "name": name, "item": SITE + alt[code]}]}
                article = {"@type": "Article", "headline": title, "inLanguage": L["locale"],
                           "datePublished": f"{d.isoformat()}T00:00:00", "dateModified": now_iso,
                           "author": org, "publisher": org,
                           "mainEntityOfPage": SITE + alt[code]}
                lo, hi = max(day - dt.timedelta(days=DATE_BEFORE), START_MONTH), day + dt.timedelta(days=DATE_AFTER)
                prev_d, next_d = d - dt.timedelta(days=1), d + dt.timedelta(days=1)
                daynav = {"prev": dated_url(sg, prev_d) if lo <= prev_d <= hi else None,
                          "next": dated_url(sg, next_d) if lo <= next_d <= hi else None,
                          "prev_label": text.format_date(L, prev_d, long=False),
                          "next_label": text.format_date(L, next_d, long=False)}
                write(alt[code], env.get_template("sign_day.html").render(
                    **common, alt=alt, canonical=SITE + alt[code], title=title, description=desc,
                    sign=sg, sign_name=name, sign_dates=L["signs"][sg]["dates"], kind=kind,
                    blocks=blocks, rows=sky_rows(code, sg, days[d]), daynav=daynav,
                    img=sign_img(sg), og_image=(sign_img(sg) or {}).get("og"), og_type="article",
                    tabs=tabs_for(sg, kind),
                    ld=jsonld({"@context": "https://schema.org", "@graph": [article, crumbs]})))
                if kind == "sign_date":
                    if day - dt.timedelta(days=1) <= d <= day + dt.timedelta(days=DATE_AFTER):
                        sitemap_dates[code].append((alt[code], d))
                else:
                    sitemap[code].append((alt[code], day))

        # 301: страницы с датой старше 14 дней → страница месяца
        rd = START_MONTH
        while rd <= day - dt.timedelta(days=DATE_REDIRECT):
            for sg in sky.SIGNS:
                murl = url(code, L["paths"]["sign_month"].format(sign=L["signs"][sg]["slug"], month=month_slug(L, rd.replace(day=1))))
                redirects.append(f"redir {dated_url(sg, rd)} {murl} 301")
            rd += dt.timedelta(days=1)

        # юридические страницы (noindex, свои тексты на каждом языке)
        BIZ = yaml.safe_load((ROOT / "legal" / "business.yaml").read_text(encoding="utf-8"))
        biz = {"owner": BIZ["owner"], "trade_name": BIZ["trade_name"], "email": BIZ["email"], "afm": BIZ["afm"],
               "phone": BIZ["phone"], "gemi": BIZ["gemi"], "host": BIZ["host"],
               "form": BIZ.get("form_" + code) or ("Индивидуальный предприниматель (ατομική επιχείρηση)" if code == "ru" else BIZ["form_el"]),
               "address": BIZ.get("address_" + code) or (BIZ["address_fr"].replace("Athènes, Grèce", "Афины, Греция") if code == "ru" and BIZ.get("address_fr") else BIZ["address"])}
        upd = {"es": "Última actualización: {d}", "fr": "Dernière mise à jour : {d}", "el": "Τελευταία ενημέρωση: {d}", "ru": "Последнее обновление: {d}"}[code]
        for key, pg in LG["pages"].items():
            alt = {}
            for c2 in LANGS:
                L2 = yaml.safe_load((ROOT / "legal" / f"{c2}.yaml").read_text(encoding="utf-8"))
                alt[c2] = url(c2, L2["base"] + L2["pages"][key]["slug"] + "/")
            pg2 = {"title": pg["title"], "sections": [{"h": sec["h"], "p": [x.format(**biz) for x in sec["p"]]} for sec in pg["sections"]]}
            write(alt[code], env.get_template("legal.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=pg["title"] + " | Zodely",
                description=pg["title"] + " — Zodely", page=pg2, robots="noindex, follow",
                updated=upd.format(d=text.format_date(L, dt.date.fromisoformat(str(BIZ["updated"])), long=False)),
                ld=jsonld({"@context": "https://schema.org", "@type": "WebPage", "name": pg["title"], "inLanguage": L["locale"]})))

        # платные услуги: раздел, 4 страницы, «спасибо»
        terms_url = legal_links[0][1]
        privacy_url = legal_links[1][1]
        cards = []
        for k in SVC_PRICES["order"]:
            Pk = V["products"][k]
            cards.append({"key": k, "name": Pk["name"], "short": Pk["short"],
                          "price": SVC_PRICES["products"][k]["price"], "url": url(code, Pk["slug"]), "img": report_img(k)})
        steps = [s.format(hours=hours) for s in V["labels"]["steps"]]
        alt = svc_urls("hub")
        crumbs1 = {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")}
        crumbs2 = {"@type": "ListItem", "position": 2, "name": V["hub"]["h1"], "item": SITE + alt[code]}
        write(alt[code], env.get_template("services_hub.html").render(
            **common, alt=alt, canonical=SITE + alt[code], title=V["hub"]["title"],
            description=V["hub"]["meta"].format(hours=hours), H=V["hub"], Lb=V["labels"],
            intro=V["hub"]["intro"].format(hours=hours), cards=cards, steps=steps, kind="services",
            ld=jsonld({"@context": "https://schema.org", "@graph": [
                {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": SITE + c["url"],
                                                          "name": c["name"]} for i, c in enumerate(cards)]},
                {"@type": "BreadcrumbList", "itemListElement": [crumbs1, crumbs2]}]})))
        sitemap[code].append((alt[code], day))
        m0 = day.replace(day=1)
        m1 = (m0 + dt.timedelta(days=32)).replace(day=1)
        month_opts = [(m.strftime("%Y-%m"), f"{L['months'][m.month - 1]} {m.year} ({lbl})")
                      for m, lbl in ((m0, V["form"]["this_month"]), (m1, V["form"]["next_month"]))]
        for k in SVC_PRICES["order"]:
            Pk = V["products"][k]
            price = SVC_PRICES["products"][k]["price"]
            alt = svc_urls(k)
            fmt = dict(price=price, hours=hours)
            offer = {"@type": "Service", "name": Pk["name"], "description": Pk["short"], "inLanguage": L["locale"],
                     "provider": org, "areaServed": "EU",
                     "offers": {"@type": "Offer", "price": f"{price}.00", "priceCurrency": "EUR",
                                "availability": "https://schema.org/InStock", "url": SITE + alt[code]}}
            faq = {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": f["q"],
                   "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in Pk["faq"]]}
            crumbs3 = {"@type": "ListItem", "position": 3, "name": Pk["name"], "item": SITE + alt[code]}
            write(alt[code], env.get_template("service.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=Pk["title"],
                description=Pk["meta"].format(**fmt), H=V["hub"], P=Pk, Lb=V["labels"], F=V["form"], key=k,
                rimg=report_img(k), og_image=(report_img(k) or {}).get("og"),
                price=price, steps=steps, hub_url=url(code, V["hub"]["slug"]), month_opts=month_opts,
                today_iso=day.isoformat(), kind="service-" + k,
                consent=V["form"]["consent"].format(terms=terms_url),
                privacy=V["form"]["privacy"].format(privacy=privacy_url),
                others=[c for c in cards if c["key"] != k],
                robots="noindex, follow" if k in SVC_PRICES.get("noindex", []) else None,
                ld=jsonld({"@context": "https://schema.org", "@graph": [offer, faq,
                    {"@type": "BreadcrumbList", "itemListElement": [crumbs1, crumbs2, crumbs3]}]})))
            if k not in SVC_PRICES.get("noindex", []):
                sitemap[code].append((alt[code], day))
        alt = svc_urls("thanks")
        write(alt[code], env.get_template("thanks.html").render(
            **common, alt=alt, canonical=SITE + alt[code], title=V["thanks"]["title"], description=V["thanks"]["h1"],
            T=V["thanks"], paras=[x.format(hours=hours) for x in V["thanks"]["p"]], robots="noindex, nofollow",
            ld=jsonld({"@context": "https://schema.org", "@type": "WebPage", "name": V["thanks"]["title"]})))

        # Луна сегодня
        B = text.bank(code)
        alt = page_urls("moon_today")
        m = S["moon"]
        moon_sign = m["sign_at_start"]
        moon_text = [B["moon_sign_desc"][moon_sign]]
        for t, s2 in m["ingress"]:
            moon_text.append(text.cap(ui["moon_changes"].format(time=text.hhmm(t, code), sign_in=L["signs"][s2]["in"]))
                             + ". " + B["moon_sign_desc"][s2])
        moon_text.append(text.pick(B["phase"][text.phase_for_text(m)], day, "phase", "moonpage"))
        asp = []
        for a in S["moon_aspects"]:
            forms = text.body_forms(L, a["body"])
            verb = B["aspect_verb"][a["aspect"]].format(**forms)
            tone = text.pick(B["aspect_tone"][a["aspect"]], day, "mtone", a["body"]).format(domain=B["domain"][a["body"]])
            asp.append((text.hhmm(a["time"], code), text.cap(verb) + ". " + tone))
        lun = []
        for lu in sky.lunations(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc), 
                                dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) + dt.timedelta(days=30)):
            from zoneinfo import ZoneInfo
            tt = lu[0].astimezone(ZoneInfo(L["tz"]))
            lun.append((text.short_date(L, tt) + ", " + text.hhmm(tt, code), L["phases"][lu[1]] + " " + L["signs"][lu[2]]["in"]))
        title = text.fix(code, ui["title_moon"].format(date=text.format_date(L, day, long=False), date_long=text.format_date(L, day)))
        desc = text.fix(code, ui["meta_moon"].format(date=text.format_date(L, day, long=False)))
        crumbs = {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
            {"@type": "ListItem", "position": 2, "name": ui["h_moon"], "item": SITE + alt[code]}]}
        write(alt[code], env.get_template("moon.html").render(
            **common, alt=alt, canonical=SITE + alt[code], title=title, description=desc,
            moon_text=[text.fix(code, x) for x in moon_text], aspects=asp, lunations=lun, B=B, kind="moon",
            moon_cal=(moon_lang(code)["ui"]["calendar_link"], moon_cal_urls(day.replace(day=1))[code]),
            moon_sign_link=(text.fix(code, moon_lang(code)["ui"]["sign_h1"].format(sign=L["signs"][moon_sign]["name"], sign_in=L["signs"][moon_sign]["in"])), moon_sign_urls(moon_sign)[code]),
            ld=jsonld({"@context": "https://schema.org", "@graph": [
                {"@type": "Article", "headline": title, "inLanguage": L["locale"], "datePublished": f"{day.isoformat()}T00:00:00",
                 "dateModified": now_iso, "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
        sitemap[code].append((alt[code], day))

        # гороскоп на год
        Y = year_lang(code)
        YU = Y["ui"]
        YS = year_sky(YEAR, L["tz"])
        B = text.bank(code)
        mlist = months_list(day)
        for sg in sky.SIGNS:
            alt = year_urls(sg)
            name = L["signs"][sg]["name"]
            fmt = dict(sign=name, sign_acc=L["signs"][sg].get("acc", name), sign_in=L["signs"][sg]["in"])
            house = lambda s2: sky.solar_house(s2, sg)
            ordn = lambda h: B["ordinal"][h]
            topic = lambda h: B["house_topic"][h]
            ed = lambda t: text.event_date(L, t)
            el = Y["element_of"][sg]
            # обзор: Юпитер до и после смены знака
            hj0 = house(YS["start"]["jupiter"])
            overview = [Y["jupiter"][hj0]]
            for t, s2 in YS["ing"]["jupiter"]:
                h2 = house(s2)
                overview.append(YU["jup_change"].format(date=ed(t)) + " " + Y["jupiter"][h2])
            saturn = Y["saturn"][house(YS["start"]["saturn"])]
            # любовь
            love = [Y["love"][el]]
            vin = [(t, s2) for t, s2 in YS["ing"]["venus"]]
            for i, (t, s2) in enumerate(vin):
                if s2 == sg and i + 1 < len(vin):
                    love.append(YU["venus_in"].format(d1=ed(t), d2=ed(vin[i + 1][0])))
            lm = [L["months"][m - 1] for m in range(1, 13) if house(YS["mid"][m]["venus"]) in (1, 5, 7)]
            if lm:
                love.append(YU["best_love"].format(months=", ".join(lm)))
            # работа и деньги
            work = [Y["work"][el], Y["jupiter"][hj0].split(". ")[0] + "." if hj0 in (2, 6, 10) else ""]
            work = [w for w in work if w]
            wm = [L["months"][m - 1] for m in range(1, 13)
                  if house(YS["mid"][m]["sun"]) in (10, 6) or house(YS["mid"][m]["mars"]) in (10, 1)]
            if wm:
                work.append(YU["best_work"].format(months=", ".join(dict.fromkeys(wm))))
            # здоровье
            body = [Y["body"][el]]
            mst = YS["st"]["mars"]
            for i, (t, k) in enumerate(mst):
                if k == "retrograde":
                    t2 = mst[i + 1][0] if i + 1 < len(mst) else None
                    h = house(sky.sign_of(sky.longitude("mars", t)))
                    if t2:
                        body.append(YU["mars_retro"].format(d1=ed(t), d2=ed(t2), ord=ordn(h), topic=topic(h)))
            # ключевые даты
            kd = []
            for t, kind, k2, s2 in YS["ecl"]:
                h = house(s2)
                if kind == "solar":
                    kd.append((t, YU["ev_solar"].format(kind=YU["solar_kind"].get(k2, k2), sign_in=L["signs"][s2]["in"], ord=ordn(h), topic=topic(h))))
                else:
                    kd.append((t, YU["ev_lunar"].format(sign_in=L["signs"][s2]["in"], ord=ordn(h))))
            for b, tpl in (("mercury", "ev_merc_retro"), ("mars", "ev_mars_retro"), ("saturn", "ev_sat_retro")):
                stl = YS["st"][b]
                for i, (t, k) in enumerate(stl):
                    if k == "retrograde" and i + 1 < len(stl):
                        h = house(sky.sign_of(sky.longitude(b, t)))
                        kd.append((t, YU[tpl].format(ord=ordn(h), topic=topic(h), d2=ed(stl[i + 1][0]))))
            for t, k in YS["st"]["jupiter"]:
                if k == "direct":
                    kd.append((t, YU["ev_jup_direct"].format(ord=ordn(house(sky.sign_of(sky.longitude("jupiter", t)))))))
            for t, s2 in YS["ing"]["jupiter"]:
                h = house(s2)
                kd.append((t, YU["ev_jup_ingress"].format(ord=ordn(h), topic=topic(h))))
            for t, s2 in YS["ing"]["venus"]:
                if s2 == sg:
                    kd.append((t, YU["ev_venus"]))
            for t, s2 in YS["ing"]["sun"]:
                if s2 == sg:
                    kd.append((t, YU["ev_sun"]))
            kd.sort(key=lambda x: x[0])
            key_dates = [(ed(t), text.cap(x)) for t, x in kd]
            # месяцы
            months = []
            for m in range(1, 13):
                md = dt.date(YEAR, m, 1)
                h = house(YS["mid"][m]["sun"])
                months.append({"name": L["months"][m - 1],
                               "text": text.pick_n(B["period_sun"][h], YEAR * 12 + m, "sun", "month", sg),
                               "url": url(code, L["paths"]["sign_month"].format(sign=L["signs"][sg]["slug"], month=month_slug(L, md))) if md in mlist else None,
                               "link": YU["month_link"].format(month=L["months"][m - 1])})
            title = text.fix(code, YU["title"].format(**fmt))
            crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                {"@type": "ListItem", "position": 2, "name": name, "item": SITE + url(code, L["paths"]["sign_today"].format(sign=L["signs"][sg]["slug"]))},
                {"@type": "ListItem", "position": 3, "name": text.fix(code, YU["h1"].format(**fmt)), "item": SITE + alt[code]}]}
            fx = lambda x: text.fix(code, x)
            write(alt[code], env.get_template("sign_year.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=title, description=fx(YU["meta"].format(**fmt)),
                Y=Y, h1=fx(YU["h1"].format(**fmt)), lead=fx(YU["lead"].format(**fmt)), sign_name=name,
                sign_dates=L["signs"][sg]["dates"], tabs=tabs_for(sg, "sign_year"), kind="sign-year",
                overview=[fx(x) for x in overview], saturn=fx(saturn), love=[fx(x) for x in love],
                work=[fx(x) for x in work], body=[fx(x) for x in body], key_dates=key_dates,
                dates_h=fx(YU["dates_h"].format(**fmt)), months_h=fx(YU["months_h"].format(**fmt)), months=months,
                eclipse_note=YU.get("eclipse_es") or None, cal_hub=(cal_lang(code)["ui"]["hub_h1"], cal_urls("hub")[code]), cta_url=url(code, V["products"]["year"]["slug"]),
                others=[(L["signs"][s2]["name"], year_urls(s2)[code]) for s2 in sky.SIGNS if s2 != sg],
                img=sign_img(sg), og_image=(sign_img(sg) or {}).get("og"), og_type="article",
                ld=jsonld({"@context": "https://schema.org", "@graph": [
                    {"@type": "Article", "headline": title, "inLanguage": L["locale"], "datePublished": f"{day.isoformat()}T00:00:00",
                     "dateModified": now_iso, "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
            sitemap[code].append((alt[code], day))

        # календарь 2027: хаб, Меркурий ретроградный, затмения, луны
        C = cal_lang(code)
        CU = C["ui"]
        from zoneinfo import ZoneInfo
        zc = ZoneInfo(L["tz"])
        lc = lambda t: t.astimezone(zc)
        yc0 = dt.datetime(YEAR, 1, 1, tzinfo=zc)
        yc1 = dt.datetime(YEAR + 1, 1, 1, tzinfo=zc)
        hub_c = cal_urls("hub")[code]
        def sign_de(sg2):
            a = L["signs"][sg2].get("acc", L["signs"][sg2]["name"])
            return "du " + a[3:] if a.startswith("le ") else "des " + a[4:] if a.startswith("les ") else "de " + a
        def cal_write(kind, title, desc, h1, lead, **kw):
            alt = cal_urls(kind)
            crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                {"@type": "ListItem", "position": 2, "name": CU["hub_h1"], "item": SITE + hub_c},
                {"@type": "ListItem", "position": 3, "name": h1, "item": SITE + alt[code]}]}
            write(alt[code], env.get_template("cal_page.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=text.fix(code, title), description=text.fix(code, desc),
                h1=text.fix(code, h1), lead=text.fix(code, lead), C=C, page=kind, hub_url=hub_c, kind="cal-" + kind,
                ld=jsonld({"@context": "https://schema.org", "@graph": [
                    {"@type": "Article", "headline": text.fix(code, title), "inLanguage": L["locale"], "dateModified": now_iso,
                     "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]}), **kw))
            sitemap[code].append((alt[code], day))
        hk = B["house_kw"]
        sign_rows = lambda cells_fn: [{"name": L["signs"][s2]["name"], "url": year_urls(s2)[code], "cells": cells_fn(s2)} for s2 in sky.SIGNS]
        # Меркурий
        stm = [(lc(t), k) for t, k in sky.station_changes("mercury", yc0 - dt.timedelta(days=30), yc1)]
        mper = []
        for i, (t, k) in enumerate(stm):
            if k == "retrograde" and i + 1 < len(stm) and t.year == YEAR:
                t2 = stm[i + 1][0]
                s_a, s_b = sky.sign_of(sky.longitude("mercury", t)), sky.sign_of(sky.longitude("mercury", t2))
                pre, post = mercury_shadow(t, t2)
                signs_txt = L["signs"][s_a]["in"] if s_a == s_b else L["signs"][s_a]["in"] + " → " + L["signs"][s_b]["name"]
                mper.append({"t1": t, "t2": t2, "s": s_a,
                             "main": text.cap(CU["merc_period"].format(d1=text.event_date(L, t), t1=text.hhmm(t, code), d2=text.event_date(L, t2), t2=text.hhmm(t2, code), signs=signs_txt)),
                             "shadow": CU["merc_shadow"].format(s1=text.event_date(L, lc(pre)), s2=text.event_date(L, lc(post)))})
        cal_write("mercury", CU["merc_title"], CU["merc_meta"], CU["merc_h1"], CU["merc_lead"], periods=mper,
                  what=(CU["merc_what_h"], CU["merc_what"]), tips=(CU["merc_tips_h"], CU["merc_tips"]),
                  grid={"h": CU["merc_signs_h"], "note": CU["merc_signs_note"], "cols": [text.short_date(L, p["t1"]) for p in mper],
                        "rows": sign_rows(lambda s2: [f'{sky.solar_house(p["s"], s2)} · {hk[sky.solar_house(p["s"], s2) - 1]}' for p in mper])})
        # затмения
        ecl = YS["ecl"]
        rows = [(text.event_date(L, t), CU["ecl_row"].format(date=CU["ecl_kind"].get(f"{k}_{k2}", k), time=text.hhmm(t, code), sign=L["signs"][s2]["in"]).replace(CU["ecl_kind"].get(f"{k}_{k2}", k) + ", ", CU["ecl_kind"].get(f"{k}_{k2}", k) + " · ")) for t, k, k2, s2 in ecl]
        cal_write("eclipses", CU["ecl_title"], CU["ecl_meta"], CU["ecl_h1"], CU["ecl_lead"], rows=rows, note=CU["ecl_spain"],
                  what=(CU["ecl_what_h"], CU["ecl_what"]),
                  grid={"h": CU["ecl_signs_h"], "note": "", "cols": [text.short_date(L, t) for t, *_ in ecl],
                        "rows": sign_rows(lambda s2: [f"{sky.solar_house(x[3], s2)} · {hk[sky.solar_house(x[3], s2) - 1]}" for x in ecl])})
        # луны
        lun = [(lc(t), k, s2) for t, k, s2 in lunations_range(yc0, yc1) if k in ("new", "full")]
        moons = [{"date": text.event_date(L, t), "time": text.hhmm(t, code), "phase": L["phases"][k], "full": k == "full",
                  "sign": L["signs"][s2]["name"], "sign_url": moon_sign_urls(s2)[code]} for t, k, s2 in lun]
        mlinks = [(CU["month_cal"].format(month=L["months"][m.month - 1]), moon_cal_urls(m)[code]) for m in moon_months(day) if m.year == YEAR]
        cal_write("moons", CU["moons_title"], CU["moons_meta"], CU["moons_h1"],
                  CU["moons_lead"].format(n_new=sum(1 for x in lun if x[1] == "new"), n_full=sum(1 for x in lun if x[1] == "full")),
                  moons=moons, month_links=mlinks)
        # хаб
        cal_write("hub", CU["hub_title"], CU["hub_meta"], CU["hub_h1"], CU["hub_lead"],
                  rows=[(text.event_date(L, t), r) for t, r in sorted([(t, r) for (t, *_), r in zip(ecl, [x[1] for x in rows])] + [(p["t1"], CU["merc_h1"] + ": " + p["main"]) for p in mper], key=lambda x: x[0])],
                  hub_links=[(CU["merc_h1"], cal_urls("mercury")[code]), (CU["ecl_h1"], cal_urls("eclipses")[code]),
                             (CU["moons_h1"], cal_urls("moons")[code])])

        # совместимость знаков: 78 пар + хаб
        K = compat_lang(code)
        KU = K["ui"]
        syn_url = url(code, V["products"]["synastry"]["slug"])
        def de_fr(sg2):
            a2 = L["signs"][sg2].get("acc", L["signs"][sg2]["name"])
            return "du " + a2[3:] if a2.startswith("le ") else "des " + a2[4:] if a2.startswith("les ") else "de " + a2
        k_hub = url(code, K["paths"]["hub"])
        for i, a in enumerate(sky.SIGNS):
            for b in sky.SIGNS[i:]:
                alt = compat_urls(a, b)
                na, nb = L["signs"][a]["name"], L["signs"][b]["name"]
                d = (sky.SIGNS.index(b) - sky.SIGNS.index(a)) % 12
                rel = REL[min(d, 12 - d)]
                R = K["rel"][rel]
                ea, eb = ELEM[a], ELEM[b]
                fm = dict(a=na, b=nb, score=compat_score(a, b), a_acc=L["signs"][a].get("acc", na), b_acc=L["signs"][b].get("acc", nb),
                          a_de=de_fr(a), el=K["elements"][ea])
                h1 = KU["h1"].format(**fm) if a != b else KU["h1"].format(**fm)
                title = text.fix(code, KU["title"].format(**fm))
                others = [(L["signs"][o]["name"], compat_urls(a, o)[code], o == b) for o in sky.SIGNS]
                crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                    {"@type": "ListItem", "position": 2, "name": KU["hub_h1"], "item": SITE + k_hub},
                    {"@type": "ListItem", "position": 3, "name": text.fix(code, h1), "item": SITE + alt[code]}]}
                write(alt[code], env.get_template("compat_pair.html").render(
                    **common, alt=alt, canonical=SITE + alt[code], title=title, description=text.fix(code, KU["meta"].format(**fm)),
                    og_image=(sign_img(a) or {}).get("og"), K=K, R=R, h1=text.fix(code, h1), score=fm["score"], el_line=K["elements"][ea].capitalize() + " · " + K["elements"][eb].capitalize(),
                    intro=text.fix(code, R["intro"].format(**fm)), elem=K["elem_pair"]["-".join(sorted([ea, eb]))],
                    in_love=[K["in_love"][a]] + ([K["in_love"][b]] if a != b else []) + [text.fix(code, text.cap(
                        (KU["give_need"] if a != b else KU["give_need_same"]).format(
                            a=na, b=nb, a_s=L["signs"][a].get("acc", "")[:1].lower() + L["signs"][a].get("acc", na)[1:] if code == "fr" else ("ο " + na if code == "el" and not L["signs"][a]["in"].startswith(("στην", "στους")) else ("η " + na if code == "el" and L["signs"][a]["in"].startswith("στην") else ("οι " + na if code == "el" else na))),
                            b_s=L["signs"][b].get("acc", "")[:1].lower() + L["signs"][b].get("acc", nb)[1:] if code == "fr" else ("ο " + nb if code == "el" and not L["signs"][b]["in"].startswith(("στην", "στους")) else ("η " + nb if code == "el" and L["signs"][b]["in"].startswith("στην") else ("οι " + nb if code == "el" else nb))),
                            ga=K["gives"][a]["g"], gb=K["gives"][b]["g"], na=K["gives"][a]["n"], nb=K["gives"][b]["n"])))],
                    cta_url=syn_url, hub_url=k_hub,
                    others=others, other_h=text.fix(code, KU["other_h"].format(**fm)), kind="compat",
                    ld=jsonld({"@context": "https://schema.org", "@graph": [
                        {"@type": "Article", "headline": title, "inLanguage": L["locale"], "dateModified": now_iso,
                         "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
                sitemap[code].append((alt[code], day))
        alt = {c: url(c, compat_lang(c)["paths"]["hub"]) for c in LANGS}
        write(alt[code], env.get_template("compat_hub.html").render(
            **common, alt=alt, canonical=SITE + alt[code], title=text.fix(code, KU["hub_title"]), description=text.fix(code, KU["hub_meta"]),
            K=K, cta_url=syn_url, kind="compat-hub",
            groups=[{"name": L["signs"][a]["name"], "links": [(L["signs"][a]["name"] + " + " + L["signs"][o]["name"], compat_urls(a, o)[code]) for o in sky.SIGNS]} for a in sky.SIGNS],
            ld=jsonld({"@context": "https://schema.org", "@type": "CollectionPage", "name": KU["hub_h1"], "inLanguage": L["locale"],
                       "url": SITE + alt[code], "publisher": org})))
        sitemap[code].append((alt[code], day))

        # Таро: карта дня, 22 страницы карт, список арканов
        if TAROT_ON:
            t_hub = tarot_page_urls("hub")[code]
            t_day = tarot_page_urls("day")[code]
            cards = [tarot_card(code, k) for k in TAROT_KEYS]
            c = cards[TAROT_KEYS.index(tday_key)]
            fmt = dict(date=text.format_date(L, day, long=False), card=c["name"])
            fmt_lc = dict(fmt, card=c["name"] if code == "ru" else c["name"][:1].lower() + c["name"][1:])
            alt = tarot_page_urls("day")
            title = text.fix(code, TU["day_title"].format(**fmt))
            write(alt[code], env.get_template("tarot_day.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=title, description=text.fix(code, TU["day_meta"].format(**fmt_lc)),
                c=c, lead=text.fix(code, TU["day_lead"].format(**fmt_lc)), hub_url=t_hub, kind="tarot-day",
                og_image=(c["img"] or {}).get("og"), og_type="article",
                ld=jsonld({"@context": "https://schema.org", "@type": "Article", "headline": title, "inLanguage": L["locale"],
                           "datePublished": f"{day.isoformat()}T00:00:00", "dateModified": now_iso, "author": org, "publisher": org,
                           "mainEntityOfPage": SITE + alt[code]})))
            sitemap[code].append((alt[code], day))
            for i, cc in enumerate(cards):
                alt = tarot_card_urls(cc["key"])
                f2 = dict(card=cc["name"], num=cc["num"])
                title = text.fix(code, TU["card_title"].format(**f2))
                crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                    {"@type": "ListItem", "position": 2, "name": TU["hub_h1"], "item": SITE + t_hub},
                    {"@type": "ListItem", "position": 3, "name": cc["name"], "item": SITE + alt[code]}]}
                write(alt[code], env.get_template("tarot_card.html").render(
                    **common, alt=alt, canonical=SITE + alt[code], title=title, description=text.fix(code, TU["card_meta"].format(**f2)),
                    c=cc, is_today=cc["key"] == tday_key, prev=cards[i - 1] if i > 0 else None,
                    next=cards[i + 1] if i + 1 < len(cards) else None, hub_url=t_hub, day_url=t_day, kind="tarot-card",
                    og_image=(cc["img"] or {}).get("og"), og_type="article",
                    ld=jsonld({"@context": "https://schema.org", "@graph": [
                        {"@type": "Article", "headline": title, "inLanguage": L["locale"], "dateModified": now_iso,
                         "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
                sitemap[code].append((alt[code], day))
            alt = tarot_page_urls("hub")
            write(alt[code], env.get_template("tarot_hub.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=text.fix(code, TU["hub_title"]),
                description=text.fix(code, TU["hub_meta"]), cards=cards, day_url=t_day, kind="tarot-hub",
                ld=jsonld({"@context": "https://schema.org", "@type": "CollectionPage", "name": TU["hub_h1"],
                           "inLanguage": L["locale"], "url": SITE + alt[code], "publisher": org})))
            sitemap[code].append((alt[code], day))

        # лунный календарь по месяцам и «Луна в знаке»
        M = moon_lang(code)
        MU = M["ui"]
        wd_short = ui.get("weekdays_short") or [w[:3] for w in L["weekdays"]]
        sign_moon_links = [(L["signs"][s2]["name"], moon_sign_urls(s2)[code]) for s2 in sky.SIGNS]
        mm = moon_months(day)
        for i, m in enumerate(mm):
            alt = moon_cal_urls(m)
            MS = moon_month_sky(m, L["tz"])
            mi = m.month - 1
            fmt = dict(month=L["months"][mi], year=m.year, month_gen=L.get("months_gen", L["months"])[mi],
                       month_de=M.get("month_de", L["months"])[mi], month_acc=M.get("month_acc", L["months"])[mi])
            rows = []
            for d in MS["days"]:
                ph = L["phases"][d["lunation"] or ["waxing_crescent", "waxing_gibbous", "waning_gibbous", "waning_crescent"][int(d["angle"] // 90) % 4]]
                rows.append({"day": f'{wd_short[d["date"].weekday()]} {d["date"].day}', "today": d["date"] == day,
                             "sign": L["signs"][d["sign"]]["name"], "sign_url": moon_sign_urls(d["sign"])[code],
                             "ingress": [(MU["enters"].format(sign=L["signs"][sg]["name"], sign_in=L["signs"][sg]["in"],
                                                              time=text.hhmm(tt, code)), moon_sign_urls(sg)[code])
                                         for tt, sg in d["ingress"]],
                             "phase": ph, "lunation": bool(d["lunation"]), "illum": d["illum"]})
            lun = [(text.event_date(L, tt), text.hhmm(tt, code), L["phases"][k], L["signs"][sg]["in"], moon_sign_urls(sg)[code])
                   for tt, k, sg in MS["lunations"]]
            title = text.fix(code, MU["cal_title"].format(**fmt))
            desc = text.fix(code, MU["cal_meta"].format(**fmt))
            crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                {"@type": "ListItem", "position": 2, "name": ui["h_moon"], "item": SITE + url(code, L["paths"]["moon_today"])},
                {"@type": "ListItem", "position": 3, "name": text.fix(code, MU["cal_h1"].format(**fmt)), "item": SITE + alt[code]}]}
            write(alt[code], env.get_template("moon_calendar.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=title, description=desc, M=M, kind="moon-cal",
                h1=text.fix(code, MU["cal_h1"].format(**fmt)), intro=text.fix(code, MU["cal_intro"].format(**fmt)),
                rows=rows, lunations=lun, sign_links=sign_moon_links,
                prev=moon_cal_urls(mm[i - 1])[code] if i > 0 else None,
                next=moon_cal_urls(mm[i + 1])[code] if i + 1 < len(mm) else None,
                ld=jsonld({"@context": "https://schema.org", "@graph": [
                    {"@type": "Article", "headline": title, "inLanguage": L["locale"], "datePublished": f"{m.isoformat()}T00:00:00",
                     "dateModified": now_iso, "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
            sitemap[code].append((alt[code], day if m >= cur_month else (m + dt.timedelta(days=month_days(m) - 1))))

        from zoneinfo import ZoneInfo
        zz = ZoneInfo(L["tz"])
        t0 = dt.datetime(day.year, day.month, day.day, tzinfo=zz)
        ch = [(t.astimezone(zz), sg) for t, sg in sky.sign_changes("moon", t0 - dt.timedelta(days=3), t0 + dt.timedelta(days=100))]
        cal_now = moon_cal_urls(cur_month)[code]
        for sg in sky.SIGNS:
            alt = moon_sign_urls(sg)
            name = L["signs"][sg]["name"]
            fmt = dict(sign=name, sign_in=L["signs"][sg]["in"])
            periods = []
            for j, (t1, s1) in enumerate(ch[:-1]):
                t2 = ch[j + 1][0]
                if s1 != sg or t2 < t0:
                    continue
                periods.append({"now": t1 <= t0 < t2, "text": text.cap(MU["period"].format(
                    d1=text.event_date(L, t1), t1=text.hhmm(t1, code), d2=text.event_date(L, t2), t2=text.hhmm(t2, code)))})
                if len(periods) == 3:
                    break
            title = text.fix(code, MU["sign_title"].format(**fmt))
            desc = text.fix(code, MU["sign_meta"].format(**fmt))
            crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                {"@type": "ListItem", "position": 2, "name": ui["h_moon"], "item": SITE + url(code, L["paths"]["moon_today"])},
                {"@type": "ListItem", "position": 3, "name": text.fix(code, MU["sign_h1"].format(**fmt)), "item": SITE + alt[code]}]}
            write(alt[code], env.get_template("moon_sign.html").render(
                **common, alt=alt, canonical=SITE + alt[code], title=title, description=desc, M=M, kind="moon-sign",
                h1=text.fix(code, MU["sign_h1"].format(**fmt)), next_h=text.fix(code, MU["next_h"].format(**fmt)),
                T=M["signs"][sg], periods=periods, sign_name=name, sign_dates=L["signs"][sg]["dates"],
                img=sign_img(sg), og_image=(sign_img(sg) or {}).get("og"), og_type="article", cal_url=cal_now,
                sign_links=[x for x in sign_moon_links if x[0] != name],
                ld=jsonld({"@context": "https://schema.org", "@graph": [
                    {"@type": "Article", "headline": title, "inLanguage": L["locale"], "dateModified": now_iso,
                     "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}, crumbs]})))
            sitemap[code].append((alt[code], day))

        # неделя (пн–вс, содержит день сборки) и месяцы
        B = text.bank(code)
        wk = day - dt.timedelta(days=day.weekday())
        periods = [("sign_week", wk, 7, None)] + [("sign_month", m, month_days(m), m) for m in months_list(day)]
        for kind, pstart, ndays, month in periods:
            E = events_cached(pstart, ndays, L["tz"])
            pend = pstart + dt.timedelta(days=ndays - 1)
            for sg in sky.SIGNS:
                alt = page_urls(kind, sg, month)
                name = L["signs"][sg]["name"]
                acc = L["signs"][sg].get("acc", name)
                T = text.period_text(code, sg, E, "week" if kind == "sign_week" else "month")
                if kind == "sign_week":
                    d1 = str(pstart.day) if pstart.month == pend.month else text.event_date(L, pstart)
                    d2 = text.event_date(L, pend)
                    title = text.fix(code, ui["title_week"].format(sign=name, sign_acc=acc, d1=d1, d2=d2))
                    desc = text.fix(code, ui["meta_week"].format(sign=name, sign_acc=acc, d1=d1, d2=d2))
                else:
                    mn = L["months"][pstart.month - 1]
                    mg = L.get("months_gen", L["months"])[pstart.month - 1]
                    title = text.fix(code, ui["title_month"].format(sign=name, sign_acc=acc, month_name=mn, month_gen=mg, year=pstart.year))
                    desc = text.fix(code, ui["meta_month"].format(sign=name, sign_acc=acc, month_name=mn, month_gen=mg, year=pstart.year))
                crumbs = {"@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Zodely", "item": SITE + url(code, "")},
                    {"@type": "ListItem", "position": 2, "name": name, "item": SITE + alt[code]}]}
                article = {"@type": "Article", "headline": title, "inLanguage": L["locale"],
                           "datePublished": f"{pstart.isoformat()}T00:00:00", "dateModified": now_iso,
                           "author": org, "publisher": org, "mainEntityOfPage": SITE + alt[code]}
                same_kind = [{"name": s2["name"], "url": url(code, L["paths"][kind].format(
                    sign=L["signs"][s2["key"]]["slug"], month=month_slug(L, month) if month else "")),
                    "key": s2["key"]} for s2 in signs_nav]
                write(alt[code], env.get_template("sign_period.html").render(
                    **common, alt=alt, canonical=SITE + alt[code], title=title, description=desc,
                    sign=sg, sign_name=name, sign_dates=L["signs"][sg]["dates"], kind=kind, T=T,
                    tabs=tabs_for(sg, kind, month), same_kind=same_kind,
                    img=sign_img(sg), og_image=(sign_img(sg) or {}).get("og"), og_type="article",
                    weeks_title=B["weeks_title"], cta=cta_month if kind == "sign_month" else common["cta_general"],
                    ld=jsonld({"@context": "https://schema.org", "@graph": [article, crumbs]})))
                sitemap[code].append((alt[code], day if (kind == "sign_week" or month == cur_month) else pend))

    # корень: выбор языка (x-default)
    (out / "index.html").write_text(env.get_template("root.html").render(
        langs=[(c, text.lang(c)["name"], url(c, "")) for c in LANGS], site=SITE,
        alt=page_urls("home")), encoding="utf-8")

    # карты сайта
    smaps = []
    for code in LANGS:
        name = f"sitemap-{code}.xml"
        items = "".join(f"<url><loc>{SITE}{u}</loc><lastmod>{lastmod(u)}</lastmod></url>" for u, d in sitemap[code])
        (out / name).write_text('<?xml version="1.0" encoding="UTF-8"?>'
                                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>',
                                encoding="utf-8")
        smaps.append((name, max((lastmod(u) for u, d in sitemap[code]), default=today)))
        name = f"sitemap-{code}-dates.xml"
        items = "".join(f"<url><loc>{SITE}{u}</loc><lastmod>{lastmod(u)}</lastmod></url>" for u, d in sitemap_dates[code])
        (out / name).write_text('<?xml version="1.0" encoding="UTF-8"?>'
                                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>',
                                encoding="utf-8")
        smaps.append((name, max((lastmod(u) for u, d in sitemap_dates[code]), default=today)))
    (out / "redirects.caddy").write_text("# 301 для страниц с датой старше 14 дней. Подключается в Caddyfile: import .../current/redirects.caddy\n"
                                         + "\n".join(redirects) + "\n", encoding="utf-8")
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>'
                                     '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<sitemap><loc>{SITE}/{n}</loc><lastmod>{m}</lastmod></sitemap>" for n, m in smaps)
                                     + "</sitemapindex>", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")
    shutil.copytree(ROOT / "static", out / "static")
    # отдельные готовые страницы (например, политика конфиденциальности приложения: /app/privacy/)
    if (ROOT / "static_pages").exists():
        shutil.copytree(ROOT / "static_pages", out, dirs_exist_ok=True)
    # Новые отпечатки и список адресов из карты сайта, которые появились или изменились в этой сборке (для IndexNow).
    # Пишутся рядом с --state; на место их ставит nightly-build.sh после переключения сайта на новую сборку.
    if state_path:
        in_map = [u for code in LANGS for u, d in sitemap[code] + sitemap_dates[code]]
        changed = [SITE + u for u in in_map if u in page_state and (old_state.get(u) or [None])[0] != page_state[u][0]]
        sp = Path(state_path)
        sp.with_name(sp.name + ".new").write_text(json.dumps(page_state, ensure_ascii=False), encoding="utf-8")
        sp.with_name(sp.name + ".changed").write_text("\n".join(changed) + ("\n" if changed else ""), encoding="utf-8")
        print(f"Карта сайта: {len(in_map)} адресов, новых или изменённых {len(changed)}")
    n = sum(1 for _ in out.rglob("index.html"))
    print(f"Готово: {n} страниц в {out}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="дата сборки, по умолчанию сегодня по Афинам")
    ap.add_argument("--out", default=str(ROOT.parent / "dist" / "current-build"))
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--state", default=None, help="файл с отпечатками страниц прошлой сборки (настоящие даты в sitemap)")
    a = ap.parse_args()
    from zoneinfo import ZoneInfo
    d = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(ZoneInfo("Europe/Athens")).date()
    sys.exit(build(d, Path(a.out), verify=not a.no_verify, state_path=Path(a.state) if a.state else None))

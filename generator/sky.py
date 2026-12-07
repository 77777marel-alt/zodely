"""Zodely — расчёт неба на дату.

Библиотека astronomy-engine (MIT). Все долготы — геоцентрические, видимые,
в тропическом зодиаке (истинная эклиптика даты).

Главная функция: sky_for_day(date, tz) -> dict с данными дня для шаблонов и текстов.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import astronomy as A

SIGNS = ["aries", "taurus", "gemini", "cancer", "leo", "virgo",
         "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces"]

BODIES = {
    "sun": A.Body.Sun, "moon": A.Body.Moon, "mercury": A.Body.Mercury,
    "venus": A.Body.Venus, "mars": A.Body.Mars, "jupiter": A.Body.Jupiter,
    "saturn": A.Body.Saturn, "uranus": A.Body.Uranus, "neptune": A.Body.Neptune,
    "pluto": A.Body.Pluto,
}
PLANETS = [b for b in BODIES if b not in ("sun", "moon")]
CAN_RETRO = ["mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"]

ASPECTS = {  # угол: (название, орбис для планет, орбис для Луны)
    0: "conjunction", 60: "sextile", 90: "square", 120: "trine", 180: "opposition",
}
PLANET_ORB = 3.0  # для текстов дня берём только тесные аспекты


def _t(moment: dt.datetime) -> A.Time:
    u = moment.astimezone(dt.timezone.utc)
    return A.Time.Make(u.year, u.month, u.day, u.hour, u.minute, u.second + u.microsecond / 1e6)


def longitude(body: str, moment: dt.datetime) -> float:
    """Видимая геоцентрическая эклиптическая долгота (истинная эклиптика даты), 0..360."""
    t = _t(moment)
    if body == "moon":
        return A.EclipticGeoMoon(t).lon % 360.0
    if body == "sun":
        return A.SunPosition(t).elon % 360.0
    vec = A.GeoVector(BODIES[body], t, True)
    return A.Ecliptic(vec).elon % 360.0


def sign_of(lon: float) -> str:
    return SIGNS[int(lon // 30) % 12]


def degree_in_sign(lon: float) -> float:
    return lon % 30.0


def _diff(a: float, b: float) -> float:
    """a - b, нормализовано в -180..180."""
    return (a - b + 180.0) % 360.0 - 180.0


def is_retrograde(body: str, moment: dt.datetime) -> bool:
    if body not in CAN_RETRO:
        return False
    h = dt.timedelta(hours=12)
    return _diff(longitude(body, moment + h), longitude(body, moment - h)) < 0


def _bisect(f, a: dt.datetime, b: dt.datetime, steps: int = 30) -> dt.datetime:
    """f(a) и f(b) разных знаков (bool). Возвращает момент смены с точностью < 1 с."""
    fa = f(a)
    for _ in range(steps):
        m = a + (b - a) / 2
        if f(m) == fa:
            a = m
        else:
            b = m
    return a + (b - a) / 2


def sign_changes(body: str, start: dt.datetime, end: dt.datetime, step_h: float = 2.0):
    """Все входы тела в новый знак между start и end: [(момент, знак)]."""
    out = []
    step = dt.timedelta(hours=step_h)
    cur = start
    cur_sign = sign_of(longitude(body, cur))
    while cur < end:
        nxt = min(cur + step, end)
        nxt_sign = sign_of(longitude(body, nxt))
        if nxt_sign != cur_sign:
            s0 = cur_sign
            m = _bisect(lambda x: sign_of(longitude(body, x)) == s0, cur, nxt)
            out.append((m, nxt_sign))
        cur, cur_sign = nxt, nxt_sign
    return out


def station_changes(body: str, start: dt.datetime, end: dt.datetime):
    """Смены направления (станции) за период: [(момент, 'retrograde'|'direct')]."""
    out = []
    step = dt.timedelta(hours=6)
    cur = start
    r = is_retrograde(body, cur)
    while cur < end:
        nxt = min(cur + step, end)
        r2 = is_retrograde(body, nxt)
        if r2 != r:
            r0 = r
            m = _bisect(lambda x: is_retrograde(body, x) == r0, cur, nxt, steps=20)
            out.append((m, "retrograde" if r2 else "direct"))
        cur, r = nxt, r2
    return out


PHASES = [  # границы по углу Луна−Солнце
    (0, "new"), (10, "waxing_crescent"), (80, "first_quarter"), (100, "waxing_gibbous"),
    (170, "full"), (190, "waning_gibbous"), (260, "last_quarter"), (280, "waning_crescent"),
    (350, "new"),
]


def phase_name(angle: float) -> str:
    name = "new"
    for edge, n in PHASES:
        if angle >= edge:
            name = n
    return name


def moon_aspects_in_window(start: dt.datetime, end: dt.datetime):
    """Точные аспекты Луны к Солнцу и планетам в окне: [(момент, тело, аспект)]."""
    out = []
    step = dt.timedelta(hours=1)
    for body in ["sun"] + PLANETS:
        for angle, name in ASPECTS.items():
            targets = [angle] if angle in (0, 180) else [angle, -angle]
            for tgt in targets:
                def g(x, tgt=tgt):
                    return _diff(_diff(longitude("moon", x), longitude(body, x)), tgt)
                cur = start
                gv = g(cur)
                while cur < end:
                    nxt = min(cur + step, end)
                    gn = g(nxt)
                    if gv < 0 <= gn and abs(gn - gv) < 30:
                        m = _bisect(lambda x: g(x) >= 0, cur, nxt)
                        out.append((m, body, name))
                    cur, gv = nxt, gn
    out.sort(key=lambda x: x[0])
    return out


def planet_aspects(moment: dt.datetime, orb: float = PLANET_ORB):
    """Тесные аспекты между планетами (без Луны) в момент: [(тело1, тело2, аспект, орбис, сходящийся)]."""
    names = ["sun"] + PLANETS
    lons = {b: longitude(b, moment) for b in names}
    later = moment + dt.timedelta(hours=12)
    lons2 = {b: longitude(b, later) for b in names}
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            sep = abs(_diff(lons[a], lons[b]))
            sep2 = abs(_diff(lons2[a], lons2[b]))
            for angle, name in ASPECTS.items():
                o = abs(sep - angle)
                if o <= orb:
                    applying = abs(sep2 - angle) < o
                    out.append((a, b, name, round(o, 2), applying))
    out.sort(key=lambda x: x[3])
    return out


def solar_house(body_sign: str, sun_sign: str) -> int:
    """Солнечный дом: в каком доме от знака читателя стоит тело (1..12)."""
    return (SIGNS.index(body_sign) - SIGNS.index(sun_sign)) % 12 + 1


def sky_for_day(day: dt.date, tz: str = "Europe/Athens") -> dict:
    """Небо на местный календарный день. Положения — на местный полдень."""
    zone = ZoneInfo(tz)
    start = dt.datetime(day.year, day.month, day.day, 0, 0, tzinfo=zone)
    end = start + dt.timedelta(days=1)
    noon = start + dt.timedelta(hours=12)

    bodies = {}
    for b in BODIES:
        lon = longitude(b, noon)
        bodies[b] = {
            "lon": round(lon, 3),
            "sign": sign_of(lon),
            "deg": round(degree_in_sign(lon), 1),
            "retro": is_retrograde(b, noon),
        }

    t = _t(noon)
    angle = A.MoonPhase(t)
    illum = A.Illumination(A.Body.Moon, t).phase_fraction

    # Луна: знак на начало дня и смены знака за день
    moon_start_sign = sign_of(longitude("moon", start))
    moon_ingress = [(m.astimezone(zone), s) for m, s in sign_changes("moon", start, end, 1.0)]
    # если смены сегодня нет — когда Луна покинет знак
    moon_until = None
    if not moon_ingress:
        nxt = sign_changes("moon", end, end + dt.timedelta(days=3), 2.0)
        if nxt:
            moon_until = nxt[0][0].astimezone(zone)

    # Главные фазы (новолуние, четверти, полнолуние) в этот день
    quarter_today = None
    q = A.SearchMoonQuarter(_t(start))
    qtime = q.time.Utc().replace(tzinfo=dt.timezone.utc).astimezone(zone)
    if start <= qtime < end:
        quarter_today = {"quarter": ["new", "first_quarter", "full", "last_quarter"][q.quarter],
                         "time": qtime}
    # ближайшие новолуние и полнолуние
    nm = A.SearchMoonPhase(0, _t(start), 40).Utc().replace(tzinfo=dt.timezone.utc).astimezone(zone)
    fm = A.SearchMoonPhase(180, _t(start), 40).Utc().replace(tzinfo=dt.timezone.utc).astimezone(zone)

    ingresses = []
    stations = []
    for b in ["sun"] + PLANETS:
        for m, s in sign_changes(b, start, end, 6.0):
            ingresses.append({"body": b, "sign": s, "time": m.astimezone(zone)})
    for b in CAN_RETRO:
        for m, kind in station_changes(b, start, end):
            stations.append({"body": b, "kind": kind, "time": m.astimezone(zone)})

    return {
        "date": day,
        "tz": tz,
        "bodies": bodies,
        "retrograde": [b for b in CAN_RETRO if bodies[b]["retro"]],
        "moon": {
            "sign": bodies["moon"]["sign"],
            "sign_at_start": moon_start_sign,
            "ingress": moon_ingress,          # [(время, знак)] смены знака сегодня
            "until": moon_until,               # если смены нет: до какого момента в знаке
            "phase_angle": round(angle, 1),
            "phase": phase_name(angle),
            "illumination": round(illum * 100),
            "waxing": angle < 180,
            "quarter_today": quarter_today,
            "next_new": nm,
            "next_full": fm,
        },
        "moon_aspects": [{"time": m.astimezone(zone), "body": b, "aspect": a}
                         for m, b, a in moon_aspects_in_window(start, end)],
        "planet_aspects": [{"a": a, "b": b, "aspect": n, "orb": o, "applying": ap}
                           for a, b, n, o, ap in planet_aspects(noon)],
        "ingresses": ingresses,
        "stations": stations,
    }


if __name__ == "__main__":
    import sys, pprint
    d = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today()
    pprint.pprint(sky_for_day(d, sys.argv[2] if len(sys.argv) > 2 else "Europe/Athens"))


# ── События периода (неделя, месяц) ─────────────────────────────────
PERIOD_BODIES = ["sun", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"]
SLOW = {"jupiter", "saturn", "uranus", "neptune", "pluto"}


def _possible(a: str, b: str, angle: int) -> bool:
    """Меркурий и Венера не отходят от Солнца на 90°+; Меркурий—Венера расходятся не больше чем на ~76°."""
    pair = {a, b}
    if pair in ({"sun", "mercury"}, {"sun", "venus"}):
        return angle == 0
    if pair == {"mercury", "venus"}:
        return angle in (0, 60)
    return True


def planet_aspect_events(start: dt.datetime, end: dt.datetime):
    """Точные аспекты между планетами за период: [(момент, a, b, аспект)].
    Пары двух медленных планет пропускаются: они держатся месяцами и не дают событий недели."""
    out = []
    step = dt.timedelta(hours=12)
    names = PERIOD_BODIES
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a in SLOW and b in SLOW:
                continue
            for angle, name in ASPECTS.items():
                if not _possible(a, b, angle):
                    continue
                targets = [angle] if angle in (0, 180) else [angle, -angle]
                for tgt in targets:
                    def g(x, tgt=tgt):
                        return _diff(_diff(longitude(a, x), longitude(b, x)), tgt)
                    cur = start
                    gv = g(cur)
                    while cur < end:
                        nxt = min(cur + step, end)
                        gn = g(nxt)
                        if (gv < 0 <= gn or gv > 0 >= gn) and abs(gn - gv) < 20:
                            m = _bisect(lambda x: (g(x) >= 0) == (gn >= 0), nxt, cur, steps=24)
                            out.append((m, a, b, name))
                        cur, gv = nxt, gn
    out.sort(key=lambda x: x[0])
    return out


def lunations(start: dt.datetime, end: dt.datetime):
    """Новолуния, полнолуния и четверти за период: [(момент, вид, знак Луны)]."""
    out = []
    t = _t(start - dt.timedelta(days=1))
    q = A.SearchMoonQuarter(t)
    for _ in range(12):
        when = q.time.Utc().replace(tzinfo=dt.timezone.utc)
        if when >= end:
            break
        if when >= start:
            kind = ["new", "first_quarter", "full", "last_quarter"][q.quarter]
            out.append((when, kind, sign_of(longitude("moon", when))))
        q = A.NextMoonQuarter(q)
    return out


def period_events(start_day: dt.date, days: int, tz: str) -> dict:
    """Все события периода в местном времени языка."""
    zone = ZoneInfo(tz)
    start = dt.datetime(start_day.year, start_day.month, start_day.day, tzinfo=zone)
    end = start + dt.timedelta(days=days)
    mid = start + (end - start) / 2
    loc = lambda t: t.astimezone(zone)
    signs_at = {b: sign_of(longitude(b, start + dt.timedelta(hours=12))) for b in BODIES}
    ingresses = []
    for b in PERIOD_BODIES:
        for m, s in sign_changes(b, start, end, 12.0):
            ingresses.append({"time": loc(m), "body": b, "sign": s})
    stations = []
    for b in CAN_RETRO:
        for m, kind in station_changes(b, start, end):
            stations.append({"time": loc(m), "body": b, "kind": kind})
    moon_path = [{"time": loc(start), "sign": sign_of(longitude("moon", start))}]
    for m, s in sign_changes("moon", start, end, 2.0):
        moon_path.append({"time": loc(m), "sign": s})
    return {
        "start": start_day, "days": days, "tz": tz,
        "signs_at_start": signs_at,
        "signs_at_mid": {b: sign_of(longitude(b, mid)) for b in BODIES},
        "retro_at_start": [b for b in CAN_RETRO if is_retrograde(b, start + dt.timedelta(hours=12))],
        "ingresses": sorted(ingresses, key=lambda x: x["time"]),
        "stations": sorted(stations, key=lambda x: x["time"]),
        "aspects": [{"time": loc(m), "a": a, "b": b, "aspect": n} for m, a, b, n in planet_aspect_events(start, end)],
        "lunations": [{"time": loc(m), "kind": k, "sign": s} for m, k, s in lunations(start, end)],
        "moon_path": moon_path,
        "moon_aspects": [{"time": loc(m), "body": b, "aspect": a} for m, b, a in moon_aspects_in_window(start, end)],
    }

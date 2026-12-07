"""Zodely — сборка текста гороскопа из банка фраз по данным неба.

Правила:
- вариант фразы выбирается по номеру дня: соседние дни никогда не берут один и тот же вариант;
- у разных знаков в один день разные дома, поэтому и абзацы разные;
- в тексте всегда есть факты дня: знак Луны, дом, время смены знака, точный аспект.
"""
from __future__ import annotations

import datetime as dt
import zlib
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

import sky

ROOT = Path(__file__).parent

KEY_BODY_PRIORITY = ["sun", "venus", "mercury", "mars", "jupiter", "saturn", "neptune", "uranus", "pluto"]
RETRO_THEME = {"mercury": "work", "venus": "love", "mars": "wellbeing", "jupiter": "money"}
THEME_BODY = {"love": "venus", "work": "mercury", "money": "jupiter", "wellbeing": "mars"}


@lru_cache(None)
def lang(code: str) -> dict:
    return yaml.safe_load((ROOT / "lang" / f"{code}.yaml").read_text(encoding="utf-8"))


@lru_cache(None)
def bank(code: str) -> dict:
    return yaml.safe_load((ROOT / "phrases" / f"{code}.yaml").read_text(encoding="utf-8"))


import re as _re

CONTRACT = {
    "es": [(r"\bde el\b", "del"), (r"\ba el\b", "al"), (r"\bDe el\b", "Del"), (r"\bA el\b", "Al")],
    "fr": [(r"\bde le\b", "du"), (r"\bde les\b", "des"), (r"\bà le\b", "au"), (r"\bà les\b", "aux"),
           (r"\bDe le\b", "Du"), (r"\bDe les\b", "Des"), (r"\bÀ le\b", "Au"), (r"\bÀ les\b", "Aux"),
           (r"\b(de|que|jusqu'à) ([aeiouéèêh])", None)],
}


def fix(code: str, s: str) -> str:
    """Слияния предлогов с артиклем (de el → del, à les → aux), которые возникают при подстановке."""
    for pat, rep in CONTRACT.get(code, []):
        if rep is None:
            continue
        s = _re.sub(pat, rep, s)
    return s


def pick(options: list, day: dt.date, *salt) -> str:
    """Вариант по номеру дня. Соседние дни — всегда разные варианты (если их ≥ 2)."""
    s = zlib.crc32("|".join(map(str, salt)).encode()) % len(options)
    return options[(day.toordinal() + s) % len(options)]


def hhmm(t: dt.datetime, code: str = "") -> str:
    """Время в принятом для языка виде: 16:06, во французском 16 h 06."""
    if code == "fr":
        return f"{t.hour} h {t.minute:02d}"
    return t.strftime("%H:%M")


def phase_for_text(moon: dict) -> str:
    """Название фазы для текста и плашки. «Новолуние/полнолуние/четверть» — только в день самого события,
    иначе соседняя фаза (8 декабря при новолунии 9-го — убывающая Луна)."""
    ph, ang = moon["phase"], moon["phase_angle"]
    q = moon.get("quarter_today")
    if q:
        return q["quarter"]
    if ph == "new":
        return "waning_crescent" if ang > 180 else "waxing_crescent"
    if ph == "full":
        return "waxing_gibbous" if ang < 180 else "waning_gibbous"
    if ph == "first_quarter":
        return "waxing_crescent" if ang < 90 else "waxing_gibbous"
    if ph == "last_quarter":
        return "waning_gibbous" if ang < 270 else "waning_crescent"
    return ph


PAIR_ORDER = ["sun", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"]


def pair_tone(B: dict, a: str, b: str, aspect: str) -> str:
    """Трактовка конкретной пары планет; если пары нет в банке — общая фраза по темам."""
    x, y = sorted((a, b), key=PAIR_ORDER.index)
    if aspect == "conjunction":
        kind = "hard" if {"saturn", "pluto"} & {x, y} else "soft"
    else:
        kind = "soft" if aspect in ("trine", "sextile") else "hard"
    t = B.get("pair_tone", {}).get(f"{x}-{y}", {})
    if kind in t:
        return t[kind]
    k = "conj" if aspect == "conjunction" else kind
    return B["bg_tone"][k].format(domain_a=B["domain_short"][a], domain_b=B["domain_short"][b])


def body_forms(L: dict, body: str) -> dict:
    name = L["bodies"][body]
    nom = L.get("bodies_nom", {}).get(body, name)
    acc = L.get("bodies_acc", {}).get(body, name)
    return {"planet": acc, "planet_nom": nom, "planet_cap": nom[:1].upper() + nom[1:]}


def weekday_forms(L: dict, t: dt.datetime) -> dict:
    wd = L["weekdays"][t.weekday()]
    art = L.get("weekdays_art", [f"el {w}" for w in L["weekdays"]])[t.weekday()]
    return {"weekday": wd, "weekday_art": art}


def format_date(L: dict, d: dt.date, long: bool = True) -> str:
    tpl = L["ui"]["date_long" if long else "date_short"]
    return tpl.format(
        weekday=L["weekdays"][d.weekday()], day=d.day, year=d.year,
        month=L["months"][d.month - 1],
        month_gen=L.get("months_gen", L["months"])[d.month - 1],
    )


def day_text(code: str, sign: str, S: dict) -> dict:
    """Текст гороскопа на день для знака. S — результат sky.sky_for_day на часовом поясе языка."""
    L, B = lang(code), bank(code)
    day = S["date"]
    zone = ZoneInfo(S["tz"])
    signs = L["signs"]
    ctx_sign = {"sign": signs[sign]["name"]}

    def house_of(body_sign: str) -> int:
        return sky.solar_house(body_sign, sign)

    def topic(h: int) -> str:
        return B["house_topic"][h]

    # ── 1. Луна ──
    moon = S["moon"]
    ingress = moon["ingress"]
    early = [x for x in ingress if x[0].hour < 6]
    late = [x for x in ingress if x[0].hour >= 6]
    main_sign = early[-1][1] if early else moon["sign_at_start"]
    mh = house_of(main_sign)
    intro = [pick(B["moon_intro"][mh], day, "intro", sign).format(moon_in=signs[main_sign]["in"], **ctx_sign)]

    if late:
        t, s2 = late[0]
        h2 = house_of(s2)
        intro.append(pick(B["moon_ingress"], day, "ingress", sign).format(
            time=hhmm(t, code), sign_in=signs[s2]["in"], ord=B["ordinal"][h2], topic=topic(h2)))
    else:
        start_next = dt.datetime(day.year, day.month, day.day, tzinfo=zone) + dt.timedelta(days=1)
        nxt = sky.sign_changes("moon", start_next, start_next + dt.timedelta(days=3), 2.0)
        if nxt:
            until = nxt[0][0].astimezone(zone)
            intro.append(pick(B["moon_stay"], day, "stay", sign).format(
                moon_in=signs[main_sign]["in"], moon_sign_acc=signs[main_sign].get("acc", signs[main_sign]["name"]),
                time=hhmm(until, code), **weekday_forms(L, until)))
    intro.append(pick(B["phase"][phase_for_text(moon)], day, "phase", sign))

    # ── 2–5. Темы по домам планет ──
    themes = {}
    for theme, body in THEME_BODY.items():
        h = house_of(S["bodies"][body]["sign"])
        themes[theme] = [pick(B[theme][h], day, theme, sign), B[theme + "_today"][mh]]

    # ретроградные: личные планеты — в свою тему, одна внешняя — в абзац Луны
    for body in S["retrograde"]:
        line = pick(B["retro"][body], day, "retro", body, sign)
        h = house_of(S["bodies"][body]["sign"])
        house_line = B["retro_house"].format(ord=B["ordinal"][h], topic=topic(h), **body_forms(L, body))
        if body in RETRO_THEME:
            themes[RETRO_THEME[body]].append(line)
    outer = [b for b in S["retrograde"] if b not in RETRO_THEME]

    # ── 6. Ключевой момент ──
    asp = [a for a in S["moon_aspects"] if 7 <= a["time"].hour <= 23]
    asp.sort(key=lambda a: (KEY_BODY_PRIORITY.index(a["body"]), a["time"]))
    if asp:
        a = asp[0]
        h = house_of(S["bodies"][a["body"]]["sign"])
        forms = body_forms(L, a["body"])
        verb = B["aspect_verb"][a["aspect"]].format(**forms)
        tone = pick(B["aspect_tone"][a["aspect"]], day, "tone", sign).format(domain=B["domain"][a["body"]])
        key = B["key_moment"].format(time=hhmm(a["time"], code), verb=verb, ord=B["ordinal"][h],
                                     topic=topic(h), tone=tone, **forms)
        key_fact = {"time": hhmm(a["time"], code), "body": a["body"], "aspect": a["aspect"]}
    else:
        key = B["no_moment"]
        key_fact = None

    outer_line = None
    if outer:
        b = pick(outer, day, "outer", sign)
        h = house_of(S["bodies"][b]["sign"])
        outer_line = pick(B["retro"][b], day, "retro", b, sign)
        if not (key_fact and key_fact["body"] == b):   # дом этой планеты уже назван в «ключевом моменте»
            outer_line += " " + B["retro_house"].format(ord=B["ordinal"][h], topic=topic(h), **body_forms(L, b))

    # фон: самый точный аспект между планетами
    bg = None
    pa = [x for x in S["planet_aspects"] if x["orb"] < 1.5]
    if pa:
        x = pa[0]
        tone = pair_tone(B, x["a"], x["b"], x["aspect"])
        bg = B["bg_aspect"].format(a=body_forms(L, x["a"])["planet_nom"], b=body_forms(L, x["b"])["planet_nom"],
                                   aspect_np=B["bg_aspect_np"][x["aspect"]], tone=tone)
        bg = bg[:1].upper() + bg[1:]

    # ── 7. Совет ──
    advice = pick(B["advice"][mh], day, "advice", sign)

    paragraphs = {
        "intro": " ".join(intro),
        "love": " ".join(themes["love"]),
        "work": " ".join(themes["work"]),
        "money": " ".join(themes["money"]),
        "wellbeing": " ".join(themes["wellbeing"]),
        "key_moment": " ".join(p for p in [key, bg, outer_line] if p),
        "advice": advice,
    }
    paragraphs = {k: fix(code, v) for k, v in paragraphs.items()}
    words = sum(len(p.split()) for p in paragraphs.values())
    return {
        "sign": sign, "date": day, "paragraphs": paragraphs, "words": words,
        "facts": {"moon_sign": main_sign, "moon_house": mh,
                  "ingress": [(hhmm(t), s) for t, s in late], "key": key_fact},
    }


if __name__ == "__main__":
    import sys
    code = sys.argv[1] if len(sys.argv) > 1 else "es"
    sg = sys.argv[2] if len(sys.argv) > 2 else "aries"
    d = dt.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else dt.date.today()
    S = sky.sky_for_day(d, lang(code)["tz"])
    T = day_text(code, sg, S)
    print(format_date(lang(code), d), "—", T["words"], "слов")
    for k, v in T["paragraphs"].items():
        print(f"\n[{k}] {v}")


# ══ Неделя и месяц ══════════════════════════════════════════════════
PERIOD_THEMES = [("love", "venus"), ("work", "mercury"), ("money", "jupiter"), ("wellbeing", "mars")]
SOFT = ("trine", "sextile", "conjunction")
HARD = ("square", "opposition")


def pick_n(options: list, n: int, *salt) -> str:
    """Вариант по номеру периода: соседние недели/месяцы берут разные варианты."""
    s = zlib.crc32("|".join(map(str, salt)).encode()) % len(options)
    return options[(n + s) % len(options)]


def event_date(L: dict, t) -> str:
    d = t.date() if hasattr(t, "date") else t
    return L.get("date_event", "{day} {month}").format(
        day=d.day, month=L["months"][d.month - 1],
        month_gen=L.get("months_gen", L["months"])[d.month - 1])


def short_date(L: dict, t) -> str:
    d = t.date() if hasattr(t, "date") else t
    return f"{d.day} {L['months_short'][d.month - 1]}"


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def period_text(code: str, sign: str, E: dict, kind: str) -> dict:
    """Текст на неделю (kind='week') или месяц (kind='month') по событиям периода E (sky.period_events)."""
    L, B = lang(code), bank(code)
    start, days = E["start"], E["days"]
    n = start.toordinal() // 7 if kind == "week" else start.year * 12 + start.month
    signs = L["signs"]
    house = lambda s: sky.solar_house(s, sign)
    ordn = lambda h: B["ordinal"][h]
    topic = lambda h: B["house_topic"][h]
    words = 0

    # ── вступление: Солнце и луны ──
    intro = []
    hs = house(E["signs_at_start"]["sun"])
    intro.append(pick_n(B["period_sun"][hs], n, "sun", kind, sign))
    for ev in E["ingresses"]:
        if ev["body"] == "sun":
            h2 = house(ev["sign"])
            intro.append(B["sun_ingress"].format(date=event_date(L, ev["time"]), sign_in=signs[ev["sign"]]["in"],
                                                 ord=ordn(h2), topic=topic(h2)))
    for lu in E["lunations"]:
        if lu["kind"] in ("new", "full"):
            h = house(lu["sign"])
            intro.append(B["lunation_line"][lu["kind"]].format(date=event_date(L, lu["time"]),
                                                               sign_in=signs[lu["sign"]]["in"], ord=ordn(h))
                         + " " + B["lunation_" + lu["kind"]][h])

    # ── Луна по дням (неделя) ──
    moon_lines = []
    if kind == "week":
        path = E["moon_path"]
        zone = path[0]["time"].tzinfo
        per_day = []
        for i in range(days):
            d = start + dt.timedelta(days=i)
            noon = dt.datetime(d.year, d.month, d.day, 12, tzinfo=zone)
            sgn = [p["sign"] for p in path if p["time"] <= noon][-1]
            per_day.append((d, sgn))
        groups = []
        for d, sgn in per_day:
            if groups and groups[-1][1] == sgn:
                groups[-1][0].append(d)
            else:
                groups.append(([d], sgn))
        wd = L["weekdays"]
        for ds, sgn in groups:
            lab = f"{wd[ds[0].weekday()]} {ds[0].day}" + (f" – {wd[ds[-1].weekday()]} {ds[-1].day}" if len(ds) > 1 else "")
            h = house(sgn)
            moon_lines.append(B["moon_seg"].format(days=cap(lab), ord=ordn(h), short=B["moon_short"][h]))

    # ── темы ──
    used = set()
    max_ev = 3
    themes = {}
    for theme, body in PERIOD_THEMES:
        h = house(E["signs_at_start"][body])
        lines = [pick_n(B["period_" + theme][h], n, theme, kind, sign)]
        evs = []
        for ev in E["ingresses"]:
            if ev["body"] == body:
                h2 = house(ev["sign"])
                evs.append((ev["time"], B["ev_ingress"].format(date=event_date(L, ev["time"]), sign_in=signs[ev["sign"]]["in"],
                                                               ord=ordn(h2), topic=topic(h2), **body_forms(L, body))))
        for ev in E["stations"]:
            if ev["body"] == body:
                hh = house(E["signs_at_mid"][body])
                tpl = B["ev_retro"] if ev["kind"] == "retrograde" else B["ev_direct"]
                evs.append((ev["time"], tpl.format(date=event_date(L, ev["time"]), ord=ordn(hh), **body_forms(L, body))))
        for i, ev in enumerate(E["aspects"]):
            if i in used or body not in (ev["a"], ev["b"]):
                continue
            used.add(i)
            tone = pair_tone(B, ev["a"], ev["b"], ev["aspect"])
            evs.append((ev["time"], B["ev_aspect"].format(date=event_date(L, ev["time"]), a=body_forms(L, ev["a"])["planet_nom"],
                                                          b=body_forms(L, ev["b"])["planet_nom"],
                                                          aspect_exact=B["aspect_exact"][ev["aspect"]], tone=tone)))
        evs.sort(key=lambda x: x[0])
        items = [(t, cap(x)) for t, x in evs[:max_ev]]
        # точные аспекты Луны к планете темы: дни с часом и подсказкой
        ma = [a for a in E["moon_aspects"] if a["body"] == body and 7 <= a["time"].hour <= 22]
        soft = [a for a in ma if a["aspect"] in SOFT]
        hard = [a for a in ma if a["aspect"] in HARD]
        chosen = []
        lim = 2 if kind == "week" else 3
        while (soft or hard) and len(chosen) < lim:
            for grp in (soft, hard):
                if grp and len(chosen) < lim:
                    chosen.append(grp.pop(0))
        for i, a in enumerate(sorted(chosen, key=lambda a: a["time"])):
            t = a["time"]
            day_lab = (f"{L['weekdays'][t.weekday()]} {t.day}" if kind == "week" else event_date(L, t))
            tone = "soft" if a["aspect"] in SOFT else "hard"
            items.append((t, cap(B["moon_hint"].format(day=day_lab, time=hhmm(t, code),
                                                       verb=B["aspect_verb"][a["aspect"]].format(**body_forms(L, body)),
                                                       hint=pick_n(B["hints"][theme][tone], n + i, theme, tone, sign)))))
        if kind == "month":
            moved = [ev for ev in E["ingresses"] if ev["body"] == body]
            if moved:
                h2 = house(moved[-1]["sign"])
                if h2 != h:
                    lines.append(pick_n(B["period_" + theme][h2], n + 1, theme, kind, sign))
        items.sort(key=lambda x: x[0])
        themes[theme] = {"lead": lines, "items": [x for _, x in items]}

    # ── ретроградные ──
    retro_items = []
    st = {(e["body"]): e for e in E["stations"]}
    for b in sky.CAN_RETRO:
        nm = L["bodies"][b]
        e = st.get(b)
        if b in E["retro_at_start"]:
            retro_items.append(B["retro_item_until"].format(planet=nm, date=event_date(L, e["time"])) if e and e["kind"] == "direct"
                               else B["retro_item_all"].format(planet=nm))
        elif e and e["kind"] == "retrograde":
            retro_items.append(B["retro_item_since"].format(planet=nm, date=event_date(L, e["time"])))
    retro = B["retro_list"].format(list=", ".join(retro_items)) if retro_items else ""

    # ── лучшие дни (неделя) ──
    best = []
    if kind == "week":
        zone = E["moon_path"][0]["time"].tzinfo
        love_d, work_d, care_d = [], [], []
        for i in range(days):
            d = start + dt.timedelta(days=i)
            noon = dt.datetime(d.year, d.month, d.day, 12, tzinfo=zone)
            h = house([p["sign"] for p in E["moon_path"] if p["time"] <= noon][-1])
            asp = [a for a in E["moon_aspects"] if a["time"].date() == d]
            name = L["weekdays"][d.weekday()]
            if h in (5, 7) or any(a["body"] == "venus" and a["aspect"] in SOFT for a in asp):
                love_d.append(name)
            if h in (2, 6, 10):
                work_d.append(name)
            if any(a["body"] in ("mars", "saturn", "pluto", "uranus") and a["aspect"] in HARD for a in asp):
                care_d.append(name)
        def line(key, xs):
            if len(xs) == 1:
                return B[key + "_1"].format(days=xs[0])
            return B[key].format(days=", ".join(xs) if xs else B["none_days"])
        best = [line("best_love", love_d), line("best_work", work_d)]
        if care_d:
            best.append(line("careful", care_d))

    # ── месяц: неделя за неделей и лучшие даты ──
    weeks = []
    if kind == "month":
        zone = E["moon_path"][0]["time"].tzinfo
        day_house = []
        for i in range(days):
            d = start + dt.timedelta(days=i)
            noon = dt.datetime(d.year, d.month, d.day, 12, tzinfo=zone)
            day_house.append((d, house([p["sign"] for p in E["moon_path"] if p["time"] <= noon][-1])))
        mshort = L["months_short"][start.month - 1]
        for c0 in range(0, days, 7):
            chunk = day_house[c0:c0 + 7]
            hs_ = []
            for _, h in chunk:
                if h not in hs_:
                    hs_.append(h)
            joined = ", ".join(map(str, hs_[:-1])) + f" {B['and']} {hs_[-1]}" if len(hs_) > 1 else str(hs_[0])
            label = f"{chunk[0][0].day}–{chunk[-1][0].day} {mshort}"
            weeks.append(B["week_line"].format(label=label, houses=joined, kws=", ".join(B["house_kw"][h - 1] for h in hs_)))

        def ranges(ds):
            out, run = [], []
            for d in ds:
                if run and (d - run[-1]).days == 1:
                    run.append(d)
                else:
                    if run:
                        out.append(run)
                    run = [d]
            if run:
                out.append(run)
            return ", ".join(f"{r[0].day}–{r[-1].day}" if len(r) > 1 else f"{r[0].day}" for r in out) + f" {mshort.rstrip('.')}" if out else B["none_days"]
        love_d = [d for d, h in day_house if h in (5, 7)]
        work_d = [d for d, h in day_house if h in (2, 6, 10)]
        best = [B["best_love"].format(days=ranges(love_d)), B["best_work"].format(days=ranges(work_d))]

    # ── ключевые даты ──
    kd = []
    for lu in E["lunations"]:
        kd.append((lu["time"], B["kd_lunation"].format(phase=L["phases"][lu["kind"]], sign_in=signs[lu["sign"]]["in"], n=house(lu["sign"]))))
    for ev in E["ingresses"]:
        kd.append((ev["time"], B["kd_ingress"].format(planet=L["bodies"][ev["body"]], sign_in=signs[ev["sign"]]["in"], n=house(ev["sign"]))))
    for ev in E["stations"]:
        kd.append((ev["time"], B["kd_retro" if ev["kind"] == "retrograde" else "kd_direct"].format(planet=L["bodies"][ev["body"]])))
    for ev in E["aspects"]:
        if "sun" in (ev["a"], ev["b"]) or ev["a"] in ("venus", "mars") and ev["b"] in ("venus", "mars"):
            kd.append((ev["time"], B["kd_aspect"].format(a=L["bodies"][ev["a"]], b=L["bodies"][ev["b"]], aspect=B["aspect_name"][ev["aspect"]])))
    kd.sort(key=lambda x: x[0])
    key_dates = [(short_date(L, t), cap(txt)) for t, txt in kd]

    advice = pick_n(B["period_advice"][hs], n, "advice", kind, sign)

    f = lambda x: fix(code, x)
    out = {"intro": f(" ".join(intro)), "moon": [f(x) for x in moon_lines], "weeks": [f(x) for x in weeks],
           "themes": {k: f(" ".join(v["lead"] + v["items"])) for k, v in themes.items()},
           "theme_parts": {k: {"lead": f(" ".join(v["lead"])), "items": [f(x) for x in v["items"]]} for k, v in themes.items()},
           "retro": f(retro), "best": [f(x) for x in best], "key_dates": [(d, f(t)) for d, t in key_dates], "advice": f(advice)}
    words = (len(out["intro"].split()) + sum(len(x.split()) for x in moon_lines + weeks) + sum(len(v.split()) for v in out["themes"].values())
             + len(retro.split()) + sum(len(x.split()) for x in best) + sum(len(t.split()) + 2 for _, t in key_dates) + len(advice.split()))
    out["words"] = words
    return out

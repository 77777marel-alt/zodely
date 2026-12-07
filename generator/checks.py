"""Ночные автопроверки текстов: повторы между знаками, между соседними днями, пустые места."""
import datetime as dt
import re
import sys
import sky, text

def check(code, start, days):
    L = text.lang(code)
    errs = []
    prev = {}
    words = []
    for i in range(days):
        d = start + dt.timedelta(days=i)
        S = sky.sky_for_day(d, L["tz"])
        seen = {}
        for sg in sky.SIGNS:
            T = text.day_text(code, sg, S)
            words.append(T["words"])
            for k, p in T["paragraphs"].items():
                if re.search(r"[{}]|None|\s\s", p):
                    errs.append(f"{d} {sg} {k}: пустое место в шаблоне: {p[:80]}")
                if k in ("intro", "love", "work", "money", "wellbeing", "key_moment"):
                    if p in seen:
                        errs.append(f"{d} {k}: одинаковый абзац у {seen[p]} и {sg}")
                    seen[p] = sg
                if prev.get((sg, k)) == p:
                    errs.append(f"{d} {sg} {k}: тот же абзац, что вчера")
                prev[(sg, k)] = p
    return errs, words

if __name__ == "__main__":
    start = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today()
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    bad = 0
    for code in ("es", "el"):
        errs, w = check(code, start, days)
        print(f"{code}: {days} дней × 12 знаков, слов {min(w)}–{max(w)}, в среднем {sum(w)//len(w)}; ошибок {len(errs)}")
        for e in errs[:15]:
            print("  ", e)
        bad += len(errs)
    sys.exit(1 if bad else 0)


def check_period(code, start, kind, count):
    """Неделя/месяц: нет одинаковых абзацев у разных знаков, нет пустых мест, соседние периоды различаются."""
    import sky, text
    L = text.lang(code)
    errs, words, prev = [], [], {}
    d = start
    for _ in range(count):
        if kind == "week":
            days = 7
        else:
            nm = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
            days = (nm - d).days
        E = sky.period_events(d, days, L["tz"])
        seen = {}
        for sg in sky.SIGNS:
            T = text.period_text(code, sg, E, kind)
            words.append(T["words"])
            parts = {"intro": T["intro"], "advice": T["advice"], "retro": T["retro"], **T["themes"]}
            for k, p in parts.items():
                if re.search(r"[{}]|None|\s\s", p):
                    errs.append(f"{d} {sg} {k}: пустое место: {p[:80]}")
                if k in ("intro", "love", "work", "money", "wellbeing"):
                    if p in seen:
                        errs.append(f"{d} {k}: одинаковый абзац у {seen[p]} и {sg}")
                    seen[p] = sg
                    if prev.get((sg, k)) == p:
                        errs.append(f"{d} {sg} {k}: тот же абзац, что в прошлом периоде")
                    prev[(sg, k)] = p
        d = d + dt.timedelta(days=days)
    return errs, words

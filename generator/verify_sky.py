"""Проверка расчётов неба против эфемерид NASA JPL DE421.

Берёт 30 случайных дат (2020–2035), сравнивает долготы Солнца, Луны и планет.
Порог по ТЗ: Луна > 1° — ошибка. Для остальных тел порог 0.1°.
Код возврата 1, если есть ошибка: ночная сборка останавливается.

Только для проверки: DE421 и skyfield в сам генератор не входят.
"""
import datetime as dt
import random
import sys

from skyfield.api import load_file, load
from skyfield.framelib import ecliptic_frame

import sky

TARGETS = {
    "sun": "sun", "moon": "moon", "mercury": "mercury", "venus": "venus",
    "mars": "mars barycenter", "jupiter": "jupiter barycenter",
    "saturn": "saturn barycenter", "uranus": "uranus barycenter",
    "neptune": "neptune barycenter", "pluto": "pluto barycenter",
}
LIMIT = {"moon": 1.0}
DEFAULT_LIMIT = 0.1


def main(n=30, seed=None):
    import glob, os, skyfield_data
    bsp = glob.glob(os.path.join(os.path.dirname(skyfield_data.__file__), "data", "de421.bsp"))[0]
    eph = load_file(bsp)
    ts = load.timescale()
    earth = eph["earth"]
    rnd = random.Random(seed)
    worst = {}
    errors = 0
    for _ in range(n):
        d = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(
            seconds=rnd.randrange(int(15 * 365.25 * 86400)))
        t = ts.from_datetime(d)
        for ours, theirs in TARGETS.items():
            lat, lon, _ = earth.at(t).observe(eph[theirs]).apparent().frame_latlon(ecliptic_frame)
            ref = lon.degrees % 360
            got = sky.longitude(ours, d)
            diff = abs(sky._diff(got, ref))
            worst[ours] = max(worst.get(ours, 0), diff)
            if diff > LIMIT.get(ours, DEFAULT_LIMIT):
                errors += 1
                print(f"ОШИБКА {d:%Y-%m-%d %H:%M} {ours}: {got:.4f} против {ref:.4f} (Δ {diff:.4f}°)")
    print(f"Проверено {n} дат × {len(TARGETS)} тел. Максимальное расхождение, угловые секунды:")
    for b, w in worst.items():
        print(f"  {b:8s} {w * 3600:8.1f}″")
    if errors:
        print(f"Найдено ошибок: {errors}. Сборка должна остановиться.")
        return 1
    print("OK: расчёты совпадают с JPL DE421.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

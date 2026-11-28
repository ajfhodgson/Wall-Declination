import csv
from datetime import datetime, timedelta, timezone
import math


def day_of_year(dt: datetime) -> int:
    return dt.timetuple().tm_yday


def is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def solar_position(dt_utc: datetime, lat_deg: float, lon_deg: float) -> tuple[float, float]:
    """
    Calculate (azimuth_deg, elevation_deg) for a UTC datetime, latitude (+N),
    and longitude (+E, -W) using NOAA solar position equations.
    Azimuth is measured clockwise from true North (0° = N, 90° = E, 180° = S, 270° = W).
    """
    days_in_year = 366.0 if is_leap_year(dt_utc.year) else 365.0
    doy = day_of_year(dt_utc)
    hour_utc = (
        dt_utc.hour
        + dt_utc.minute / 60.0
        + dt_utc.second / 3600.0
        + dt_utc.microsecond / 3_600_000_000.0
    )

    gamma = (2.0 * math.pi / days_in_year) * ((doy - 1) + (hour_utc - 12.0) / 24.0)

    eq_time = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.001480 * math.sin(3.0 * gamma)
    )

    tst = (hour_utc * 60.0 + eq_time + 4.0 * lon_deg) % 1440.0
    ha_deg = (tst / 4.0) - 180.0
    if ha_deg < -180.0:
        ha_deg += 360.0

    lat = math.radians(lat_deg)
    ha = math.radians(ha_deg)

    cos_zenith = (
        math.sin(lat) * math.sin(decl)
        + math.cos(lat) * math.cos(decl) * math.cos(ha)
    )
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    zenith = math.acos(cos_zenith)
    elevation_deg = 90.0 - math.degrees(zenith)

    sin_zenith = math.sin(zenith)
    if abs(sin_zenith) < 1e-12 or abs(math.cos(lat)) < 1e-12:
        azimuth_deg = 180.0 if lat_deg >= 0 else 0.0
    else:
        cos_az = (
            math.sin(decl) * math.cos(lat)
            - math.cos(decl) * math.sin(lat) * math.cos(ha)
        ) / sin_zenith
        cos_az = max(-1.0, min(1.0, cos_az))
        az = math.degrees(math.acos(cos_az))
        azimuth_deg = az if ha_deg <= 0.0 else (360.0 - az) % 360.0

    return azimuth_deg % 360.0, elevation_deg


def find_max_elevation_time(date_utc: datetime, lat_deg: float, lon_deg: float) -> tuple[datetime, float]:
    """Find the UTC time of highest solar elevation on date_utc."""
    start = datetime(date_utc.year, date_utc.month, date_utc.day, 0, 0, tzinfo=timezone.utc)
    best_t = start
    _, best_el = solar_position(start, lat_deg, lon_deg)

    for minute in range(1, 24 * 60 + 1):
        t = start + timedelta(minutes=minute)
        _, el = solar_position(t, lat_deg, lon_deg)
        if el > best_el:
            best_el = el
            best_t = t

    low = best_t - timedelta(minutes=1)
    high = best_t + timedelta(minutes=1)
    cur = low
    while cur <= high:
        _, el = solar_position(cur, lat_deg, lon_deg)
        if el > best_el:
            best_el = el
            best_t = cur
        cur += timedelta(seconds=1)

    return best_t, best_el


def find_morning_elevation_time(
    start_t: datetime, end_t: datetime, target_el: float, lat_deg: float, lon_deg: float
) -> datetime | None:
    """
    Find the morning UTC time between start_t and end_t when elevation rises
    through target_el (using bisection). Returns None if target_el is not reached.
    """
    _, el_start = solar_position(start_t, lat_deg, lon_deg)
    _, el_end = solar_position(end_t, lat_deg, lon_deg)

    if not (el_start <= target_el <= el_end):
        return None

    lo, hi = start_t, end_t
    for _ in range(40):
        mid = lo + (hi - lo) / 2
        _, el_mid = solar_position(mid, lat_deg, lon_deg)
        if el_mid < target_el:
            lo = mid
        else:
            hi = mid

    return lo + (hi - lo) / 2


def delta_azimuth_per_minute(t: datetime, lat_deg: float, lon_deg: float) -> tuple[float, float, float]:
    """
    Return (azimuth_at_t, elevation_at_t, delta_az_per_min) where
    delta_az_per_min = az(t + 1 min) - az(t), wrapped to [-180, 180].
    """
    az1, el1 = solar_position(t, lat_deg, lon_deg)
    az2, _ = solar_position(t + timedelta(minutes=1), lat_deg, lon_deg)
    delta_az = ((az2 - az1 + 180.0) % 360.0) - 180.0
    return az1, el1, delta_az


def main() -> None:
    lon = 0.0
    latitudes = [50.0, 55.0, 60.0]

    # Key astronomical dates (2026)
    dates = [
        ("Spring Equinox", datetime(2026, 3, 20, tzinfo=timezone.utc)),
        ("Summer Solstice", datetime(2026, 6, 21, tzinfo=timezone.utc)),
        ("Autumnal Equinox", datetime(2026, 9, 23, tzinfo=timezone.utc)),
        ("Winter Solstice", datetime(2026, 12, 21, tzinfo=timezone.utc)),
    ]

    sunrise_elevation = 0.0
    output_filename = "aziumth_rates.csv"

    rows = []
    for season_label, dt in dates:
        date_str = dt.strftime("%Y-%m-%d")
        for lat in latitudes:
            day_start = datetime(dt.year, dt.month, dt.day, 0, 0, tzinfo=timezone.utc)
            max_el_time, max_el = find_max_elevation_time(dt, lat, lon)

            # 1. Sunrise (elevation = 0°)
            sunrise_time = find_morning_elevation_time(day_start, max_el_time, sunrise_elevation, lat, lon)

            # 2. Halfway to highest elevation that day
            half_el = 0.5 * max_el
            search_start = sunrise_time if sunrise_time is not None else day_start
            half_el_time = find_morning_elevation_time(search_start, max_el_time, half_el, lat, lon)

            targets = [
                ("Sunrise", sunrise_time),
                ("Half Max Elev", half_el_time),
                ("Highest Elev", max_el_time),
            ]

            for event_name, t_event in targets:
                if t_event is None:
                    rows.append({
                        "date": date_str,
                        "season": season_label,
                        "latitude_deg": lat,
                        "event": event_name,
                        "time_utc": "",
                        "azimuth_deg": "",
                        "elevation_deg": "",
                        "delta_az_per_minute": "",
                        "delta_min_per_degree": "",
                    })
                    continue

                az, el, d_az = delta_azimuth_per_minute(t_event, lat, lon)
                d_min_per_deg = (1.0 / d_az) if abs(d_az) > 1e-12 else ""
                rows.append({
                    "date": date_str,
                    "season": season_label,
                    "latitude_deg": lat,
                    "event": event_name,
                    "time_utc": t_event.strftime("%H:%M:%S"),
                    "azimuth_deg": round(az, 4),
                    "elevation_deg": round(el, 4),
                    "delta_az_per_minute": round(d_az, 5),
                    "delta_min_per_degree": round(d_min_per_deg, 5) if d_min_per_deg != "" else "",
                })

    with open(output_filename, "w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "date",
            "season",
            "latitude_deg",
            "event",
            "time_utc",
            "azimuth_deg",
            "elevation_deg",
            "delta_az_per_minute",
            "delta_min_per_degree",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows to {output_filename}")


if __name__ == "__main__":
    main()
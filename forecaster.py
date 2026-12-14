#!/usr/bin/env python3
"""Disk Capacity Forecaster.

Reads historical server disk usage (CSV), fits a least-squares linear trend per
mount point, predicts when warning (85%) and critical (95%) thresholds will be
reached, and optionally sends a summary alert via LINE Messaging API.

Zero external dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class UsagePoint:
    recorded_on: date
    total_gb: float
    used_gb: float


@dataclass(frozen=True)
class VolumeForecast:
    mount_point: str
    latest_date: date
    total_gb: float
    used_gb: float
    used_pct: float
    daily_growth_gb: float
    days_to_warn: int | None
    days_to_crit: int | None
    status: str


def load_usage(csv_path: Path) -> dict[str, list[UsagePoint]]:
    volumes: dict[str, list[UsagePoint]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            volumes[row["mount_point"].strip()].append(
                UsagePoint(
                    recorded_on=date.fromisoformat(row["date"].strip()),
                    total_gb=float(row["total_gb"]),
                    used_gb=float(row["used_gb"]),
                )
            )
    for points in volumes.values():
        points.sort(key=lambda p: p.recorded_on)
    return dict(volumes)


def linear_slope_gb_per_day(points: list[UsagePoint]) -> float:
    """Compute ordinary least-squares slope (GB/day) across timestamps."""
    if len(points) < 2:
        return 0.0
    origin = points[0].recorded_on
    xs = [(p.recorded_on - origin).days for p in points]
    ys = [p.used_gb for p in points]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denom = sum((x - x_mean) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    numer = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    return numer / denom


def days_until_threshold(
    current_gb: float, target_gb: float, daily_growth_gb: float
) -> int | None:
    if current_gb >= target_gb:
        return 0
    if daily_growth_gb <= 0.001:
        return None
    return max(1, int(round((target_gb - current_gb) / daily_growth_gb)))


def evaluate_volume(
    mount_point: str,
    points: list[UsagePoint],
    warn_pct: float = 85.0,
    crit_pct: float = 95.0,
) -> VolumeForecast:
    latest = points[-1]
    used_pct = (latest.used_gb / latest.total_gb) * 100.0
    slope = linear_slope_gb_per_day(points)

    warn_gb = latest.total_gb * (warn_pct / 100.0)
    crit_gb = latest.total_gb * (crit_pct / 100.0)
    d_warn = days_until_threshold(latest.used_gb, warn_gb, slope)
    d_crit = days_until_threshold(latest.used_gb, crit_gb, slope)

    if used_pct >= crit_pct or (d_crit is not None and d_crit <= 14):
        status = "CRITICAL"
    elif used_pct >= warn_pct or (d_warn is not None and d_warn <= 30):
        status = "WARNING"
    else:
        status = "OK"

    return VolumeForecast(
        mount_point=mount_point,
        latest_date=latest.recorded_on,
        total_gb=latest.total_gb,
        used_gb=latest.used_gb,
        used_pct=used_pct,
        daily_growth_gb=slope,
        days_to_warn=d_warn,
        days_to_crit=d_crit,
        status=status,
    )


def format_report(forecasts: Iterable[VolumeForecast]) -> str:
    lines = ["=== Disk Capacity Forecast Report ==="]
    for fc in forecasts:
        if fc.days_to_crit is None:
            eta = "Stable"
        elif fc.days_to_crit == 0:
            eta = "THRESHOLD EXCEEDED"
        else:
            hit_date = fc.latest_date + timedelta(days=fc.days_to_crit)
            eta = f"~{fc.days_to_crit} days ({hit_date.isoformat()})"

        lines.append(
            f"[{fc.status:8}] {fc.mount_point:<16} "
            f"{fc.used_gb:6.1f}/{fc.total_gb:6.1f} GB ({fc.used_pct:5.1f}%) | "
            f"+{fc.daily_growth_gb:.2f} GB/day | 95% ETA: {eta}"
        )
    return "\n".join(lines)


def send_line_alert(message: str) -> None:
    token = os.getenv("LINE_CHANNEL_TOKEN", "").strip()
    target_id = os.getenv("LINE_TARGET_ID", "").strip()
    if not token or not target_id:
        raise RuntimeError(
            "LINE_CHANNEL_TOKEN and LINE_TARGET_ID must be set to send LINE alerts."
        )

    payload = json.dumps(
        {"to": target_id, "messages": [{"type": "text", "text": message}]}
    ).encode("utf-8")
    req = urllib.request.Request(
        url="https://api.line.me/v2/bot/message/push",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                raise RuntimeError(f"LINE API returned HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LINE API error {exc.code}: {body}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Forecast server disk exhaustion dates from historical CSV data."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path(__file__).with_name("sample_disk_usage.csv"),
        help="Path to historical disk usage CSV.",
    )
    parser.add_argument("--warn", type=float, default=85.0, help="Warning threshold %")
    parser.add_argument("--crit", type=float, default=95.0, help="Critical threshold %")
    parser.add_argument(
        "--notify-line",
        action="store_true",
        help="Send LINE Messaging API alert when any volume is WARNING or CRITICAL.",
    )
    args = parser.parse_args()

    volumes = load_usage(args.csv)
    forecasts = [
        evaluate_volume(mp, pts, warn_pct=args.warn, crit_pct=args.crit)
        for mp, pts in volumes.items()
    ]
    report = format_report(forecasts)
    print(report)

    if args.notify_line and any(f.status != "OK" for f in forecasts):
        send_line_alert(report)
        print("LINE alert sent successfully.")


if __name__ == "__main__":
    main()

# Disk Capacity Forecaster (Python)

A lightweight, zero-dependency Python CLI tool for **capacity planning and proactive disk monitoring**.  
Inspired by real-world hospital server operations: instead of waiting for a disk-full alert at 2 AM, it fits a linear growth trend per mount point and predicts when each volume will hit **85% (WARNING)** and **95% (CRITICAL)** so teams can plan storage expansion ahead of time.

## Features

- **Zero external dependencies** — runs on standard Python 3.9+ (`csv`, `datetime`, `urllib`).
- **Least-squares trend forecasting** — computes daily growth rate (`GB/day`) and estimated exhaustion date per mount point.
- **LINE Messaging API integration** — optional `--notify-line` flag sends proactive alerts only when a volume is `WARNING` or `CRITICAL`.

## Quick Start

```bash
python3 forecaster.py
```

### Sample Output

```text
=== Disk Capacity Forecast Report ===
[OK      ] /                 127.1/ 200.0 GB ( 63.5%) | +0.32 GB/day | 95% ETA: ~198 days (2027-06-29)
[WARNING ] /var/lib/mysql    404.0/ 500.0 GB ( 80.8%) | +2.22 GB/day | 95% ETA: ~32 days (2027-01-14)
[CRITICAL] /data/backups     906.0/1000.0 GB ( 90.6%) | +6.64 GB/day | 95% ETA: ~7 days (2026-12-20)
```

### Sending Alerts via LINE

```bash
export LINE_CHANNEL_TOKEN="your_token"
export LINE_TARGET_ID="your_user_or_group_id"
python3 forecaster.py --notify-line
```

## Disclaimer

All sample figures in `sample_disk_usage.csv` are synthetic dummy data created for demonstration purposes.

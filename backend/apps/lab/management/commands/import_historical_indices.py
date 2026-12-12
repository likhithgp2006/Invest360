import csv
from datetime import date, datetime
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

RAW_DIR = Path(settings.PROJECT_ROOT) / "data" / "raw"
HIST_DIR = Path(settings.PROJECT_ROOT) / "data" / "historical"
REJECTED_PATH = Path(settings.PROJECT_ROOT) / "data" / "rejected.csv"

DATE_FORMATS = ("%Y-%m-%d", "%d-%B-%Y", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y")


def _parse_date(raw: str) -> str | None:
    s = (raw or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_num(raw: str) -> float | None:
    s = (raw or "").replace(",", "").replace(" ", "").strip()
    if not s or s == "-":
        return None
    try:
        return float(s)
    except ValueError:
        return None


class Command(BaseCommand):
    help = "Import and validate raw NSE/BSE CSVs from /data/raw/ into /data/historical/."

    def handle(self, *args, **options):
        HIST_DIR.mkdir(parents=True, exist_ok=True)
        rejected_rows: list[list[str]] = []

        targets = [
            ("sensex_raw.csv", "SENSEX", "BSE SENSEX Index", "BSE"),
            ("nifty50_raw.csv", "NIFTY50", "NIFTY 50 Index", "NSE"),
        ]
        symbols_meta = []

        for raw_name, symbol, full_name, exchange in targets:
            raw_path = RAW_DIR / raw_name
            if not raw_path.is_file():
                self.stdout.write(self.style.WARNING(f"Skipping {raw_name} (not found in {RAW_DIR})."))
                continue

            valid_by_date: dict[str, dict[str, str]] = {}
            rejected_count = 0
            has_volume = False

            with raw_path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                # Normalize header names (strip spaces)
                reader.fieldnames = [h.strip() for h in (reader.fieldnames or [])]

                for idx, row in enumerate(reader, start=2):
                    clean_row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                    dt_iso = _parse_date(clean_row.get("Date", ""))
                    o = _parse_num(clean_row.get("Open", ""))
                    h = _parse_num(clean_row.get("High", ""))
                    l = _parse_num(clean_row.get("Low", ""))
                    c = _parse_num(clean_row.get("Close", ""))

                    vol_raw = clean_row.get("Shares Traded") or clean_row.get("Volume(Cr.)") or clean_row.get("Volume") or ""
                    vol_num = _parse_num(vol_raw)
                    if vol_num is not None:
                        has_volume = True
                        if "Volume(Cr.)" in clean_row:
                            vol_str = str(int(round(vol_num * 10_000_000)))
                        else:
                            vol_str = str(int(round(vol_num)))
                    else:
                        vol_str = ""

                    reason = ""
                    if not dt_iso:
                        reason = "Invalid date"
                    elif None in (o, h, l, c):
                        reason = "Missing OHLC number"
                    elif o <= 0 or h <= 0 or l <= 0 or c <= 0:
                        reason = "Zero or negative price"
                    elif h < l:
                        reason = "High < Low"
                    elif not (l <= o <= h) or not (l <= c <= h):
                        reason = "Open or Close outside [Low, High]"

                    if reason:
                        rejected_count += 1
                        rejected_rows.append([raw_name, str(idx), reason, json.dumps(clean_row)])
                        continue

                    # Deduplicate by date (keep first occurrence)
                    if dt_iso not in valid_by_date:
                        valid_by_date[dt_iso] = {
                            "date": dt_iso,
                            "open": f"{o:.2f}",
                            "high": f"{h:.2f}",
                            "low": f"{l:.2f}",
                            "close": f"{c:.2f}",
                            "volume": vol_str,
                        }

            sorted_dates = sorted(valid_by_date.keys())
            out_path = HIST_DIR / f"{symbol}.csv"
            with out_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=["date", "open", "high", "low", "close", "volume"])
                writer.writeheader()
                for d in sorted_dates:
                    writer.writerow(valid_by_date[d])

            gaps = []
            for i in range(1, len(sorted_dates)):
                d0 = date.fromisoformat(sorted_dates[i - 1])
                d1 = date.fromisoformat(sorted_dates[i])
                if (d1 - d0).days > 5:
                    gaps.append(f"{sorted_dates[i - 1]} -> {sorted_dates[i]} ({(d1 - d0).days}d)")

            symbols_meta.append(
                {
                    "symbol": symbol,
                    "name": full_name,
                    "exchange": exchange,
                    "type": "index",
                    "asset_type": "index",
                    "has_volume": has_volume,
                    "volume_note": "" if has_volume else "no volume",
                    "file": f"{symbol}.csv",
                }
            )

            first_dt = sorted_dates[0] if sorted_dates else "—"
            last_dt = sorted_dates[-1] if sorted_dates else "—"
            self.stdout.write(
                f"[{symbol}] imported={len(sorted_dates)}, rejected={rejected_count}, "
                f"range={first_dt}..{last_dt}, gaps>5d={gaps or 'none'}"
            )

        with REJECTED_PATH.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["source_file", "row_number", "reason", "raw_row"])
            w.writerows(rejected_rows)

        if symbols_meta:
            (HIST_DIR / "symbols.json").write_text(json.dumps(symbols_meta, indent=2), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS("Historical index import complete."))

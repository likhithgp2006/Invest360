"""
Pandas-powered CSV & Excel statement importer for real broker holdings and tradebooks.
No sample or fake data is ever generated.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
from typing import Any, Optional

from django.db import transaction
from django.utils import timezone
import pandas as pd

from apps.brokers.models import BrokerAccount
from apps.brokers.sector_map import resolve_sector
from .models import Holding, StockPrice, Transaction
from .snapshots import create_portfolio_snapshot

# Common column aliases across Indian broker statements (Zerodha, Groww, Upstox, CAMS)
HOLDING_ALIASES = {
    "symbol": ["symbol", "tradingsymbol", "trading_symbol", "scrip", "stock", "instrument", "security", "scheme_name", "scheme", "fund_name"],
    "company": ["company", "company_name", "name", "stock_name", "scheme", "scheme_name", "security_name", "fund_name"],
    "isin": ["isin", "isin_code"],
    "exchange": ["exchange", "exch"],
    "sector": ["sector", "industry", "category"],
    "quantity": ["quantity", "qty", "units", "net_qty", "available_qty"],
    "average_price": ["average_price", "avg_price", "avg_cost", "buy_avg", "buy_price", "cost_price", "purchase_price"],
    "last_price": ["last_price", "ltp", "closing_price", "current_price", "nav", "market_price", "current_nav"],
    "asset_type": ["asset_type", "type", "instrument_type"],
    "folio_number": ["folio", "folio_number", "folio_no"],
    "mf_category": ["mf_category", "scheme_category", "sub_category"],
    "plan_type": ["plan_type", "plan"],
    "amc": ["amc", "fund_house"],
}

TRADE_ALIASES = {
    "symbol": ["symbol", "tradingsymbol", "trading_symbol", "scrip", "stock", "instrument"],
    "company": ["company", "company_name", "name", "stock_name"],
    "isin": ["isin", "isin_code"],
    "exchange": ["exchange", "exch"],
    "tx_type": ["tx_type", "transaction_type", "trade_type", "type", "side", "buy_sell"],
    "quantity": ["quantity", "qty", "units", "filled_qty"],
    "price": ["price", "trade_price", "avg_price", "execution_price", "rate"],
    "executed_at": ["executed_at", "trade_date", "order_execution_time", "date", "timestamp"],
    "trade_id": ["trade_id", "order_id", "id", "ref_no"],
}


def _normalize_col(col: str) -> str:
    return str(col).strip().lower().replace(" ", "_").replace("-", "_").replace(".", "")


def _read_dataframe(file_obj) -> pd.DataFrame:
    filename = (getattr(file_obj, "name", "") or "").lower()
    raw_bytes = file_obj.read()
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    buf = io.BytesIO(raw_bytes)
    if filename.endswith((".xlsx", ".xls")):
        df = pd.read_excel(buf)
    else:
        df = pd.read_csv(buf)

    df = df.dropna(how="all")
    if df.empty:
        raise ValueError("No data rows found in the uploaded statement.")
    return df


def _resolve_columns(
    df_columns: list[str],
    aliases: dict[str, list[str]],
    user_mapping: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    normalized_to_actual = {_normalize_col(c): c for c in df_columns}
    resolved: dict[str, str] = {}

    if user_mapping:
        for target_field, source_col in user_mapping.items():
            if source_col and source_col in df_columns:
                resolved[target_field] = source_col
            elif source_col and _normalize_col(source_col) in normalized_to_actual:
                resolved[target_field] = normalized_to_actual[_normalize_col(source_col)]

    for field, candidates in aliases.items():
        if field in resolved:
            continue
        for alias in candidates:
            if alias in normalized_to_actual:
                resolved[field] = normalized_to_actual[alias]
                break
    return resolved


def _parse_decimal(val: Any) -> Optional[Decimal]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip().replace(",", "").replace("₹", "").replace("INR", "").strip()
    if not s or s.lower() in ("nan", "none", "null", "-", "na", "n/a"):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _parse_datetime(val: Any) -> datetime:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return timezone.now()
    if isinstance(val, datetime):
        return timezone.make_aware(val) if timezone.is_naive(val) else val
    parsed = pd.to_datetime(val, errors="coerce")
    if pd.isna(parsed):
        return timezone.now()
    dt = parsed.to_pydatetime()
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def import_statement_file(
    user,
    account: BrokerAccount,
    file_obj,
    import_mode: str = "holdings",
    column_mapping: Optional[dict[str, str]] = None,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """
    Parse and import a real CSV or Excel statement into Holdings or Transactions.
    """
    df = _read_dataframe(file_obj)
    df_columns = list(df.columns)
    now = timezone.now()

    if import_mode == "transactions":
        col_map = _resolve_columns(df_columns, TRADE_ALIASES, column_mapping)
        required = ("symbol", "tx_type", "quantity", "price")
        missing = [r for r in required if r not in col_map]
        if missing:
            raise ValueError(f"Missing required columns for tradebook import: {', '.join(missing)}")

        created_count = 0
        errors: list[str] = []
        with transaction.atomic():
            for idx, row in df.iterrows():
                row_num = int(idx) + 2
                symbol = str(row.get(col_map["symbol"], "")).strip().upper()
                tx_type = str(row.get(col_map["tx_type"], "")).strip().upper()
                if tx_type in ("B", "BUY", "PURCHASE"):
                    tx_type = "BUY"
                elif tx_type in ("S", "SELL", "REDEEM", "REDEMPTION"):
                    tx_type = "SELL"
                elif tx_type not in ("DIVIDEND", "SPLIT", "BONUS"):
                    errors.append(f"Row {row_num}: Unsupported transaction type '{tx_type}'.")
                    continue

                qty = _parse_decimal(row.get(col_map["quantity"]))
                price = _parse_decimal(row.get(col_map["price"]))
                if not symbol or qty is None or qty <= 0 or price is None or price < 0:
                    errors.append(f"Row {row_num}: Invalid symbol, quantity, or price.")
                    continue

                isin = str(row.get(col_map["isin"], "")).strip().upper() if "isin" in col_map else ""
                if isin == "NAN":
                    isin = ""
                company = (
                    str(row.get(col_map["company"], symbol)).strip()
                    if "company" in col_map
                    else symbol
                )
                if not company or company.lower() == "nan":
                    company = symbol
                exchange = (
                    str(row.get(col_map["exchange"], "NSE")).strip().upper()
                    if "exchange" in col_map
                    else "NSE"
                )
                if not exchange or exchange == "NAN":
                    exchange = "NSE"
                executed_at = (
                    _parse_datetime(row.get(col_map["executed_at"]))
                    if "executed_at" in col_map
                    else now
                )
                trade_id = (
                    str(row.get(col_map["trade_id"], "")).strip()
                    if "trade_id" in col_map
                    else ""
                )
                if trade_id.lower() == "nan":
                    trade_id = ""

                Transaction.objects.create(
                    user=user,
                    broker_account=account,
                    external_trade_id=trade_id,
                    symbol=symbol,
                    isin=isin,
                    exchange=exchange,
                    company=company,
                    sector=resolve_sector(isin=isin, symbol=symbol),
                    tx_type=tx_type,
                    quantity=qty,
                    price=price,
                    total_amount=(qty * price).quantize(Decimal("0.01")),
                    executed_at=executed_at,
                    source="csv_import",
                    is_confirmed=True,
                    notes="Imported from statement",
                )
                created_count += 1

        account.last_synced_at = now
        account.save(update_fields=["last_synced_at", "updated_at"])
        return {
            "mode": "transactions",
            "imported_count": created_count,
            "skipped_count": len(errors),
            "errors": errors[:25],
        }

    # Holdings import
    col_map = _resolve_columns(df_columns, HOLDING_ALIASES, column_mapping)
    required = ("symbol", "quantity", "average_price")
    missing = [r for r in required if r not in col_map]
    if missing:
        raise ValueError(f"Missing required columns for holdings import: {', '.join(missing)}")

    imported_count = 0
    errors = []
    with transaction.atomic():
        if replace_existing:
            Holding.objects.filter(broker_account=account, source_kind="csv_import").delete()

        for idx, row in df.iterrows():
            row_num = int(idx) + 2
            symbol = str(row.get(col_map["symbol"], "")).strip().upper()
            qty = _parse_decimal(row.get(col_map["quantity"]))
            avg_price = _parse_decimal(row.get(col_map["average_price"]))

            if not symbol or symbol == "NAN" or qty is None or qty <= 0 or avg_price is None or avg_price < 0:
                errors.append(f"Row {row_num}: Invalid symbol, quantity, or average price.")
                continue

            isin = str(row.get(col_map["isin"], "")).strip().upper() if "isin" in col_map else ""
            if isin == "NAN":
                isin = ""
            company = (
                str(row.get(col_map["company"], symbol)).strip()
                if "company" in col_map
                else symbol
            )
            if not company or company.lower() == "nan":
                company = symbol
            exchange = (
                str(row.get(col_map["exchange"], "NSE")).strip().upper()
                if "exchange" in col_map
                else "NSE"
            )
            if not exchange or exchange == "NAN":
                exchange = "NSE"
            explicit_sector = (
                str(row.get(col_map["sector"], "")).strip()
                if "sector" in col_map
                else ""
            )
            if explicit_sector.lower() == "nan":
                explicit_sector = ""
            sector = resolve_sector(isin=isin, symbol=symbol, explicit_sector=explicit_sector)

            last_price = _parse_decimal(row.get(col_map["last_price"])) if "last_price" in col_map else None
            raw_asset_type = (
                str(row.get(col_map["asset_type"], "")).strip().lower()
                if "asset_type" in col_map
                else ""
            )
            if import_mode == "mutual_funds":
                asset_type = "mutual_fund"
                if sector == "Unclassified":
                    sector = "Mutual Fund"
            elif "mutual" in raw_asset_type or raw_asset_type == "mf":
                asset_type = "mutual_fund"
            elif "etf" in raw_asset_type or symbol.endswith("BEES"):
                asset_type = "etf"
            elif raw_asset_type in ("equity", "mutual_fund", "etf", "other"):
                asset_type = raw_asset_type
            else:
                asset_type = "equity"

            folio_no = str(row.get(col_map["folio_number"], "")).strip() if "folio_number" in col_map else ""
            if folio_no.lower() == "nan":
                folio_no = ""
            mf_cat = str(row.get(col_map["mf_category"], "")).strip() if "mf_category" in col_map else ""
            if mf_cat.lower() == "nan":
                mf_cat = ""
            plan_tp = str(row.get(col_map["plan_type"], "")).strip() if "plan_type" in col_map else ""
            if plan_tp.lower() == "nan":
                plan_tp = ""
            amc_name = str(row.get(col_map["amc"], "")).strip() if "amc" in col_map else ""
            if amc_name.lower() == "nan":
                amc_name = ""

            if asset_type == "mutual_fund":
                from .cas_parser import _infer_mf_metadata
                inf_cat, inf_plan, inf_amc = _infer_mf_metadata(company)
                mf_cat = mf_cat or inf_cat
                plan_tp = plan_tp or inf_plan
                amc_name = amc_name or inf_amc
                if last_price is None:
                    from .amfi_nav import lookup_amfi_nav
                    amfi_px, _amfi_dt = lookup_amfi_nav(isin=isin, scheme_name=company)
                    if amfi_px is not None:
                        last_price = amfi_px

            holding, _created = Holding.objects.update_or_create(
                user=user,
                broker_account=account,
                symbol=symbol,
                exchange=exchange,
                source_kind="csv_import",
                defaults={
                    "isin": isin,
                    "company": company,
                    "sector": sector,
                    "asset_type": asset_type,
                    "quantity": qty,
                    "average_price": avg_price,
                    "last_price": last_price,
                    "price_timestamp": now if last_price is not None else None,
                    "folio_number": folio_no,
                    "mf_category": mf_cat,
                    "plan_type": plan_tp,
                    "amc": amc_name,
                },
            )
            if last_price is not None:
                StockPrice.objects.create(
                    symbol=symbol,
                    isin=isin,
                    exchange=exchange,
                    price=last_price,
                    recorded_at=now,
                )
            imported_count += 1

        account.last_synced_at = now
        account.save(update_fields=["last_synced_at", "updated_at"])
        create_portfolio_snapshot(user)

    return {
        "mode": "holdings",
        "imported_count": imported_count,
        "skipped_count": len(errors),
        "errors": errors[:25],
    }

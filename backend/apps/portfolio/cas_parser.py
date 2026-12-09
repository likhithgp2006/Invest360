"""
Consolidated Account Statement (CAS) PDF parser for CAMS / KFintech / MFCentral PDFs.
Supports password-protected PDFs using the password ONLY in memory (never stored or logged).
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
import re
from typing import Any, Optional

from django.db import transaction
from django.utils import timezone
import pdfplumber

from apps.brokers.models import BrokerAccount
from .amfi_nav import lookup_amfi_nav
from .models import Holding, Transaction
from .snapshots import create_portfolio_snapshot

ISIN_RE = re.compile(r"\b(INF[A-Z0-9]{9})\b")
FOLIO_RE = re.compile(r"Folio\s*No\.?\s*[:\-]?\s*([A-Za-z0-9/.\-]+)", re.IGNORECASE)
CLOSING_UNITS_RE = re.compile(
    r"Closing\s+Unit\s+Balance\s*[:\-]?\s*([\d,]+\.\d+|[\d,]+)", re.IGNORECASE
)
NAV_RE = re.compile(r"NAV\s+on\s+[^:]+:\s*INR\s*([\d,]+\.\d+|[\d,]+)", re.IGNORECASE)
COST_RE = re.compile(r"Total\s+Cost\s+Value\s*[:\-]?\s*([\d,]+\.\d+|[\d,]+)", re.IGNORECASE)
TX_LINE_RE = re.compile(
    r"^(\d{2}-[A-Za-z]{3}-\d{4})\s+(.+?)\s+([-+]?[\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)"
)


def _dec(raw: str, default: Optional[Decimal] = None) -> Optional[Decimal]:
    if not raw:
        return default
    try:
        return Decimal(raw.replace(",", "").strip())
    except InvalidOperation:
        return default


def _infer_mf_metadata(scheme_name: str) -> tuple[str, str, str]:
    upper = (scheme_name or "").upper()
    if "ELSS" in upper or "TAX SAVER" in upper:
        cat = "ELSS"
    elif "NIFTY" in upper or "SENSEX" in upper or "INDEX" in upper:
        cat = "Index"
    elif any(k in upper for k in ("LIQUID", "DEBT", "GILT", "BOND", "OVERNIGHT", "TREASURY", "CORPORATE")):
        cat = "Debt"
    elif any(k in upper for k in ("HYBRID", "BALANCED", "ARBITRAGE", "EQUITY SAVINGS")):
        cat = "Hybrid"
    else:
        cat = "Equity"

    plan = "Direct" if "DIRECT" in upper else ("Regular" if "REGULAR" in upper else "")
    amc = scheme_name.split()[0] if scheme_name else ""
    return cat, plan, amc


def parse_cas_pdf_and_import(
    user,
    account: BrokerAccount,
    file_obj,
    pdf_password: str = "",
) -> dict[str, Any]:
    """
    Parse a CAMS/KFintech/MFCentral CAS PDF in memory and persist normalized
    mutual fund holdings and transactions for `user` under `account`.
    """
    raw_bytes = file_obj.read()
    if not raw_bytes:
        raise ValueError("Uploaded CAS PDF is empty.")

    buf = io.BytesIO(raw_bytes)
    text_pages: list[str] = []
    try:
        with pdfplumber.open(buf, password=pdf_password or None) as pdf:
            for page in pdf.pages:
                txt = page.extract_text() or ""
                if txt:
                    text_pages.append(txt)
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg or "encrypted" in msg:
            raise ValueError("Unable to open CAS PDF. Please check your PDF password.") from exc
        raise ValueError(f"Failed to read CAS PDF: {exc}") from exc

    full_text = "\n".join(text_pages)
    if not full_text.strip():
        raise ValueError("No readable text found in CAS PDF.")

    now = timezone.now()
    current_folio = ""
    current_scheme = ""
    current_isin = ""
    pending_txs: list[dict[str, Any]] = []
    parsed_holdings: list[dict[str, Any]] = []

    for raw_line in full_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        folio_m = FOLIO_RE.search(line)
        if folio_m:
            current_folio = folio_m.group(1).strip()

        isin_m = ISIN_RE.search(line)
        if isin_m:
            current_isin = isin_m.group(1).upper()
            # Scheme name usually precedes ISIN on the same line
            before_isin = line[: isin_m.start()].strip(" -:|")
            if before_isin and len(before_isin) > 4:
                current_scheme = before_isin

        tx_m = TX_LINE_RE.match(line)
        if tx_m and current_scheme:
            dt_str, desc, amt_str, units_str, price_str = tx_m.groups()
            units_val = _dec(units_str)
            price_val = _dec(price_str)
            amt_val = _dec(amt_str)
            if units_val is not None and price_val is not None:
                desc_u = desc.upper()
                tx_type = "SELL" if ("REDEMPTION" in desc_u or "SWITCH OUT" in desc_u or units_val < 0) else "BUY"
                is_sip = "SIP" in desc_u or "SYSTEMATIC" in desc_u
                try:
                    exec_dt = timezone.make_aware(
                        datetime.strptime(dt_str, "%d-%b-%Y"), timezone.get_current_timezone()
                    )
                except ValueError:
                    exec_dt = now
                pending_txs.append(
                    {
                        "symbol": current_isin or current_scheme[:32].upper(),
                        "isin": current_isin,
                        "company": current_scheme,
                        "tx_type": tx_type,
                        "quantity": abs(units_val),
                        "price": price_val,
                        "total_amount": abs(amt_val) if amt_val is not None else abs(units_val * price_val),
                        "executed_at": exec_dt,
                        "notes": f"{'SIP' if is_sip else 'Lump-sum'} · Folio {current_folio}" if current_folio else ("SIP" if is_sip else "Lump-sum"),
                    }
                )

        units_m = CLOSING_UNITS_RE.search(line)
        if units_m and (current_scheme or current_isin):
            qty = _dec(units_m.group(1), Decimal("0"))
            if qty and qty > 0:
                nav_m = NAV_RE.search(line)
                cost_m = COST_RE.search(line)
                cur_nav = _dec(nav_m.group(1)) if nav_m else None
                cost_val = _dec(cost_m.group(1)) if cost_m else None
                avg_nav = (cost_val / qty).quantize(Decimal("0.0001")) if (cost_val and qty > 0) else (cur_nav or Decimal("0"))
                parsed_holdings.append(
                    {
                        "isin": current_isin,
                        "symbol": current_isin or current_scheme[:32].upper(),
                        "company": current_scheme or current_isin,
                        "folio_number": current_folio,
                        "quantity": qty,
                        "average_price": avg_nav,
                        "last_price": cur_nav,
                    }
                )

    if not parsed_holdings and not pending_txs:
        raise ValueError(
            "Could not detect CAMS/KFintech CAS schemes in this PDF. Try exporting a CSV/Excel Mutual Funds statement instead."
        )

    imported_holdings = 0
    imported_txs = 0
    with transaction.atomic():
        for h in parsed_holdings:
            nav = h["last_price"]
            nav_ts = now if nav is not None else None
            if nav is None:
                amfi_nav, amfi_dt = lookup_amfi_nav(isin=h["isin"], scheme_name=h["company"])
                if amfi_nav is not None:
                    nav = amfi_nav
                    nav_ts = amfi_dt or now

            cat, plan, amc = _infer_mf_metadata(h["company"])
            Holding.objects.update_or_create(
                user=user,
                broker_account=account,
                symbol=h["symbol"],
                exchange="MF",
                source_kind="csv_import",
                defaults={
                    "isin": h["isin"],
                    "company": h["company"],
                    "sector": f"Mutual Fund - {cat}",
                    "asset_type": "mutual_fund",
                    "quantity": h["quantity"],
                    "average_price": h["average_price"],
                    "last_price": nav,
                    "price_timestamp": nav_ts,
                    "folio_number": h["folio_number"],
                    "mf_category": cat,
                    "plan_type": plan,
                    "amc": amc,
                },
            )
            imported_holdings += 1

        for t in pending_txs:
            Transaction.objects.create(
                user=user,
                broker_account=account,
                symbol=t["symbol"],
                isin=t["isin"],
                exchange="MF",
                company=t["company"],
                sector="Mutual Fund",
                tx_type=t["tx_type"],
                quantity=t["quantity"],
                price=t["price"],
                total_amount=t["total_amount"],
                executed_at=t["executed_at"],
                source="csv_import",
                is_confirmed=True,
                notes=t["notes"],
            )
            imported_txs += 1

        account.last_synced_at = now
        account.connection_type = "cas_upload"
        account.save(update_fields=["last_synced_at", "connection_type", "updated_at"])
        create_portfolio_snapshot(user)

    return {
        "mode": "cas_pdf",
        "imported_count": imported_holdings,
        "transactions_imported": imported_txs,
        "skipped_count": 0,
        "errors": [],
    }

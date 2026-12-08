"""
Real NSE/BSE ISIN and ticker sector mapping table.
Returns 'Unclassified' whenever a security is not in the verified mapping table.
"""

SYMBOL_SECTOR_MAP = {
    # Banking & Financial Services
    "HDFCBANK": "Banking & Financial Services",
    "ICICIBANK": "Banking & Financial Services",
    "SBIN": "Banking & Financial Services",
    "KOTAKBANK": "Banking & Financial Services",
    "AXISBANK": "Banking & Financial Services",
    "INDUSINDBK": "Banking & Financial Services",
    "BAJFINANCE": "Banking & Financial Services",
    "BAJAJFINSV": "Banking & Financial Services",
    "SBILIFE": "Banking & Financial Services",
    "HDFCLIFE": "Banking & Financial Services",
    "JIOFIN": "Banking & Financial Services",
    "BANKBARODA": "Banking & Financial Services",
    "PNB": "Banking & Financial Services",
    "SHRIRAMFIN": "Banking & Financial Services",
    # Information Technology
    "TCS": "Information Technology",
    "INFY": "Information Technology",
    "WIPRO": "Information Technology",
    "HCLTECH": "Information Technology",
    "TECHM": "Information Technology",
    "LTIM": "Information Technology",
    "PERSISTENT": "Information Technology",
    "COFORGE": "Information Technology",
    "KPITTECH": "Information Technology",
    "TATAELXSI": "Information Technology",
    # Oil, Gas & Energy
    "RELIANCE": "Oil, Gas & Energy",
    "ONGC": "Oil, Gas & Energy",
    "NTPC": "Power & Utilities",
    "POWERGRID": "Power & Utilities",
    "TATAPOWER": "Power & Utilities",
    "COALINDIA": "Metals & Mining",
    "BPCL": "Oil, Gas & Energy",
    "IOC": "Oil, Gas & Energy",
    "GAIL": "Oil, Gas & Energy",
    # FMCG & Consumer
    "HINDUNILVR": "FMCG",
    "ITC": "FMCG",
    "NESTLEIND": "FMCG",
    "BRITANNIA": "FMCG",
    "TATACONSUM": "FMCG",
    "DABUR": "FMCG",
    "MARICO": "FMCG",
    "VBL": "FMCG",
    "TITAN": "Consumer Discretionary",
    "ASIANPAINT": "Consumer Discretionary",
    "TRENT": "Consumer Discretionary",
    "ZOMATO": "Consumer Discretionary",
    "ETERNAL": "Consumer Discretionary",
    # Automobile & Auto Ancillaries
    "MARUTI": "Automobile",
    "TATAMOTORS": "Automobile",
    "M&M": "Automobile",
    "BAJAJ-AUTO": "Automobile",
    "EICHERMOT": "Automobile",
    "HEROMOTOCO": "Automobile",
    # Pharmaceuticals & Healthcare
    "SUNPHARMA": "Healthcare & Pharma",
    "DRREDDY": "Healthcare & Pharma",
    "CIPLA": "Healthcare & Pharma",
    "DIVISLAB": "Healthcare & Pharma",
    "APOLLOHOSP": "Healthcare & Pharma",
    "LUPIN": "Healthcare & Pharma",
    # Infrastructure, Capital Goods & Industrials
    "LT": "Infrastructure & Capital Goods",
    "ADANIPORTS": "Infrastructure & Capital Goods",
    "ADANIENT": "Conglomerate",
    "HAL": "Aerospace & Defence",
    "BEL": "Aerospace & Defence",
    "SIEMENS": "Infrastructure & Capital Goods",
    "ABB": "Infrastructure & Capital Goods",
    "ULTRACEMCO": "Cement & Construction",
    "GRASIM": "Cement & Construction",
    # Telecom
    "BHARTIARTL": "Telecommunications",
    # Metals
    "TATASTEEL": "Metals & Mining",
    "JSWSTEEL": "Metals & Mining",
    "HINDALCO": "Metals & Mining",
    # ETFs & Index Funds
    "NIFTYBEES": "Index ETF",
    "BANKBEES": "Sectoral ETF",
    "GOLDBEES": "Commodity ETF",
    "JUNIORBEES": "Index ETF",
    "LIQUIDBEES": "Debt / Liquid ETF",
    "MID150BEES": "Index ETF",
}

ISIN_SECTOR_MAP = {
    "INE040A01034": "Banking & Financial Services",  # HDFCBANK
    "INE090A01021": "Banking & Financial Services",  # ICICIBANK
    "INE062A01020": "Banking & Financial Services",  # SBIN
    "INE237A01028": "Banking & Financial Services",  # KOTAKBANK
    "INE238A01034": "Banking & Financial Services",  # AXISBANK
    "INE296A01024": "Banking & Financial Services",  # BAJFINANCE
    "INE467B01029": "Information Technology",        # TCS
    "INE009A01021": "Information Technology",        # INFY
    "INE075A01022": "Information Technology",        # WIPRO
    "INE860A01027": "Information Technology",        # HCLTECH
    "INE669C01036": "Information Technology",        # TECHM
    "INE002A01018": "Oil, Gas & Energy",             # RELIANCE
    "INE213A01029": "Oil, Gas & Energy",             # ONGC
    "INE733E01010": "Power & Utilities",             # NTPC
    "INE752E01010": "Power & Utilities",             # POWERGRID
    "INE030A01027": "FMCG",                          # HINDUNILVR
    "INE154A01025": "FMCG",                          # ITC
    "INE585B01010": "Automobile",                    # MARUTI
    "INE155A01022": "Automobile",                    # TATAMOTORS
    "INE101A01026": "Automobile",                    # M&M
    "INE044A01036": "Healthcare & Pharma",           # SUNPHARMA
    "INE089A01023": "Healthcare & Pharma",           # DRREDDY
    "INE059A01026": "Healthcare & Pharma",           # CIPLA
    "INE018A01030": "Infrastructure & Capital Goods",# LT
    "INE397D01024": "Telecommunications",            # BHARTIARTL
    "INE081A01020": "Metals & Mining",               # TATASTEEL
    "INE019A01038": "Metals & Mining",               # JSWSTEEL
    "INE021A01026": "Consumer Discretionary",        # ASIANPAINT
    "INE280A01028": "Consumer Discretionary",        # TITAN
    "INF204KB14I2": "Index ETF",                     # NIFTYBEES
}


def resolve_sector(isin: str = "", symbol: str = "", explicit_sector: str = "") -> str:
    """Resolve sector from verified ISIN/symbol tables or explicit value; else 'Unclassified'."""
    if explicit_sector and explicit_sector.strip() and explicit_sector.strip().lower() != "unknown":
        return explicit_sector.strip()
    clean_isin = (isin or "").strip().upper()
    if clean_isin and clean_isin in ISIN_SECTOR_MAP:
        return ISIN_SECTOR_MAP[clean_isin]
    clean_sym = (symbol or "").strip().upper()
    if clean_sym:
        # Strip exchange suffixes like -EQ or .NS
        base_sym = clean_sym.replace(".NS", "").replace(".BO", "").removesuffix("-EQ")
        if base_sym in SYMBOL_SECTOR_MAP:
            return SYMBOL_SECTOR_MAP[base_sym]
    return "Unclassified"

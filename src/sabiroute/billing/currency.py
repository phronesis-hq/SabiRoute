"""G-WP-05B: ISO 4217 currency metadata (codes and minor-unit exponents).

Only metadata lives here; no currency list is a provider allowlist. Provider
entitlement and the enabled catalogue come from deployment configuration.
"""

from __future__ import annotations

#: ISO 4217 fiat currencies current at 2026-12. Fund units, metals and
#: testing/no-currency codes are excluded: they are never presentment money.
ISO_4217_CODES: frozenset[str] = frozenset(
    """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB
    BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUC CUP CVE CZK DJF DKK
    DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG
    HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT
    LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR
    MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB
    RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS
    TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XOF
    XCD XCG XPF YER ZAR ZMW ZWG
    """.split()
)

#: Non-default ISO 4217 exponents. Everything else in ``ISO_4217_CODES`` is 2.
_MINOR_UNIT_OVERRIDES: dict[str, int] = {
    **dict.fromkeys(
        (
            "BIF",
            "CLP",
            "DJF",
            "GNF",
            "ISK",
            "JPY",
            "KMF",
            "KRW",
            "PYG",
            "RWF",
            "UGX",
            "VND",
            "VUV",
            "XAF",
            "XOF",
            "XPF",
        ),
        0,
    ),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
    "CLF": 4,
}


def is_iso_currency(code: object) -> bool:
    return isinstance(code, str) and code in ISO_4217_CODES


def minor_units(code: str) -> int | None:
    """ISO 4217 exponent for ``code``; ``None`` when the code is unknown."""
    if code not in ISO_4217_CODES:
        return None
    return _MINOR_UNIT_OVERRIDES.get(code, 2)

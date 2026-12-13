"""Phase 58 (D13 cloud account plane): governed multi-key issuance.

Off by default (``CloudAccountSettings.enabled=False``): no behaviour
changes until an operator enables it. Modes: ``byok`` (tenant's own
provider keys), ``aggregator`` (gateway-held upstream keys), ``credits``
(prepaid wallet debited at provider cost — see phase 59 billing).
"""

from .accounts import AccountMode, CloudAccount, CloudAccountStore, cloud_enabled

__all__ = ["AccountMode", "CloudAccount", "CloudAccountStore", "cloud_enabled"]

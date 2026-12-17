"""SEC-04: a provider ``api_base`` cannot point at the host's own metadata.

The gateway dials ``api_base`` on every request, so an unvalidated value is a
server-side request forgery surface. These cases pin the scheme rule and the
addresses that are never a provider.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sabiroute.config.models import LiteLLMParams


def _params(api_base: str) -> LiteLLMParams:
    return LiteLLMParams(model="openai/gpt-4o-mini", api_base=api_base)


@pytest.mark.parametrize(
    "api_base",
    [
        "https://api.openai.com/v1",
        "http://127.0.0.1:4000/v1",
        "https://api.example.com/v1",
    ],
)
def test_ordinary_provider_urls_are_accepted(api_base: str) -> None:
    assert _params(api_base).api_base == api_base


def test_absent_api_base_stays_absent() -> None:
    assert LiteLLMParams(model="openai/gpt-4o-mini").api_base is None


@pytest.mark.parametrize(
    "api_base", ["file:///etc/passwd", "ftp://example.com/x", "example.com/v1"]
)
def test_non_http_scheme_is_refused(api_base: str) -> None:
    with pytest.raises(ValidationError) as caught:
        _params(api_base)
    assert "http or https" in str(caught.value)


@pytest.mark.parametrize(
    "api_base",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.1.1/v1",
        "http://100.100.100.200/latest/meta-data/",
        "http://[fd00:ec2::254]/latest/meta-data/",
        "http://[fe80::1]/v1",
    ],
)
def test_link_local_and_metadata_addresses_are_refused(api_base: str) -> None:
    with pytest.raises(ValidationError) as caught:
        _params(api_base)
    assert "link-local or metadata" in str(caught.value)


@pytest.mark.parametrize(
    "api_base",
    [
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://instance-data/latest/",
    ],
)
def test_metadata_hostnames_are_refused(api_base: str) -> None:
    with pytest.raises(ValidationError) as caught:
        _params(api_base)
    assert "cloud metadata host" in str(caught.value)


def test_blank_api_base_is_refused() -> None:
    with pytest.raises(ValidationError) as caught:
        _params("   ")
    assert "must not be blank" in str(caught.value)

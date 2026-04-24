"""
sap_client.py — Reusable async HTTP client for SAP S/4HANA OData V2 services.

This module provides:
  - A custom exception hierarchy for SAP-specific HTTP errors
  - SapODataClient: a dataclass that wraps httpx.AsyncClient and handles
    all OData V2 URL construction, envelope unwrapping, and error mapping

OData V2 URL pattern (WHY this structure: it is fixed by SAP NetWeaver):
    https://<host>:<port>/sap/opu/odata/sap/<SERVICE_NAME>/<EntitySet>
    https://<host>:<port>/sap/opu/odata/sap/<SERVICE_NAME>/<EntitySet>('<key>')
    https://<host>:<port>/sap/opu/odata/sap/<SERVICE_NAME>/$metadata

WHY verify=False:
    SAP trial instances use self-signed TLS certificates that are not trusted
    by the default CA bundle. Disabling verification is intentional and safe
    for a local development tool connecting to a personal trial account.

WHY the sap-client header:
    SAP systems can host multiple "clients" (logical tenants) on one host.
    The sap-client HTTP header tells SAP which client to route the request to.
    Without it, SAP may reject the request or return data from the wrong client.

WHY SAP_MOCK mode:
    The SAP trial blocks Communication User creation, so Basic Auth against
    the real system is unavailable during development. When SAP_MOCK=true,
    from_env() points base_url at http://localhost:8001 (mock_server.py)
    instead of SAP_HOST. The same client code works against both targets —
    only the base URL changes.

WHY cookie mode:
    Some enterprise SAP systems use Okta SSO and do not expose Basic Auth
    for named users. In this case, session cookies extracted from a browser
    session can be injected via SAP_USE_COOKIES=true and SAP_COOKIES=<value>.
    This is a development/testing workaround only — cookies expire with the
    Okta session (typically 8-12 hours) and must be refreshed manually.
"""

import os
from dataclasses import dataclass, field
from typing import Any

import httpx

# ── Type aliases ──────────────────────────────────────────────────────────────

ODataRecord = dict[str, Any]        # a single OData entity (the "d" object)
ODataResults = list[ODataRecord]    # the "results" array from d.results

MOCK_BASE_URL = "http://localhost:8001"


# ── Exception hierarchy ───────────────────────────────────────────────────────

class SapODataError(Exception):
    """
    Base exception for all SAP OData HTTP errors.

    Always carries a human-readable message suitable for display in Kiro chat.
    Raised for any non-2xx response that is not specifically 401 or 404.
    """


class SapAuthError(SapODataError):
    """
    HTTP 401 — SAP rejected the credentials.

    Raised when SAP returns 401 Unauthorized. This means SAP_USER or
    SAP_PASSWORD in .env is wrong, or the user account is locked.
    In cookie mode this means the browser session has expired and
    SAP_COOKIES needs to be refreshed from DevTools.
    """


class SapNotFoundError(SapODataError):
    """
    HTTP 404 — the requested entity key does not exist in SAP.

    Raised when SAP returns 404 Not Found for a single-entity lookup.
    The message includes the entity set name and key for easy diagnosis.
    """


# ── Helper ────────────────────────────────────────────────────────────────────

def _extract_sap_error_message(response: httpx.Response) -> str:
    """
    Extract a human-readable error message from a SAP OData V2 error response.

    SAP OData V2 error bodies follow this shape:
        {"error": {"code": "...", "message": {"lang": "en", "value": "..."}}}

    If the body cannot be parsed as JSON (e.g. an HTML error page from a
    reverse proxy), fall back to the first 200 characters of raw text so
    the error message is still useful without flooding Kiro chat.
    """
    try:
        body = response.json()
        return body["error"]["message"]["value"]
    except Exception:
        # WHY truncate: raw SAP error pages can be thousands of characters;
        # 200 chars is enough to identify the problem without overwhelming output.
        return response.text[:200]


# ── Client ────────────────────────────────────────────────────────────────────

@dataclass
class SapODataClient:
    """
    Async HTTP client for SAP S/4HANA OData V2 services.

    Construct via SapODataClient.from_env() — do not instantiate directly.
    The underlying httpx.AsyncClient is created lazily on the first request
    so that importing this module never triggers a network connection.

    Three modes of operation:
      1. Mock mode (SAP_MOCK=true): points at localhost:8001, no auth required
      2. Cookie mode (SAP_USE_COOKIES=true): uses browser session cookies for
         enterprise systems with Okta SSO — cookies must be refreshed manually
      3. Basic Auth mode (default): uses SAP_USER + SAP_PASSWORD for direct auth

    In mock mode (SAP_MOCK=true in .env), base_url is overridden to point
    at the local mock server. All other behaviour is identical.
    """

    base_url: str       # e.g. "https://my-trial.s4hana.cloud.sap:44300"
    username: str       # SAP_USER (empty string in cookie mode)
    password: str       # SAP_PASSWORD (empty string in cookie mode)
    sap_client: str     # SAP_CLIENT — sent as sap-client header on every request
    mock_mode: bool = False    # True when SAP_MOCK=true; skips TLS and auth setup
    cookie_mode: bool = False  # True when SAP_USE_COOKIES=true; uses browser cookies
    cookies: str = ""          # Raw Cookie header value from browser DevTools

    # WHY field(default=None, init=False): the httpx client is created lazily
    # on the first HTTP call. Creating it at __init__ time would open a
    # connection pool immediately, which is wasteful and makes testing harder.
    _client: Any = field(default=None, init=False, repr=False)

    @classmethod
    def from_env(cls) -> "SapODataClient":
        """
        Construct a SapODataClient from environment variables.

        Three modes checked in this order:
          1. SAP_MOCK=true        → mock mode, points at localhost:8001
          2. SAP_USE_COOKIES=true → cookie mode, uses browser session cookies
          3. default              → Basic Auth with SAP_USER + SAP_PASSWORD

        Raises:
            EnvironmentError: if required variables are missing for the
                              selected mode.
        """
        mock_mode = os.environ.get("SAP_MOCK", "false").strip().lower() == "true"

        if mock_mode:
            # In mock mode we don't need real credentials — use placeholders
            # so the dataclass fields are populated but never sent to SAP.
            return cls(
                base_url=MOCK_BASE_URL,
                username="mock_user",
                password="mock_password",  # noqa: S106 — not a real credential
                sap_client="100",
                mock_mode=True,
            )

        # Cookie mode — for Okta SSO enterprise systems that do not expose
        # Basic Auth for named users. Cookies are extracted from a browser
        # DevTools session and injected as a raw Cookie header.
        cookie_mode = os.environ.get("SAP_USE_COOKIES", "false").strip().lower() == "true"

        if cookie_mode:
            host = os.environ.get("SAP_HOST", "").strip()
            cookies = os.environ.get("SAP_COOKIES", "").strip()
            sap_client = os.environ.get("SAP_CLIENT", "030").strip()

            if not host:
                raise EnvironmentError(
                    "SAP_HOST is required when SAP_USE_COOKIES=true"
                )
            if not cookies:
                raise EnvironmentError(
                    "SAP_COOKIES is required when SAP_USE_COOKIES=true. "
                    "Extract from browser DevTools → Network → any OData "
                    "request → Request Headers → Cookie."
                )

            return cls(
                base_url=host.rstrip("/"),
                username="",           # not used in cookie mode
                password="",           # not used in cookie mode
                sap_client=sap_client,
                cookie_mode=True,
                cookies=cookies,
            )

        # Real SAP mode — all four variables are required
        required = {
            "SAP_HOST": os.environ.get("SAP_HOST", "").strip(),
            "SAP_USER": os.environ.get("SAP_USER", "").strip(),
            "SAP_PASSWORD": os.environ.get("SAP_PASSWORD", "").strip(),
            "SAP_CLIENT": os.environ.get("SAP_CLIENT", "").strip(),
        }

        missing = [k for k, v in required.items() if not v]
        if missing:
            raise EnvironmentError(
                f"Missing required environment variable(s): {', '.join(missing)}. "
                "Check odata-server/.env and ensure all four variables are set."
            )

        return cls(
            base_url=required["SAP_HOST"].rstrip("/"),
            username=required["SAP_USER"],
            password=required["SAP_PASSWORD"],
            sap_client=required["SAP_CLIENT"],
            mock_mode=False,
        )

    def _get_client(self) -> httpx.AsyncClient:
        """
        Return the shared httpx.AsyncClient, creating it on first call.

        WHY lazy init: tool modules call SapODataClient.from_env() at import
        time (module level). If the client were created in __init__, every
        import would open a connection pool — even before any tool is called.
        Lazy init defers the cost to the first actual tool invocation.

        Three client configurations:
          - Mock mode: no auth, no TLS config, points at localhost
          - Cookie mode: Cookie header injected, verify=False for internal certs
          - Basic Auth mode: httpx auth tuple, sap-client header, verify=False
        """
        if self._client is None:
            if self.mock_mode:
                # WHY no auth for mock: mock_server.py does not check credentials.
                # Sending auth headers is harmless but unnecessary.
                self._client = httpx.AsyncClient(
                    timeout=30.0,
                )

            elif self.cookie_mode:
                # WHY Cookie header not httpx cookies param:
                # Browser cookies are a raw string from DevTools. Passing them
                # as a header is simpler than parsing them into a cookie jar.
                # WHY verify=False: enterprise SAP systems often use internal
                # certificates not trusted by the default CA bundle.
                self._client = httpx.AsyncClient(
                    headers={
                        "Cookie": self.cookies,
                        "sap-client": self.sap_client,
                    },
                    verify=False,
                    timeout=30.0,
                )

            else:
                # WHY verify=False: SAP trial uses a self-signed certificate.
                # WHY sap-client header: routes the request to the correct SAP client.
                # WHY Basic Auth: SAP OData V2 supports HTTP Basic Auth out of the box.
                self._client = httpx.AsyncClient(
                    auth=(self.username, self.password),
                    headers={"sap-client": self.sap_client},
                    verify=False,
                    timeout=30.0,
                )
        return self._client

    async def get(
        self,
        service: str,
        entity_set: str,
        key: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> ODataResults | ODataRecord:
        """
        Perform a GET request against an OData V2 entity set or single entity.

        Args:
            service:    OData service name, e.g. "API_BUSINESS_PARTNER"
            entity_set: Entity set name, e.g. "A_BusinessPartner"
            key:        Optional entity key for single-record lookup.
                        Pass the bare key value, e.g. "1000001" — this method
                        wraps it in single quotes: A_BusinessPartner('1000001')
            params:     Additional OData query options ($top, $filter, $expand, etc.)
                        $format=json is always injected automatically.

        Returns:
            list[dict]  when key is None  — the d.results array
            dict        when key is given — the d object for the single entity

        Raises:
            SapAuthError:      HTTP 401 — wrong credentials or expired cookies
            SapNotFoundError:  HTTP 404 — entity key not found
            SapODataError:     any other non-2xx response
        """
        # Build the OData URL.
        # WHY this path structure: SAP NetWeaver OData V2 always uses
        # /sap/opu/odata/sap/<SERVICE>/<EntitySet> as the base path.
        url = f"{self.base_url}/sap/opu/odata/sap/{service}/{entity_set}"
        if key is not None:
            url = f"{url}('{key}')"

        # WHY $format=json: SAP OData V2 defaults to Atom/XML responses.
        # Explicitly requesting JSON avoids XML parsing and keeps payloads small.
        query: dict[str, Any] = {"$format": "json"}
        if params:
            query.update(params)

        client = self._get_client()
        response = await client.get(url, params=query)

        if response.status_code == 401:
            raise SapAuthError(
                "SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env, "
                "or refresh SAP_COOKIES in .env if using cookie mode "
                "(F12 → Network → any OData request → Request Headers → Cookie)"
            )
        if response.status_code == 404:
            label = f"{entity_set}('{key}')" if key else entity_set
            raise SapNotFoundError(f"Record not found: {label}")
        if not response.is_success:
            sap_msg = _extract_sap_error_message(response)
            raise SapODataError(
                f"SAP returned HTTP {response.status_code}: {sap_msg}"
            )

        body = response.json()

        # WHY d.results unwrapping: OData V2 wraps all responses in a "d" envelope.
        # Collections: {"d": {"results": [...]}}
        # Single entity: {"d": {...fields...}}
        # Forgetting this is the #1 source of KeyError bugs when parsing responses.
        d = body.get("d", {})
        if key is None:
            return d.get("results", [])   # collection → list
        return d                           # single entity → dict

    async def get_metadata(self, service: str) -> str:
        """
        Fetch the raw $metadata XML document for a given OData V2 service.

        The $metadata document is the schema definition for the service — it
        lists every entity set, property, navigation property, and association.
        Kiro can read this XML and explain what data the service contains.

        Args:
            service: OData service name, e.g. "API_SALES_ORDER_SRV"

        Returns:
            Raw XML string (not parsed — Kiro handles interpretation).

        Raises:
            SapAuthError, SapNotFoundError, SapODataError (same as get())
        """
        url = f"{self.base_url}/sap/opu/odata/sap/{service}/$metadata"
        client = self._get_client()

        # WHY no $format=json here: $metadata always returns XML regardless
        # of the $format parameter. Sending it would be ignored by SAP.
        response = await client.get(url)

        if response.status_code == 401:
            raise SapAuthError(
                "SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env, "
                "or refresh SAP_COOKIES in .env if using cookie mode"
            )
        if response.status_code == 404:
            raise SapNotFoundError(f"Metadata not found for service: {service}")
        if not response.is_success:
            sap_msg = _extract_sap_error_message(response)
            raise SapODataError(
                f"SAP returned HTTP {response.status_code}: {sap_msg}"
            )

        return response.text
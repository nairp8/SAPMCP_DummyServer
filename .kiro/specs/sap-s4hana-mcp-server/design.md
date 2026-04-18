# Design Document: SAP S/4HANA MCP Server

## Overview

A local MCP (Model Context Protocol) server suite that exposes SAP S/4HANA data to Kiro IDE via natural language queries. Two servers run side-by-side via stdio transport: a Python FastMCP server that calls standard SAP OData V2 APIs, and a pre-built Node.js server (mcp-abap-adt) that connects to SAP via the ADT REST API for ABAP source code retrieval.

## Project File Structure

```
sap-mcp/                              ← Kiro workspace root
├── .kiro/
│   └── settings/
│       └── mcp.json                  ← wires both MCP servers to Kiro
├── .gitignore                        ← excludes all .env files and __pycache__
├── .env.example                      ← placeholder template, safe to commit
├── odata-server/
│   ├── app.py                        ← creates the shared FastMCP instance (imported by all modules)
│   ├── mcp_server.py                 ← entry point: loads .env, imports tool modules, calls mcp.run()
│   ├── sap_client.py                 ← reusable async SapODataClient class
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── business_partners.py      ← list_business_partners, get_business_partner, search_business_partners
│   │   ├── sales_orders.py           ← list_sales_orders, get_sales_order
│   │   ├── materials.py              ← list_materials, get_material
│   │   └── purchase_orders.py        ← list_purchase_orders
│   ├── requirements.txt
│   └── .env                          ← gitignored; real SAP credentials
└── mcp-abap-adt/                     ← cloned from GitHub (not authored here)
    ├── .env                          ← gitignored; SAP_URL/SAP_USER/SAP_PASSWORD/SAP_CLIENT credentials
    └── dist/
        └── index.js                  ← compiled entry point after npm run build
```

## Main Workflow: Sequence Diagram

```mermaid
sequenceDiagram
    participant K as Kiro IDE
    participant M as mcp_server.py (FastMCP / stdio)
    participant T as tools/business_partners.py (example)
    participant C as sap_client.py (SapODataClient)
    participant S as SAP S/4HANA OData V2 API

    K->>M: MCP tool call: list_business_partners(top=5)
    M->>T: delegates to registered tool function
    T->>C: client.get("API_BUSINESS_PARTNER", "A_BusinessPartner", params={$top:5})
    C->>S: GET https://<host>/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner?$top=5&$format=json
    Note over C,S: HTTP Basic Auth header, verify=False (self-signed cert)
    S-->>C: 200 OK  { "d": { "results": [...] } }
    C-->>T: parsed list[dict]
    T-->>M: formatted string response
    M-->>K: MCP tool result (text)
```

## Architecture Overview

```mermaid
graph TD
    K[Kiro IDE] -->|stdio MCP protocol| MS[mcp_server.py]
    K -->|stdio MCP protocol| ADT[mcp-abap-adt / Node.js]

    MS --> BP[tools/business_partners.py]
    MS --> SO[tools/sales_orders.py]
    MS --> MAT[tools/materials.py]
    MS --> PO[tools/purchase_orders.py]

    BP --> SC[sap_client.py SapODataClient]
    SO --> SC
    MAT --> SC
    PO --> SC

    SC -->|HTTPS + Basic Auth| SAP[SAP S/4HANA Trial OData V2]
    ADT -->|HTTPS + Basic Auth| SAP
```

## Core Interfaces / Types

```python
# sap_client.py

from dataclasses import dataclass, field
from typing import Any

@dataclass
class SapODataClient:
    """
    Reusable async HTTP client for SAP OData V2 services.

    Reads SAP_HOST, SAP_USER, SAP_PASSWORD, SAP_CLIENT from environment variables.
    All requests use HTTP Basic Auth and disable TLS verification because
    SAP trial instances use self-signed certificates.

    SAP_CLIENT is sent as the 'sap-client' HTTP header on every request so SAP
    routes the call to the correct client (e.g. "100").

    The base URL pattern for SAP OData V2 is:
        https://<host>/sap/opu/odata/sap/<SERVICE_NAME>/
    """
    base_url: str          # e.g. "https://my-trial.s4hana.cloud.sap:44300"
    username: str
    password: str
    sap_client: str        # e.g. "100" — sent as sap-client header on every request
    # httpx.AsyncClient is created lazily on first use
    _client: Any = field(default=None, init=False, repr=False)
```

```python
# Type aliases used across tool modules
ODataRecord  = dict[str, Any]          # a single OData entity
ODataResults = list[ODataRecord]       # the "results" array from d.results
```

## Key Functions with Formal Specifications

### `SapODataClient.__init__` / `SapODataClient.from_env`

```python
@classmethod
def from_env(cls) -> "SapODataClient":
    """
    Construct a SapODataClient from environment variables.

    Reads: SAP_HOST, SAP_USER, SAP_PASSWORD, SAP_CLIENT
    Raises: EnvironmentError if any variable is missing or empty.
    """
```

**Preconditions:**
- `SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT` are set in the process environment (loaded from `.env` via `python-dotenv`)
- `SAP_HOST` is a valid HTTPS URL including port 44300, without a trailing slash (e.g. `https://my-trial.s4hana.cloud.sap:44300`)

**Postconditions:**
- Returns a fully initialised `SapODataClient` instance
- `_client` is `None` (lazy initialisation — no network call yet)
- Raises `EnvironmentError` with a human-readable message if any variable is absent

---

### `SapODataClient.get`

```python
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
        key:        Optional entity key for single-record lookup,
                    e.g. "('1000001')" — appended to the URL path
        params:     Additional OData query options ($top, $filter, $expand, etc.)
                    $format=json is always added automatically.

    Returns:
        list[dict] when key is None (collection request)
        dict       when key is provided (single entity request)

    Raises:
        SapAuthError:       HTTP 401 — credentials wrong or session expired
        SapNotFoundError:   HTTP 404 — entity key does not exist in SAP
        SapODataError:      Any other non-2xx response
    """
```

**Preconditions:**
- `service` and `entity_set` are non-empty strings matching a valid SAP OData service
- `params` values are URL-safe strings or integers
- The underlying `httpx.AsyncClient` is initialised (created on first call)

**Postconditions:**
- On success: returns parsed JSON payload — list for collections, dict for single entity
- On HTTP 401: raises `SapAuthError` with message `"SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env"`
- On HTTP 404: raises `SapNotFoundError` with message `"Record not found: <entity_set>(<key>)"`
- On other non-2xx: raises `SapODataError` with HTTP status code and SAP error message extracted from the JSON body
- `$format=json` is always present in the outgoing request regardless of `params` content
- `sap-client` header is always present in the outgoing request with the value of `SAP_CLIENT`

**Loop Invariants:** N/A (single HTTP round-trip, no loops)

---

### `SapODataClient.get_metadata`

```python
async def get_metadata(self, service: str) -> str:
    """
    Fetch the raw $metadata XML document for a given OData service.

    Args:
        service: OData service name, e.g. "API_SALES_ORDER_SRV"

    Returns:
        Raw XML string of the $metadata document.

    Raises:
        SapAuthError, SapNotFoundError, SapODataError (same as get())
    """
```

**Preconditions:**
- `service` is a non-empty string

**Postconditions:**
- Returns the raw XML string (not parsed) so Kiro can read and explain the schema
- Raises the same error hierarchy as `get()`

---

### Tool: `list_business_partners`

```python
@mcp.tool()
async def list_business_partners(top: int = 10) -> str:
    """
    List SAP Business Partner records (customers, vendors, organisations, persons).

    Returns a formatted summary of the first `top` business partners including
    their ID, name, category (person/organisation), and role.

    Args:
        top: Maximum number of records to return (default 10, max 100).

    Use this tool when the user asks:
    - "Show me the first 10 business partners"
    - "List all customers in SAP"
    - "What business partners exist in the system?"
    - "Give me a sample of vendor records"
    """
```

**Preconditions:**
- `top` is a positive integer, 1 ≤ top ≤ 100
- `SapODataClient` is initialised with valid credentials

**Postconditions:**
- Returns a human-readable string listing BP records (never raw JSON)
- If SAP returns 0 results, returns `"No business partners found."`
- On error, returns a human-readable error message (never a stack trace)

---

### Tool: `get_business_partner`

```python
@mcp.tool()
async def get_business_partner(partner_id: str) -> str:
    """
    Retrieve a single SAP Business Partner by its ID, including address details.

    Uses $expand=to_BusinessPartnerAddress to fetch address in one round-trip.
    Business Partner IDs in SAP are typically zero-padded 10-digit strings,
    e.g. "0000001000", but the API also accepts unpadded values like "1000".

    Args:
        partner_id: The SAP Business Partner number, e.g. "1000001" or "0000001000".

    Use this tool when the user asks:
    - "Get details for business partner 1000001"
    - "Show me the address of BP 42"
    - "What is the full record for customer 0000001000?"
    - "Look up vendor number 5000"
    """
```

**Preconditions:**
- `partner_id` is a non-empty string

**Postconditions:**
- Returns formatted string with BP fields and address block
- On 404: returns `"Business partner <partner_id> not found in SAP."`

---

### Tool: `search_business_partners`

```python
@mcp.tool()
async def search_business_partners(name: str) -> str:
    """
    Search for SAP Business Partners by name using OData $filter.

    Performs a case-insensitive substring search on the BusinessPartnerFullName
    field using the OData `substringof` function (V2 syntax).

    Args:
        name: Partial or full name to search for, e.g. "Acme" or "John Smith".

    Use this tool when the user asks:
    - "Find business partners named Acme"
    - "Search for customers with 'Tech' in their name"
    - "Is there a vendor called Global Supplies?"
    - "Look up any BP matching 'Mueller'"
    """
```

**Preconditions:**
- `name` is a non-empty string (whitespace-only strings are rejected)

**Postconditions:**
- OData filter sent: `substringof('<name>', BusinessPartnerFullName) eq true`
- Returns formatted list or `"No business partners found matching '<name>'."`

---

### Tool: `list_sales_orders`

```python
@mcp.tool()
async def list_sales_orders(top: int = 10, customer: str = "") -> str:
    """
    List SAP Sales Order headers, optionally filtered by sold-to customer number.

    Returns order ID, creation date, customer, net value, currency, and status
    for each order. Uses $expand=to_Item to include line item count.

    Args:
        top:      Maximum number of orders to return (default 10).
        customer: Optional sold-to party number to filter by, e.g. "1000001".
                  Leave empty to return orders for all customers.

    Use this tool when the user asks:
    - "Show me the latest 10 sales orders"
    - "List sales orders for customer 1000001"
    - "What orders has customer 42 placed?"
    - "Give me a summary of recent sales activity"
    """
```

---

### Tool: `get_sales_order`

```python
@mcp.tool()
async def get_sales_order(order_id: str) -> str:
    """
    Retrieve a complete SAP Sales Order including all line items and partners.

    Expands to_Item (line items with material, quantity, price) and
    to_Partner (sold-to, ship-to, bill-to partner details) in one request.

    Args:
        order_id: The SAP Sales Order number, e.g. "1" or "0000000001".

    Use this tool when the user asks:
    - "Show me the full details of sales order 1"
    - "What items are on order 0000000001?"
    - "Who is the ship-to party for SO 42?"
    - "Give me the line items and values for order number 100"
    """
```

---

### Tool: `list_materials`

```python
@mcp.tool()
async def list_materials(top: int = 10) -> str:
    """
    List SAP Material Master records (products, raw materials, finished goods).

    Returns material number, description, material type (FERT, ROH, HALB, etc.),
    base unit of measure, and material group for each record.

    Args:
        top: Maximum number of materials to return (default 10).

    Use this tool when the user asks:
    - "Show me the first 10 materials in SAP"
    - "List some products from the material master"
    - "What raw materials are in the system?"
    - "Give me a sample of finished goods"
    """
```

---

### Tool: `get_material`

```python
@mcp.tool()
async def get_material(material_id: str) -> str:
    """
    Retrieve a single SAP Material Master record by material number.

    Returns the full material header including descriptions, units of measure,
    material type, industry sector, and basic data fields.

    Args:
        material_id: The SAP material number, e.g. "TG11" or "000000000000TG11".
                     Leading zeros are optional — SAP accepts both forms.

    Use this tool when the user asks:
    - "Get details for material TG11"
    - "What is material number 000000000000TG11?"
    - "Show me the material master for product ABC"
    - "Look up the unit of measure for material 42"
    """
```

---

### Tool: `list_purchase_orders`

```python
@mcp.tool()
async def list_purchase_orders(top: int = 10) -> str:
    """
    List SAP Purchase Order headers.

    Returns PO number, vendor, creation date, purchasing organisation,
    net order value, currency, and document type for each order.

    Args:
        top: Maximum number of purchase orders to return (default 10).

    Use this tool when the user asks:
    - "Show me the latest purchase orders"
    - "List the first 10 POs in SAP"
    - "What purchase orders exist in the system?"
    - "Give me a summary of procurement activity"
    """
```

---

### Tool: `get_odata_metadata`

```python
@mcp.tool()
async def get_odata_metadata(service: str) -> str:
    """
    Fetch the OData $metadata XML document for any SAP OData V2 service.

    The $metadata document describes every entity set, property, navigation
    property, and association in the service — it is the schema definition.
    Use this to explore what data a service contains before querying it.

    Supported service names (pass exactly as shown):
        API_BUSINESS_PARTNER
        API_SALES_ORDER_SRV
        API_PRODUCT_SRV
        API_PURCHASEORDER_PROCESS_SRV

    Args:
        service: The OData service name, e.g. "API_BUSINESS_PARTNER".

    Use this tool when the user asks:
    - "What fields does API_SALES_ORDER_SRV have?"
    - "Show me the schema for the Business Partner API"
    - "What entity sets are available in API_PRODUCT_SRV?"
    - "Explore the metadata for the purchase order service"
    """
```

**Preconditions:**
- `service` is a non-empty string

**Postconditions:**
- Returns raw XML string (Kiro will parse and explain it)
- On error, returns human-readable error message

---

## Algorithmic Pseudocode

### SapODataClient.get — Full Algorithm

```python
async def get(self, service, entity_set, key=None, params=None) -> ODataResults | ODataRecord:
    # Build URL:
    #   https://<host>:44300/sap/opu/odata/sap/<SERVICE>/<EntitySet>
    #   or with key: .../sap/<SERVICE>/<EntitySet>('<key>')
    url = f"{self.base_url}/sap/opu/odata/sap/{service}/{entity_set}"
    if key is not None:
        url = f"{url}('{key}')"

    # Always request JSON — SAP OData V2 defaults to XML otherwise
    query = {"$format": "json"}
    if params:
        query.update(params)

    # Lazy-initialise the httpx client on first call.
    # verify=False because SAP trial uses a self-signed certificate.
    # sap-client header routes the request to the correct SAP client (e.g. "100").
    if self._client is None:
        self._client = httpx.AsyncClient(
            auth=(self.username, self.password),
            headers={"sap-client": self.sap_client},
            verify=False,
            timeout=30.0,
        )

    response = await self._client.get(url, params=query)

    # Map HTTP errors to domain-specific exceptions with human-readable messages
    if response.status_code == 401:
        raise SapAuthError(
            "SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env"
        )
    if response.status_code == 404:
        label = f"{entity_set}({key})" if key else entity_set
        raise SapNotFoundError(f"Record not found: {label}")
    if not response.is_success:
        # Try to extract SAP's own error message from the JSON body
        sap_msg = _extract_sap_error_message(response)
        raise SapODataError(f"SAP returned HTTP {response.status_code}: {sap_msg}")

    body = response.json()

    # OData V2 wraps everything in {"d": {"results": [...]}} for collections
    # or {"d": {...}} for single entities
    d = body.get("d", {})
    if key is None:
        return d.get("results", [])   # collection
    return d                           # single entity
```

### Error Message Extraction Helper

```python
def _extract_sap_error_message(response: httpx.Response) -> str:
    """
    SAP OData V2 error bodies look like:
        {"error": {"code": "...", "message": {"lang": "en", "value": "..."}}}
    Extract the human-readable value, or fall back to raw text.
    """
    try:
        body = response.json()
        return body["error"]["message"]["value"]
    except Exception:
        return response.text[:200]   # truncate to avoid flooding Kiro chat
```

### Tool Error Wrapper Pattern

Every tool function wraps its logic in a try/except so Kiro always receives a string, never an unhandled exception:

```python
@mcp.tool()
async def list_business_partners(top: int = 10) -> str:
    try:
        results = await client.get(
            "API_BUSINESS_PARTNER",
            "A_BusinessPartner",
            params={"$top": top, "$select": "BusinessPartner,BusinessPartnerFullName,BusinessPartnerCategory"},
        )
        if not results:
            return "No business partners found."
        lines = [
            f"BP {r['BusinessPartner']}: {r.get('BusinessPartnerFullName', '(no name)')} "
            f"[{r.get('BusinessPartnerCategory', '?')}]"
            for r in results
        ]
        return "\n".join(lines)
    except SapAuthError as e:
        return str(e)
    except SapNotFoundError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"
```

### mcp_server.py — Entry Point Structure

```python
# mcp_server.py
# FastMCP entry point. Loads .env, then imports tool modules so their
# @mcp.tool() decorators register against the shared `mcp` instance in app.py.
#
# WHY load_dotenv() must come first: tool modules call SapODataClient.from_env()
# at import time (module-level). If .env isn't loaded yet, from_env() raises
# EnvironmentError before any tool is registered.

from dotenv import load_dotenv

# Load .env before anything else so os.environ is populated
load_dotenv()

from app import mcp  # noqa: E402 — must come after load_dotenv()

# Import tool modules — side effect: registers @mcp.tool() decorators
from tools import business_partners  # noqa: F401, E402
from tools import sales_orders       # noqa: F401, E402
from tools import materials          # noqa: F401, E402
from tools import purchase_orders    # noqa: F401, E402

if __name__ == "__main__":
    mcp.run()   # stdio transport by default
```

### app.py — Shared FastMCP Instance

```python
# app.py
# Creates the single shared FastMCP instance used by mcp_server.py and all
# tool modules.
#
# WHY a separate module: if mcp were defined in mcp_server.py, tool modules
# would need to import from mcp_server, and mcp_server imports tool modules —
# a circular import that Python cannot resolve. app.py has no imports from
# this project, so it is safe to import from anywhere.

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SAP S/4HANA OData Server")
```

### tools/business_partners.py — Module Structure

```python
# tools/business_partners.py
# Business Partner tools for SAP API_BUSINESS_PARTNER OData V2 service.
#
# WHY this is a separate module: keeping domain tools in their own file
# means adding a new domain (e.g. Finance) never touches existing files.
# mcp_server.py just adds one more import line.

from app import mcp              # shared FastMCP instance — imported from app.py, not mcp_server.py
from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError

# Module-level client — created once, reused across all tool calls in this process
client = SapODataClient.from_env()

@mcp.tool()
async def list_business_partners(top: int = 10) -> str:
    ...

@mcp.tool()
async def get_business_partner(partner_id: str) -> str:
    ...

@mcp.tool()
async def search_business_partners(name: str) -> str:
    ...
```

## Custom Exception Hierarchy

```python
# sap_client.py — exception classes

class SapODataError(Exception):
    """Base exception for all SAP OData errors. Always has a human-readable message."""

class SapAuthError(SapODataError):
    """HTTP 401 — credentials are wrong or the SAP session has expired."""

class SapNotFoundError(SapODataError):
    """HTTP 404 — the requested entity key does not exist in SAP."""
```

## Example Usage

```python
# Interactive exploration session in Kiro chat:

# 1. Explore what a service contains
await get_odata_metadata("API_BUSINESS_PARTNER")
# → Returns raw XML; Kiro explains the entity sets and fields

# 2. List records
await list_business_partners(top=5)
# → "BP 1000001: Acme Corp [2]\nBP 1000002: John Smith [1]\n..."

# 3. Search by name
await search_business_partners(name="Acme")
# → "BP 1000001: Acme Corp [2]\nBP 1000003: Acme Supplies Ltd [2]"

# 4. Get full detail with address
await get_business_partner(partner_id="1000001")
# → "Business Partner: 1000001\nName: Acme Corp\nCategory: Organisation\n
#    Address: 123 Main St, New York, NY 10001, US"

# 5. Sales order with line items
await get_sales_order(order_id="1")
# → "Sales Order: 0000000001\nCustomer: 1000001 (Acme Corp)\n
#    Items:\n  10: Material TG11, Qty 5 EA, Net 500.00 USD\n
#    Total Net Value: 500.00 USD"

# 6. Error scenario — wrong credentials
await list_business_partners()
# → "SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env"
```

## mcp.json Configuration

```json
{
  "mcpServers": {
    "sap-odata": {
      "command": "python3",
      "args": ["mcp_server.py"],
      "cwd": "${workspaceFolder}/odata-server",
      "env": {}
    },
    "sap-abap-adt": {
      "command": "node",
      "args": ["dist/index.js"],
      "cwd": "${workspaceFolder}/mcp-abap-adt",
      "env": {}
    }
  }
}
```

> Both servers read credentials from their own `.env` files via `dotenv`. The `env` block in `mcp.json` is intentionally empty — credentials are never stored in `mcp.json`.

## .env.example Template

```bash
# SAP S/4HANA Trial Credentials
# Copy this file to .env and fill in your values.
# NEVER commit .env to git.

# OData Server (odata-server/.env)
SAP_HOST=https://your-trial-host.s4hana.cloud.sap:44300
SAP_USER=your_sap_username
SAP_PASSWORD=your_sap_password
SAP_CLIENT=100

# ABAP ADT Server (mcp-abap-adt/.env)
SAP_URL=https://your-trial-host.s4hana.cloud.sap:44300
SAP_USER=your_sap_username
SAP_PASSWORD=your_sap_password
SAP_CLIENT=100
NODE_TLS_REJECT_UNAUTHORIZED=0
```

## OData V2 URL Patterns Reference

```python
# WHY these URL patterns: SAP OData V2 uses a fixed path structure.
# Understanding this makes it easy to add new services without guessing.

BASE = "https://<host>/sap/opu/odata/sap"

# Collection (list)
f"{BASE}/API_BUSINESS_PARTNER/A_BusinessPartner?$top=10&$format=json"

# Single entity by key
f"{BASE}/API_BUSINESS_PARTNER/A_BusinessPartner('1000001')?$format=json"

# With $expand (fetch related entity in same request — saves a round-trip)
f"{BASE}/API_BUSINESS_PARTNER/A_BusinessPartner('1000001')?$expand=to_BusinessPartnerAddress&$format=json"

# With $filter (OData V2 uses substringof, not contains)
f"{BASE}/API_BUSINESS_PARTNER/A_BusinessPartner?$filter=substringof('Acme',BusinessPartnerFullName) eq true&$format=json"

# Metadata (returns XML, no $format=json needed)
f"{BASE}/API_BUSINESS_PARTNER/$metadata"

# Sales order with items and partners
f"{BASE}/API_SALES_ORDER_SRV/A_SalesOrder('1')?$expand=to_Item,to_Partner&$format=json"
```

## SAP OData V2 Response Shape

```python
# WHY this matters: OData V2 wraps everything in a "d" envelope.
# Forgetting this is the #1 source of KeyError bugs when parsing responses.

# Collection response shape:
{
    "d": {
        "results": [
            {"BusinessPartner": "1000001", "BusinessPartnerFullName": "Acme Corp", ...},
            {"BusinessPartner": "1000002", ...},
        ]
    }
}

# Single entity response shape:
{
    "d": {
        "BusinessPartner": "1000001",
        "BusinessPartnerFullName": "Acme Corp",
        "to_BusinessPartnerAddress": {
            "results": [
                {"AddressID": "1", "StreetName": "Main St", ...}
            ]
        }
    }
}

# Error response shape:
{
    "error": {
        "code": "005056A509B11EE1B9A8FEC11C21578E",
        "message": {
            "lang": "en",
            "value": "Resource not found for the segment 'A_BusinessPartner'."
        }
    }
}
```

## mcp-abap-adt Setup Steps

The `mcp-abap-adt` server is a pre-built open-source project. Setup involves:

```bash
# 1. Clone into workspace root
git clone https://github.com/mario-andreschak/mcp-abap-adt mcp-abap-adt

# 2. Install Node.js dependencies
cd mcp-abap-adt
npm install

# 3. Build TypeScript to JavaScript
npm run build
# Output: dist/index.js

# 4. Create .env with ADT credentials
# (copy from .env.example and fill in values)
```

**SAP ADT prerequisite — enable SICF service path `/sap/bc/adt`:**

In SAP GUI (transaction SICF), navigate to:
`DEFAULT_HOST → sap → bc → adt`
Right-click → Activate Service

This must be done once on the SAP trial instance before the ADT server can connect.

## requirements.txt

```
mcp[cli]>=1.6.0
httpx>=0.27.0
python-dotenv>=1.0.0
```

## Correctness Properties

```python
# These properties hold for all valid inputs and must be maintained
# when adding new tools or modifying sap_client.py.

# P1: Tools always return str — never raise exceptions to the caller
assert isinstance(await any_tool_function(...), str)

# P2: $format=json is always present in OData requests
# (prevents SAP from returning XML when JSON is expected)
assert "$format=json" in outgoing_request.url.query

# P3: Credentials never appear in tool return values
assert "SAP_PASSWORD" not in tool_result
assert client.password not in tool_result

# P4: Empty result sets return a human-readable "not found" message, not ""
assert tool_result != ""

# P5: HTTP 401 always maps to SapAuthError with the standard message
assert "check SAP_USER and SAP_PASSWORD in .env" in str(SapAuthError_instance)

# P6: The .env file is never read by mcp.json — credentials flow only through
# the process environment, loaded by python-dotenv at startup

# P7: sap-client header is always present in every outgoing OData request
assert outgoing_request.headers["sap-client"] == client.sap_client
```

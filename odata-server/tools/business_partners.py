"""
tools/business_partners.py - MCP tools for SAP Business Partner data.

Covers the API_BUSINESS_PARTNER OData V2 service, which holds customers,
vendors, organisations, and persons in SAP S/4HANA.

WHY a separate module per domain: keeping BP tools here means adding a new
domain (e.g. Finance) never requires touching this file. mcp_server.py just
adds one more import line. Each module is independently readable and testable.

Tools exposed:
    list_business_partners  - paginated list of BP records
    get_business_partner    - single BP with address details
    search_business_partners - substring search by name
"""

import sys
import os

# WHY sys.path insert: when Kiro spawns mcp_server.py from odata-server/,
# Python's working directory is odata-server/ so 'app' and 'sap_client' are
# importable directly. But if this module is ever run or tested from the
# workspace root, the path insert ensures imports still resolve correctly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import mcp  # shared FastMCP instance -- imported from app.py, not mcp_server.py
from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError

# Module-level client -- created once when this module is first imported,
# then reused for every tool call in the process lifetime.
# WHY module-level: avoids re-reading env vars and re-creating the httpx
# connection pool on every tool invocation.
client = SapODataClient.from_env()

# SAP OData V2 service and entity set names for Business Partner
_SERVICE = "API_BUSINESS_PARTNER"
_ENTITY_BP = "A_BusinessPartner"

# BP category codes returned by SAP
_CATEGORY = {"1": "Person", "2": "Organisation", "3": "Group"}


@mcp.tool()
async def list_business_partners(top: int = 10) -> str:
    """
    List SAP Business Partner records (customers, vendors, organisations, persons).

    Returns a formatted summary of the first `top` business partners including
    their ID, full name, and category (Person / Organisation / Group).

    Uses $select to fetch only the three fields needed for the summary, keeping
    the response payload small even when top is large.

    Args:
        top: Maximum number of records to return. Default 10, practical max 100.
             Example values: 5, 10, 25, 50.

    Use this tool when the user asks:
    - "Show me the first 10 business partners"
    - "List all customers in SAP"
    - "What business partners exist in the system?"
    - "Give me a sample of vendor records"
    """
    try:
        results = await client.get(
            _SERVICE,
            _ENTITY_BP,
            params={
                "$top": top,
                # WHY $select: fetching all fields for a list wastes bandwidth.
                # We only need these three for the summary line.
                "$select": "BusinessPartner,BusinessPartnerFullName,BusinessPartnerCategory",
            },
        )
        if not results:
            return "No business partners found."

        lines = []
        for r in results:
            bp_id = r.get("BusinessPartner", "?")
            name = r.get("BusinessPartnerFullName") or "(no name)"
            cat_code = r.get("BusinessPartnerCategory", "")
            cat = _CATEGORY.get(cat_code, f"Category {cat_code}")
            lines.append(f"BP {bp_id}: {name} [{cat}]")

        return "\n".join(lines)

    except SapAuthError as e:
        return str(e)
    except SapNotFoundError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"


@mcp.tool()
async def get_business_partner(partner_id: str) -> str:
    """
    Retrieve a single SAP Business Partner by its ID, including address details.

    Fetches the BP header and expands to_BusinessPartnerAddress in one HTTP
    round-trip using OData $expand, so address data is always included.

    Business Partner IDs in SAP are typically zero-padded 10-digit strings
    (e.g. "0000001000"), but the API also accepts unpadded values like "1000".
    The mock server uses short IDs like "1000001".

    Args:
        partner_id: The SAP Business Partner number.
                    Example values: "1000001", "0000001000", "42".

    Use this tool when the user asks:
    - "Get details for business partner 1000001"
    - "Show me the address of BP 42"
    - "What is the full record for customer 0000001000?"
    - "Look up vendor number 5000"
    """
    try:
        record = await client.get(
            _SERVICE,
            _ENTITY_BP,
            key=partner_id,
            params={
                # WHY $expand: fetches the address sub-entity in the same request.
                # Without $expand, a second HTTP call would be needed for the address.
                "$expand": "to_BusinessPartnerAddress",
            },
        )

        bp_id = record.get("BusinessPartner", partner_id)
        name = record.get("BusinessPartnerFullName") or "(no name)"
        cat_code = record.get("BusinessPartnerCategory", "")
        cat = _CATEGORY.get(cat_code, f"Category {cat_code}")

        lines = [
            f"Business Partner: {bp_id}",
            f"Name:             {name}",
            f"Category:         {cat}",
        ]

        # Address is nested under to_BusinessPartnerAddress.results[]
        addr_wrapper = record.get("to_BusinessPartnerAddress", {})
        addresses = addr_wrapper.get("results", []) if isinstance(addr_wrapper, dict) else []

        if addresses:
            addr = addresses[0]
            street = addr.get("StreetName", "")
            city = addr.get("CityName", "")
            postal = addr.get("PostalCode", "")
            country = addr.get("Country", "")
            region = addr.get("Region", "")

            addr_parts = []
            if street:
                addr_parts.append(street)
            city_line = ", ".join(filter(None, [city, region, postal]))
            if city_line:
                addr_parts.append(city_line)
            if country:
                addr_parts.append(country)

            lines.append(f"Address:          {' | '.join(addr_parts) if addr_parts else '(no address)'}")
        else:
            lines.append("Address:          (no address on record)")

        return "\n".join(lines)

    except SapNotFoundError:
        return f"Business partner {partner_id} not found in SAP."
    except SapAuthError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"


@mcp.tool()
async def search_business_partners(name: str) -> str:
    """
    Search for SAP Business Partners by name using OData $filter.

    Performs a case-insensitive substring search on the BusinessPartnerFullName
    field using the OData V2 `substringof` function.

    WHY substringof and not contains: OData V2 does not support the `contains`
    function introduced in OData V4. SAP S/4HANA OData V2 uses `substringof`
    with the argument order substringof('term', FieldName).

    Args:
        name: Partial or full name to search for.
              Example values: "Acme", "Mueller", "John Smith", "Tech".

    Use this tool when the user asks:
    - "Find business partners named Acme"
    - "Search for customers with 'Tech' in their name"
    - "Is there a vendor called Global Supplies?"
    - "Look up any BP matching 'Mueller'"
    """
    if not name or not name.strip():
        return "Please provide a non-empty search term."

    name = name.strip()

    try:
        results = await client.get(
            _SERVICE,
            _ENTITY_BP,
            params={
                # WHY substringof syntax: OData V2 filter function with the search
                # term as the first argument and the field name as the second.
                # The 'eq true' is required by the OData V2 boolean expression rules.
                "$filter": f"substringof('{name}',BusinessPartnerFullName) eq true",
                "$select": "BusinessPartner,BusinessPartnerFullName,BusinessPartnerCategory",
            },
        )

        if not results:
            return f"No business partners found matching '{name}'."

        lines = []
        for r in results:
            bp_id = r.get("BusinessPartner", "?")
            full_name = r.get("BusinessPartnerFullName") or "(no name)"
            cat_code = r.get("BusinessPartnerCategory", "")
            cat = _CATEGORY.get(cat_code, f"Category {cat_code}")
            lines.append(f"BP {bp_id}: {full_name} [{cat}]")

        return "\n".join(lines)

    except SapAuthError as e:
        return str(e)
    except SapNotFoundError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"

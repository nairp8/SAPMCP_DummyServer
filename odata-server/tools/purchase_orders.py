"""
tools/purchase_orders.py - MCP tools for SAP Purchase Order data.

Covers the API_PURCHASEORDER_PROCESS_SRV OData V2 service, which holds
purchase order headers in SAP S/4HANA.

Tools exposed:
    list_purchase_orders  - paginated list of PO headers
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import mcp  # shared FastMCP instance -- from app.py, not mcp_server.py
from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError

# Module-level client -- created once at import time, reused for every call.
client = SapODataClient.from_env()

_SERVICE = "API_PURCHASEORDER_PROCESS_SRV"
_ENTITY_PO = "A_PurchaseOrder"

# SAP PO document type codes
_PO_TYPE = {
    "NB": "Standard PO",
    "FO": "Framework Order",
    "UB": "Stock Transfer",
    "ZNB": "Custom Standard PO",
}


def _parse_sap_date(date_str: str) -> str:
    """Convert SAP /Date(ms)/ to YYYY-MM-DD, or return raw string on failure."""
    if not date_str:
        return "(no date)"
    try:
        ms = int(date_str.replace("/Date(", "").replace(")/", "").split("+")[0])
        from datetime import datetime, timezone
        dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return date_str


@mcp.tool()
async def list_purchase_orders(top: int = 10) -> str:
    """
    List SAP Purchase Order headers.

    Returns one line per PO with: PO number, document type, vendor/supplier,
    creation date, purchasing organisation, net order value, and currency.

    Args:
        top: Maximum number of purchase orders to return. Default 10.
             Example values: 5, 10, 25.

    Use this tool when the user asks:
    - "Show me the latest purchase orders"
    - "List the first 10 POs in SAP"
    - "What purchase orders exist in the system?"
    - "Give me a summary of procurement activity"
    """
    try:
        results = await client.get(
            _SERVICE,
            _ENTITY_PO,
            params={"$top": top},
        )

        if not results:
            return "No purchase orders found."

        lines = []
        for r in results:
            po_num = r.get("PurchaseOrder", "?")
            po_type_code = r.get("PurchaseOrderType", "")
            po_type = _PO_TYPE.get(po_type_code, po_type_code or "?")
            supplier = r.get("Supplier", "?")
            created = _parse_sap_date(r.get("CreationDate", ""))
            purch_org = r.get("PurchasingOrganization", "")
            amount = r.get("NetPaymentAmount", "0.00")
            currency = r.get("DocumentCurrency", "")

            org_part = f" | POrg: {purch_org}" if purch_org else ""
            lines.append(
                f"PO {po_num} | {po_type} | Vendor: {supplier} | "
                f"{created}{org_part} | {amount} {currency}"
            )

        return "\n".join(lines)

    except SapAuthError as e:
        return str(e)
    except SapNotFoundError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"

"""
tools/sales_orders.py - MCP tools for SAP Sales Order data.

Covers the API_SALES_ORDER_SRV OData V2 service, which holds sales order
headers, line items, and partner assignments in SAP S/4HANA.

Tools exposed:
    list_sales_orders  - paginated list of SO headers, optional customer filter
    get_sales_order    - single SO with full line items and partner details
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import mcp  # shared FastMCP instance -- from app.py, not mcp_server.py
from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError

# Module-level client -- created once at import time, reused for every call.
client = SapODataClient.from_env()

_SERVICE = "API_SALES_ORDER_SRV"
_ENTITY_SO = "A_SalesOrder"

# SAP SD processing status codes
_STATUS = {
    "A": "Not yet processed",
    "B": "Partially processed",
    "C": "Fully processed",
}

# SAP partner function codes used in to_Partner
_PARTNER_FUNC = {
    "AG": "Sold-to",
    "WE": "Ship-to",
    "RE": "Bill-to",
    "RG": "Payer",
}


def _parse_sap_date(date_str: str) -> str:
    """
    Convert a SAP OData V2 date string to a readable format.

    SAP returns dates as /Date(milliseconds)/ e.g. /Date(1704067200000)/
    We convert to YYYY-MM-DD. If parsing fails, return the raw string.
    """
    if not date_str:
        return "(no date)"
    try:
        # Extract the millisecond timestamp from /Date(...)/ 
        ms = int(date_str.replace("/Date(", "").replace(")/", "").split("+")[0])
        from datetime import datetime, timezone
        dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return date_str


@mcp.tool()
async def list_sales_orders(top: int = 10, customer: str = "") -> str:
    """
    List SAP Sales Order headers, optionally filtered by sold-to customer number.

    Returns one line per order with: order number, creation date, sold-to party,
    net amount, currency, and overall processing status.

    When `customer` is provided, applies an OData $filter so only orders for
    that sold-to party are returned. Leave empty to return orders for all customers.

    Args:
        top:      Maximum number of orders to return. Default 10.
                  Example values: 5, 10, 25.
        customer: Optional sold-to party (customer) number to filter by.
                  Example values: "1000001", "1000002". Leave empty for all.

    Use this tool when the user asks:
    - "Show me the latest 10 sales orders"
    - "List sales orders for customer 1000001"
    - "What orders has customer 42 placed?"
    - "Give me a summary of recent sales activity"
    """
    try:
        params: dict = {"$top": top}

        if customer.strip():
            # WHY eq filter: OData V2 equality filter for exact customer match.
            # Unlike substringof, SoldToParty is a key-like field so exact match
            # is the correct operator here.
            params["$filter"] = f"SoldToParty eq '{customer.strip()}'"

        results = await client.get(_SERVICE, _ENTITY_SO, params=params)

        if not results:
            if customer.strip():
                return f"No sales orders found for customer {customer.strip()}."
            return "No sales orders found."

        lines = []
        for r in results:
            so_num = r.get("SalesOrder", "?")
            created = _parse_sap_date(r.get("CreationDate", ""))
            sold_to = r.get("SoldToParty", "?")
            amount = r.get("TotalNetAmount", "0.00")
            currency = r.get("TransactionCurrency", "")
            status_code = r.get("OverallSDProcessStatus", "")
            status = _STATUS.get(status_code, status_code or "Unknown")
            lines.append(
                f"SO {so_num} | {created} | Customer: {sold_to} | "
                f"{amount} {currency} | {status}"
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


@mcp.tool()
async def get_sales_order(order_id: str) -> str:
    """
    Retrieve a complete SAP Sales Order including all line items and partners.

    Uses OData $expand to fetch to_Item (line items with material, quantity,
    and net value) and to_Partner (sold-to, ship-to, bill-to assignments) in
    a single HTTP round-trip.

    Sales Order numbers in SAP are zero-padded 10-digit strings internally
    (e.g. "0000000001"), but the API accepts short forms like "1" as well.
    The mock server uses "0000000001", "0000000002", "0000000003".

    Args:
        order_id: The SAP Sales Order number.
                  Example values: "1", "0000000001", "42".

    Use this tool when the user asks:
    - "Show me the full details of sales order 1"
    - "What items are on order 0000000001?"
    - "Who is the ship-to party for SO 42?"
    - "Give me the line items and values for order number 100"
    """
    try:
        record = await client.get(
            _SERVICE,
            _ENTITY_SO,
            key=order_id,
            params={
                # WHY expand both: fetching header + items + partners in one
                # request avoids two extra round-trips to SAP.
                "$expand": "to_Item,to_Partner",
            },
        )

        so_num = record.get("SalesOrder", order_id)
        created = _parse_sap_date(record.get("CreationDate", ""))
        sold_to = record.get("SoldToParty", "?")
        amount = record.get("TotalNetAmount", "0.00")
        currency = record.get("TransactionCurrency", "")
        so_type = record.get("SalesOrderType", "")
        sales_org = record.get("SalesOrganization", "")
        status_code = record.get("OverallSDProcessStatus", "")
        status = _STATUS.get(status_code, status_code or "Unknown")

        lines = [
            f"Sales Order:       {so_num}",
            f"Type:              {so_type}",
            f"Created:           {created}",
            f"Sold-to Party:     {sold_to}",
            f"Sales Org:         {sales_org}",
            f"Status:            {status}",
            f"Net Amount:        {amount} {currency}",
        ]

        # -- Partners --
        partner_wrapper = record.get("to_Partner", {})
        partners = partner_wrapper.get("results", []) if isinstance(partner_wrapper, dict) else []
        if partners:
            lines.append("\nPartners:")
            for p in partners:
                func_code = p.get("PartnerFunction", "?")
                func_label = _PARTNER_FUNC.get(func_code, func_code)
                customer = p.get("Customer", "") or p.get("Supplier", "") or "?"
                lines.append(f"  {func_label} ({func_code}): {customer}")

        # -- Line items --
        item_wrapper = record.get("to_Item", {})
        items = item_wrapper.get("results", []) if isinstance(item_wrapper, dict) else []
        if items:
            lines.append(f"\nLine Items ({len(items)}):")
            for item in items:
                item_num = item.get("SalesOrderItem", "?")
                material = item.get("Material", "?")
                desc = item.get("SalesOrderItemText", "")
                qty = item.get("RequestedQuantity", "0")
                uom = item.get("RequestedQuantityUnit", "")
                net = item.get("NetAmount", "0.00")
                item_currency = item.get("TransactionCurrency", currency)
                desc_part = f" - {desc}" if desc else ""
                lines.append(
                    f"  Item {item_num}: {material}{desc_part} | "
                    f"Qty: {qty} {uom} | Net: {net} {item_currency}"
                )
        else:
            lines.append("\nLine Items: (none)")

        return "\n".join(lines)

    except SapNotFoundError:
        return f"Sales order {order_id} not found in SAP."
    except SapAuthError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"

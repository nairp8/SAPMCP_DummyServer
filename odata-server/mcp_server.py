"""
mcp_server.py - FastMCP entry point for the SAP S/4HANA OData MCP Server.

Kiro spawns this file as a subprocess and communicates with it over stdio
using the Model Context Protocol. This file's only jobs are:

  1. Load .env so os.environ is populated before anything else runs
  2. Import the shared FastMCP instance from app.py
  3. Import all tool modules (side-effect: registers @mcp.tool() decorators)
  4. Define the get_odata_metadata tool directly (thin wrapper, no separate module)
  5. Call mcp.run() to start the stdio transport loop

WHY load_dotenv() must be the very first statement:
    Tool modules call SapODataClient.from_env() at module level (when they are
    imported). If .env hasn't been loaded yet, from_env() raises EnvironmentError
    before a single tool is registered. load_dotenv() must run before any import
    that transitively touches SapODataClient.
"""

from dotenv import load_dotenv

# -- Step 1: load credentials from odata-server/.env -------------------------
# Must happen before importing app or any tool module.
load_dotenv()

# -- Step 2: shared FastMCP instance ------------------------------------------
# Imported from app.py to avoid circular imports -- see app.py for explanation.
from app import mcp  # noqa: E402

# -- Step 3: tool module imports -----------------------------------------------
# Each import registers that module's @mcp.tool() functions against `mcp`.
from tools import business_partners  # noqa: F401  <- Task 4
from tools import sales_orders       # noqa: F401  <- Task 5
from tools import materials          # noqa: F401  <- Task 7
from tools import purchase_orders    # noqa: F401  <- Task 8

# -- Step 4: metadata exploration tool (Task 6) --------------------------------
# Defined directly here rather than in a separate module because it is a thin
# wrapper around SapODataClient.get_metadata() with no domain-specific logic.
# WHY keep it here: it needs access to `mcp` and a client instance, and adding
# a whole new module file for a single one-liner call would be over-engineering.

from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError  # noqa: E402

_metadata_client = SapODataClient.from_env()

# Exact service names accepted by this tool -- listed in the docstring so Kiro
# can match user queries to the right spelling without guessing.
_SUPPORTED_SERVICES = (
    "API_BUSINESS_PARTNER",
    "API_SALES_ORDER_SRV",
    "API_PRODUCT_SRV",
    "API_PURCHASEORDER_PROCESS_SRV",
)


@mcp.tool()
async def get_odata_metadata(service: str) -> str:
    """
    Fetch the OData $metadata XML document for any SAP S/4HANA OData V2 service.

    The $metadata document is the complete schema definition for a service.
    It lists every EntitySet, EntityType, Property (with data types),
    NavigationProperty, Association, and FunctionImport. Use this tool to
    explore what fields and sub-entities a service exposes before querying it.

    Supported service names (pass exactly as shown, spelling is case-sensitive):
        API_BUSINESS_PARTNER
        API_SALES_ORDER_SRV
        API_PRODUCT_SRV
        API_PURCHASEORDER_PROCESS_SRV

    Args:
        service: The OData service name.
                 Example values: "API_BUSINESS_PARTNER", "API_SALES_ORDER_SRV".

    Use this tool when the user asks:
    - "What fields does API_SALES_ORDER_SRV have?"
    - "Show me the schema for the Business Partner API"
    - "What entity sets are available in API_PRODUCT_SRV?"
    - "Explore the metadata for the purchase order service"
    """
    if not service or not service.strip():
        supported = ", ".join(f"'{s}'" for s in _SUPPORTED_SERVICES)
        return f"Please provide a service name, e.g. 'API_BUSINESS_PARTNER'. Supported: {supported}"

    service = service.strip()

    try:
        xml = await _metadata_client.get_metadata(service)
        return xml
    except SapNotFoundError:
        supported = "\n  ".join(_SUPPORTED_SERVICES)
        return (
            f"Service '{service}' not found. Supported service names:\n  {supported}"
        )
    except SapAuthError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"


# -- Step 5: entry point -------------------------------------------------------
if __name__ == "__main__":
    mcp.run()  # stdio transport -- Kiro reads/writes on stdin/stdout

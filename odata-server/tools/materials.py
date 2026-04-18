"""
tools/materials.py - MCP tools for SAP Material Master data.

Covers the API_PRODUCT_SRV OData V2 service, which holds material master
records (finished goods, raw materials, semi-finished goods, etc.) in SAP S/4HANA.

WHY API_PRODUCT_SRV: SAP renamed the material master service from
API_MATERIAL_SRV to API_PRODUCT_SRV in S/4HANA. The entity set is A_Product,
not A_Material. Using the old name returns a 404.

Tools exposed:
    list_materials  - paginated list of material records
    get_material    - single material with full header details
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import mcp  # shared FastMCP instance -- from app.py, not mcp_server.py
from sap_client import SapODataClient, SapAuthError, SapNotFoundError, SapODataError

# Module-level client -- created once at import time, reused for every call.
client = SapODataClient.from_env()

_SERVICE = "API_PRODUCT_SRV"
_ENTITY_PRODUCT = "A_Product"

# SAP material type codes and their human-readable labels.
# WHY map these: raw codes like "FERT" are meaningful to SAP consultants but
# not to someone exploring data through Kiro for the first time.
_MATERIAL_TYPE = {
    "FERT": "Finished Good",
    "ROH":  "Raw Material",
    "HALB": "Semi-Finished",
    "HAWA": "Trading Good",
    "DIEN": "Service",
    "NLAG": "Non-Stock",
    "VERP": "Packaging",
    "LEER": "Returnable Packaging",
}


@mcp.tool()
async def list_materials(top: int = 10) -> str:
    """
    List SAP Material Master records (products, raw materials, finished goods).

    Returns one line per material with: material number, description,
    material type (FERT=Finished Good, ROH=Raw Material, HALB=Semi-Finished,
    etc.), and base unit of measure.

    Args:
        top: Maximum number of materials to return. Default 10.
             Example values: 5, 10, 25, 50.

    Use this tool when the user asks:
    - "Show me the first 10 materials in SAP"
    - "List some products from the material master"
    - "What raw materials are in the system?"
    - "Give me a sample of finished goods"
    """
    try:
        results = await client.get(
            _SERVICE,
            _ENTITY_PRODUCT,
            params={
                "$top": top,
                # WHY $select: the A_Product entity has dozens of fields.
                # Selecting only what we need for the summary keeps the
                # response small and fast.
                "$select": "Product,ProductType,BaseUnit,ProductGroup",
            },
        )

        if not results:
            return "No materials found."

        lines = []
        for r in results:
            mat_num = r.get("Product", "?")
            mat_type_code = r.get("ProductType", "")
            mat_type = _MATERIAL_TYPE.get(mat_type_code, mat_type_code or "?")
            uom = r.get("BaseUnit", "?")
            group = r.get("ProductGroup", "")
            group_part = f" | Group: {group}" if group else ""
            lines.append(f"{mat_num} | {mat_type} | UoM: {uom}{group_part}")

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
async def get_material(material_id: str) -> str:
    """
    Retrieve a single SAP Material Master record by material number.

    Returns the full material header including: material number, description
    (from the to_Description expand), material type, base unit of measure,
    material group, gross weight, weight unit, and industry sector.

    Material numbers in SAP can be alphanumeric (e.g. "TG11") or zero-padded
    numeric strings (e.g. "000000000000TG11"). The API accepts both forms.
    The mock server uses short IDs like "TG11", "MG23", "ROH01".

    Args:
        material_id: The SAP material number.
                     Example values: "TG11", "MG23", "ROH01", "000000000000TG11".

    Use this tool when the user asks:
    - "Get details for material TG11"
    - "What is material number 000000000000TG11?"
    - "Show me the material master for product MG23"
    - "Look up the unit of measure for material ROH01"
    """
    try:
        record = await client.get(
            _SERVICE,
            _ENTITY_PRODUCT,
            key=material_id,
            params={
                # WHY expand to_Description: the material description text is
                # stored in a separate language-dependent entity. Without $expand
                # the description field is absent from the header response.
                "$expand": "to_Description",
            },
        )

        mat_num = record.get("Product", material_id)
        mat_type_code = record.get("ProductType", "")
        mat_type = _MATERIAL_TYPE.get(mat_type_code, mat_type_code or "?")
        uom = record.get("BaseUnit", "?")
        group = record.get("ProductGroup", "")
        weight = record.get("GrossWeight", "")
        weight_uom = record.get("WeightUnit", "")
        sector = record.get("IndustrySector", "")

        # Extract English description from the expanded to_Description results
        desc = "(no description)"
        desc_wrapper = record.get("to_Description", {})
        desc_results = desc_wrapper.get("results", []) if isinstance(desc_wrapper, dict) else []
        for d in desc_results:
            if d.get("Language", "").upper() == "EN":
                desc = d.get("ProductDescription", desc)
                break
        if desc == "(no description)" and desc_results:
            # Fall back to first available language if no English entry
            desc = desc_results[0].get("ProductDescription", desc)

        lines = [
            f"Material:          {mat_num}",
            f"Description:       {desc}",
            f"Material Type:     {mat_type} ({mat_type_code})",
            f"Base Unit:         {uom}",
        ]
        if group:
            lines.append(f"Material Group:    {group}")
        if weight:
            lines.append(f"Gross Weight:      {weight} {weight_uom}".strip())
        if sector:
            lines.append(f"Industry Sector:   {sector}")

        return "\n".join(lines)

    except SapNotFoundError:
        return f"Material {material_id} not found in SAP."
    except SapAuthError as e:
        return str(e)
    except SapODataError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error: {type(e).__name__}: {e}"

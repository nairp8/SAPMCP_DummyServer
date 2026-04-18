# Requirements Document: SAP S/4HANA MCP Server

## Introduction

This document specifies the requirements for a local MCP server suite that connects Kiro IDE to a SAP S/4HANA trial instance. The suite consists of two servers: a Python FastMCP OData server (built from scratch) and a Node.js ABAP ADT server (cloned from open source). All requirements use EARS (Easy Approach to Requirements Syntax) notation.

---

## 1. Project Scaffold and Credential Management

### 1.1 Directory Structure

**REQ-1.1.1** — The system SHALL create the following top-level directory structure in the workspace root:
```
sap-mcp/
├── .kiro/settings/mcp.json
├── .gitignore
├── .env.example
├── odata-server/
│   ├── app.py
│   ├── mcp_server.py
│   ├── sap_client.py
│   ├── tools/__init__.py
│   ├── tools/business_partners.py
│   ├── tools/sales_orders.py
│   ├── tools/materials.py
│   ├── tools/purchase_orders.py
│   ├── requirements.txt
│   └── .env
└── mcp-abap-adt/
    └── .env
```

### 1.2 Credential Management

**REQ-1.2.1** — The system SHALL read all SAP OData credentials exclusively from environment variables (`SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT`).

**REQ-1.2.2** — The system SHALL load environment variables from `odata-server/.env` at startup using `python-dotenv` before any SAP connection is attempted.

**REQ-1.2.3** — The system SHALL raise an `EnvironmentError` with a human-readable message if any of `SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, or `SAP_CLIENT` is missing or empty at startup.

**REQ-1.2.4** — The system SHALL never hardcode SAP credentials in any Python source file, configuration file, or `mcp.json`.

**REQ-1.2.5** — The `.gitignore` file SHALL exclude all `.env` files (pattern: `**/.env`) and Python cache directories (`__pycache__/`, `*.pyc`).

**REQ-1.2.6** — The `.env.example` file SHALL contain placeholder values for all required environment variables and SHALL be safe to commit to version control.

**REQ-1.2.7** — The `mcp.json` `env` block SHALL be empty — credentials SHALL NOT be stored in `mcp.json`.

---

## 2. SAP OData HTTP Client (`sap_client.py`)

### 2.1 Client Initialisation

**REQ-2.1.1** — The `SapODataClient` class SHALL provide a `from_env()` class method that constructs an instance from environment variables (`SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT`).

**REQ-2.1.2** — The `SapODataClient` SHALL use `httpx.AsyncClient` for all HTTP requests.

**REQ-2.1.3** — The `SapODataClient` SHALL disable TLS certificate verification (`verify=False`) because SAP trial instances use self-signed certificates.

**REQ-2.1.4** — The `SapODataClient` SHALL use HTTP Basic Authentication with the credentials from `SAP_USER` and `SAP_PASSWORD`.

**REQ-2.1.5** — The `httpx.AsyncClient` SHALL be initialised lazily on the first HTTP request, not at class construction time.

**REQ-2.1.6** — The `SapODataClient` SHALL send the `SAP_CLIENT` value as the `sap-client` HTTP header on every OData request so SAP routes the call to the correct client (e.g. `"100"`).

### 2.2 OData GET Requests

**REQ-2.2.1** — The `SapODataClient.get()` method SHALL construct OData V2 URLs following the pattern: `https://<SAP_HOST>/sap/opu/odata/sap/<SERVICE>/<EntitySet>`.

**REQ-2.2.2** — When a `key` parameter is provided, the `get()` method SHALL append it to the URL path as `<EntitySet>('<key>')`.

**REQ-2.2.3** — The `get()` method SHALL always include `$format=json` in the query string to ensure SAP returns JSON instead of XML.

**REQ-2.2.4** — The `get()` method SHALL return a `list[dict]` for collection requests (no key) and a `dict` for single-entity requests (with key).

**REQ-2.2.5** — The `get()` method SHALL extract the response payload from the OData V2 `d.results` envelope for collections and from `d` for single entities.

### 2.3 Metadata Requests

**REQ-2.3.1** — The `SapODataClient.get_metadata()` method SHALL fetch the `$metadata` XML document for a given service using the URL pattern: `https://<SAP_HOST>/sap/opu/odata/sap/<SERVICE>/$metadata`.

**REQ-2.3.2** — The `get_metadata()` method SHALL return the raw XML string without parsing it.

### 2.4 Error Handling

**REQ-2.4.1** — The system SHALL define a custom exception hierarchy:
- `SapODataError` (base) — any non-2xx SAP response
- `SapAuthError(SapODataError)` — HTTP 401
- `SapNotFoundError(SapODataError)` — HTTP 404

**REQ-2.4.2** — When SAP returns HTTP 401, the `get()` method SHALL raise `SapAuthError` with the message: `"SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env"`.

**REQ-2.4.3** — When SAP returns HTTP 404, the `get()` method SHALL raise `SapNotFoundError` with the message: `"Record not found: <entity_set>(<key>)"`.

**REQ-2.4.4** — When SAP returns any other non-2xx status, the `get()` method SHALL raise `SapODataError` with the HTTP status code and the SAP error message extracted from the JSON body field `error.message.value`.

**REQ-2.4.5** — When the SAP error body cannot be parsed as JSON, the system SHALL fall back to including the first 200 characters of the raw response text in the error message.

---

## 3. MCP Server Entry Point (`mcp_server.py` and `app.py`)

**REQ-3.0** — The `app.py` file SHALL create the single shared `FastMCP` instance named `"SAP S/4HANA OData Server"` and export it as `mcp`. This file SHALL have no imports from within the project, making it safe to import from any module without circular dependency risk.

**REQ-3.1** — The `mcp_server.py` file SHALL import `mcp` from `app.py` — it SHALL NOT create its own `FastMCP` instance.

**REQ-3.2** — The `mcp_server.py` file SHALL call `load_dotenv()` before importing `app` or any tool modules to ensure environment variables are available when tool modules initialise their `SapODataClient` instances.

**REQ-3.3** — The `mcp_server.py` file SHALL import all four tool modules (`business_partners`, `sales_orders`, `materials`, `purchase_orders`) so their `@mcp.tool()` decorators register against the shared `mcp` instance.

**REQ-3.4** — The `mcp_server.py` file SHALL use stdio transport (the FastMCP default) so Kiro can spawn it as a subprocess.

**REQ-3.5** — Each tool module SHALL import `mcp` from `app.py` (not from `mcp_server.py`) and SHALL create a module-level `SapODataClient` instance using `SapODataClient.from_env()` that is reused across all tool calls within the process lifetime.

---

## 4. Tool Behaviour — General Rules

**REQ-4.1** — Every `@mcp.tool()` function SHALL return a `str` in all cases — including error cases. No tool SHALL raise an unhandled exception to the MCP framework.

**REQ-4.2** — Every `@mcp.tool()` function SHALL include a docstring with:
- A description of what the tool does
- All parameter descriptions with example values
- 3–4 example natural language queries that Kiro would use to select this tool

**REQ-4.3** — When a tool receives an empty result set from SAP, it SHALL return a human-readable "not found" message rather than an empty string or empty list.

**REQ-4.4** — When a tool catches a `SapAuthError`, `SapNotFoundError`, or `SapODataError`, it SHALL return the exception's string message directly.

**REQ-4.5** — When a tool catches any unexpected exception, it SHALL return a string in the format: `"Unexpected error: <ExceptionType>: <message>"`.

**REQ-4.6** — Tool return values SHALL never contain raw Python stack traces.

**REQ-4.7** — Tool return values SHALL never contain the value of `SAP_PASSWORD` or any other credential.

---

## 5. Business Partner Tools (`tools/business_partners.py`)

### 5.1 `list_business_partners`

**REQ-5.1.1** — The `list_business_partners(top: int = 10)` tool SHALL query the `A_BusinessPartner` entity set of `API_BUSINESS_PARTNER`.

**REQ-5.1.2** — The tool SHALL use `$select=BusinessPartner,BusinessPartnerFullName,BusinessPartnerCategory` to limit response payload size.

**REQ-5.1.3** — The tool SHALL accept a `top` parameter (default 10) and pass it as `$top` to the OData request.

**REQ-5.1.4** — The tool SHALL return one line per business partner in the format: `"BP <ID>: <FullName> [<Category>]"`.

### 5.2 `get_business_partner`

**REQ-5.2.1** — The `get_business_partner(partner_id: str)` tool SHALL query `A_BusinessPartner('<partner_id>')` with `$expand=to_BusinessPartnerAddress`.

**REQ-5.2.2** — The tool SHALL return a formatted multi-line string including the BP ID, full name, category, and address fields (street, city, postal code, country).

**REQ-5.2.3** — When the partner is not found, the tool SHALL return: `"Business partner <partner_id> not found in SAP."`.

### 5.3 `search_business_partners`

**REQ-5.3.1** — The `search_business_partners(name: str)` tool SHALL apply the OData V2 filter: `substringof('<name>', BusinessPartnerFullName) eq true`.

**REQ-5.3.2** — When `name` is empty or whitespace-only, the tool SHALL return: `"Please provide a non-empty search term."`.

**REQ-5.3.3** — When no results are found, the tool SHALL return: `"No business partners found matching '<name>'."`.

---

## 6. Sales Order Tools (`tools/sales_orders.py`)

### 6.1 `list_sales_orders`

**REQ-6.1.1** — The `list_sales_orders(top: int = 10, customer: str = "")` tool SHALL query the `A_SalesOrder` entity set of `API_SALES_ORDER_SRV`.

**REQ-6.1.2** — When `customer` is non-empty, the tool SHALL apply the OData filter: `SoldToParty eq '<customer>'`.

**REQ-6.1.3** — The tool SHALL return one line per order including: order number, creation date, sold-to party, net value, and currency.

### 6.2 `get_sales_order`

**REQ-6.2.1** — The `get_sales_order(order_id: str)` tool SHALL query `A_SalesOrder('<order_id>')` with `$expand=to_Item,to_Partner`.

**REQ-6.2.2** — The tool SHALL return a formatted string including the order header fields and a numbered list of line items (material, quantity, unit, net value).

**REQ-6.2.3** — When the order is not found, the tool SHALL return: `"Sales order <order_id> not found in SAP."`.

---

## 7. Material Tools (`tools/materials.py`)

### 7.1 `list_materials`

**REQ-7.1.1** — The `list_materials(top: int = 10)` tool SHALL query the `A_Product` entity set of `API_PRODUCT_SRV`.

**REQ-7.1.2** — The tool SHALL return one line per material including: material number, description, material type, and base unit of measure.

### 7.2 `get_material`

**REQ-7.2.1** — The `get_material(material_id: str)` tool SHALL query `A_Product('<material_id>')`.

**REQ-7.2.2** — The tool SHALL return a formatted string with the full material header fields.

**REQ-7.2.3** — When the material is not found, the tool SHALL return: `"Material <material_id> not found in SAP."`.

---

## 8. Purchase Order Tools (`tools/purchase_orders.py`)

### 8.1 `list_purchase_orders`

**REQ-8.1.1** — The `list_purchase_orders(top: int = 10)` tool SHALL query the `A_PurchaseOrder` entity set of `API_PURCHASEORDER_PROCESS_SRV`.

**REQ-8.1.2** — The tool SHALL return one line per PO including: PO number, vendor, creation date, purchasing organisation, net order value, and currency.

---

## 9. Metadata Tool

**REQ-9.1** — The `get_odata_metadata(service: str)` tool SHALL call `SapODataClient.get_metadata(service)` and return the raw XML string.

**REQ-9.2** — The tool docstring SHALL list all four supported service names with exact spelling.

**REQ-9.3** — When `service` is empty, the tool SHALL return: `"Please provide a service name, e.g. 'API_BUSINESS_PARTNER'."`.

---

## 10. Kiro MCP Configuration (`mcp.json`)

**REQ-10.1** — The `.kiro/settings/mcp.json` file SHALL define two MCP server entries: `"sap-odata"` and `"sap-abap-adt"`.

**REQ-10.2** — The `"sap-odata"` entry SHALL use `command: "python3"`, `args: ["mcp_server.py"]`, and `cwd: "${workspaceFolder}/odata-server"`.

**REQ-10.3** — The `"sap-abap-adt"` entry SHALL use `command: "node"`, `args: ["dist/index.js"]`, and `cwd: "${workspaceFolder}/mcp-abap-adt"`.

**REQ-10.4** — Both server entries SHALL have an empty `env` object — no credentials in `mcp.json`.

---

## 11. mcp-abap-adt Server Setup

**REQ-11.1** — The `mcp-abap-adt` repository SHALL be cloned from `https://github.com/mario-andreschak/mcp-abap-adt` into the workspace root as the `mcp-abap-adt/` directory.

**REQ-11.2** — After cloning, `npm install` SHALL be run in the `mcp-abap-adt/` directory to install Node.js dependencies.

**REQ-11.3** — After `npm install`, `npm run build` SHALL be run to compile TypeScript to `dist/index.js`.

**REQ-11.4** — A `mcp-abap-adt/.env` file SHALL be created with the following variables and SHALL be gitignored:
- `SAP_URL` — the SAP host URL including port 44300, e.g. `https://your-trial-host.s4hana.cloud.sap:44300`
- `SAP_USER` — SAP username
- `SAP_PASSWORD` — SAP password
- `SAP_CLIENT` — SAP client number, e.g. `100`
- `NODE_TLS_REJECT_UNAUTHORIZED=0` — disables TLS verification for the self-signed SAP trial certificate

**REQ-11.5** — The SAP SICF service path `/sap/bc/adt` SHALL be activated on the SAP trial instance (via transaction SICF) before the ADT server is used.

**REQ-11.6** — The `mcp-abap-adt/` directory SHALL be excluded from the workspace `.gitignore` pattern for `.env` files but the directory itself SHALL NOT be committed (it is a cloned external repo).

---

## 12. Python Dependencies

**REQ-12.1** — The `odata-server/requirements.txt` file SHALL specify the following dependencies with minimum version pins:
- `mcp[cli]>=1.6.0`
- `httpx>=0.27.0`
- `python-dotenv>=1.0.0`

**REQ-12.2** — The system SHALL be compatible with Python 3.12.

---

## 13. Code Quality and Comments

**REQ-13.1** — All Python source files SHALL include module-level docstrings explaining the file's purpose and its role in the overall architecture.

**REQ-13.2** — Non-obvious implementation decisions (e.g., `verify=False`, OData V2 `d.results` envelope, `substringof` filter syntax) SHALL include inline comments explaining WHY, not just what.

**REQ-13.3** — The `SapODataClient` class docstring SHALL explain the OData V2 URL pattern and the reason TLS verification is disabled.

---

## 14. Non-Functional Requirements

**REQ-14.1** — The OData server SHALL start and be ready to accept MCP tool calls within 5 seconds of Kiro spawning the process.

**REQ-14.2** — Each SAP OData HTTP request SHALL have a timeout of 30 seconds to prevent Kiro from hanging indefinitely on slow SAP trial responses.

**REQ-14.3** — The system SHALL support the 45-day SAP trial lifecycle — no persistent state, database, or external service dependencies beyond the SAP trial host.

**REQ-14.4** — The implementation order SHALL prioritise Business Partner and Sales Order tools first, as these provide the most immediate value for exploring the SAP trial data.

# Tasks: SAP S/4HANA MCP Server

Tasks are ordered by value — the most useful SAP data tools come first so you have working queries against your trial within the first few sessions. Each task is scoped to fit a single Kiro session.

## Task 1: Project Scaffold

- [x] 1.1 Create the `sap-mcp/` workspace directory structure: `odata-server/`, `odata-server/tools/`, `.kiro/settings/`
- [x] 1.2 Create `.gitignore` with patterns: `**/.env`, `__pycache__/`, `*.pyc`, `*.pyo`, `node_modules/`, `mcp-abap-adt/dist/`
- [x] 1.3 Create `.env.example` with placeholder values for `SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT` (OData server) and `SAP_URL`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT`, `NODE_TLS_REJECT_UNAUTHORIZED` (mcp-abap-adt)
- [x] 1.4 Create `odata-server/requirements.txt` with `mcp[cli]>=1.6.0`, `httpx>=0.27.0`, `python-dotenv>=1.0.0`
- [x] 1.5 Create `odata-server/tools/__init__.py` (empty, marks directory as a Python package)
- [x] 1.6 Create `odata-server/.env` by copying `.env.example` — user fills in real SAP trial credentials

## Task 0: Local Mock Server (use while SAP Basic Auth is unavailable)

- [ ] 0.1 Verify `mock_server.py` starts cleanly: `python odata-server/mock_server.py` — should print "SAP OData mock server running on http://localhost:8001"
- [ ] 0.2 Confirm `SAP_MOCK=true` is set in `odata-server/.env`
- [ ] 0.3 Smoke-test the mock endpoints with curl or a browser:
  - `http://localhost:8001/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner?$format=json`
  - `http://localhost:8001/sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder?$format=json`
  - `http://localhost:8001/sap/opu/odata/sap/API_PRODUCT_SRV/A_Product?$format=json`
  - `http://localhost:8001/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder?$format=json`
- [ ] 0.4 Confirm single-entity lookup works: `http://localhost:8001/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner('1000001')?$format=json`
- [ ] 0.5 Confirm 404 response for unknown key: `http://localhost:8001/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner('9999999')?$format=json`

## Task 2: `sap_client.py` — Core OData HTTP Client

- [x] 2.1 Define the `SapODataError`, `SapAuthError`, and `SapNotFoundError` exception classes with docstrings explaining when each is raised
- [x] 2.2 Implement the `SapODataClient` dataclass with `base_url`, `username`, `password`, `sap_client` fields and a lazy `_client` field
- [x] 2.3 Implement `SapODataClient.from_env()` class method that reads `SAP_HOST`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT` from environment; when `SAP_MOCK=true` is set, override `base_url` to `http://localhost:8001` and skip credential validation (mock requires no auth)
- [x] 2.4 Implement `SapODataClient.get()` async method: URL construction, lazy `httpx.AsyncClient` init (`verify=False`, 30s timeout, Basic Auth, `sap-client` header), `$format=json` injection, OData V2 `d.results` envelope unwrapping
- [x] 2.5 Implement HTTP error mapping in `get()`: 401 → `SapAuthError`, 404 → `SapNotFoundError`, other non-2xx → `SapODataError` with SAP error message extracted from `error.message.value`
- [x] 2.6 Implement `_extract_sap_error_message()` helper that parses the SAP JSON error body and falls back to truncated raw text
- [x] 2.7 Implement `SapODataClient.get_metadata()` async method that fetches `$metadata` XML and returns it as a raw string
- [x] 2.8 Add module-level docstring to `sap_client.py` explaining the OData V2 URL pattern, why `verify=False` is used, why the `sap-client` header is required, and how `SAP_MOCK` mode works

## Task 3: `app.py` and `mcp_server.py` — FastMCP Entry Point

- [x] 3.1 Create `odata-server/app.py` containing only `mcp = FastMCP("SAP S/4HANA OData Server")` — this is the single shared instance imported by all tool modules to avoid circular imports
- [x] 3.2 Create `mcp_server.py` with `load_dotenv()` as the very first statement (before any project imports), then `from app import mcp`, then stub imports for all four tool modules
- [x] 3.3 Add `if __name__ == "__main__": mcp.run()` entry point to `mcp_server.py`
- [x] 3.4 Verify all tool modules import `mcp` from `app` (not from `mcp_server`) to confirm the circular import is resolved
- [x] 3.5 Verify the server starts without error: `python3 mcp_server.py` should print the FastMCP startup message and wait on stdin

## Task 4: Business Partner Tools (Highest Value — Do First)

- [x] 4.1 Create `tools/business_partners.py` with module-level docstring, `from app import mcp`, and a module-level `SapODataClient.from_env()` instance
- [x] 4.2 Implement `list_business_partners(top: int = 10)` with full docstring (4 example Kiro queries), `$select` to limit fields, and the try/except error wrapper pattern
- [x] 4.3 Implement `get_business_partner(partner_id: str)` with `$expand=to_BusinessPartnerAddress`, formatted multi-line output, and "not found" message
- [x] 4.4 Implement `search_business_partners(name: str)` with OData V2 `substringof` filter, empty-name guard, and "no results" message
- [x] 4.5 Wire `tools/business_partners` import into `mcp_server.py`
- [x] 4.6 Create `.kiro/settings/mcp.json` with the `sap-odata` server entry: `command: "python3"`, `args: ["mcp_server.py"]`, `cwd: "${workspaceFolder}/odata-server"`
- [x] 4.7 Test in Kiro: ask "List the first 5 business partners" and verify a formatted response comes back from SAP

## Task 5: Sales Order Tools (Second Highest Value)

- [x] 5.1 Create `tools/sales_orders.py` with module-level docstring, `from app import mcp`, and `SapODataClient` instance
- [x] 5.2 Implement `list_sales_orders(top: int = 10, customer: str = "")` with optional `SoldToParty eq '<customer>'` filter and formatted output
- [x] 5.3 Implement `get_sales_order(order_id: str)` with `$expand=to_Item,to_Partner`, formatted header + line items output, and "not found" message
- [x] 5.4 Wire `tools/sales_orders` import into `mcp_server.py`
- [x] 5.5 Test in Kiro: ask "Show me the latest 5 sales orders" and "Get full details for sales order 1"

## Task 6: Metadata Exploration Tool

- [x] 6.1 Add `get_odata_metadata(service: str)` tool to `mcp_server.py` directly (it is a thin wrapper, no separate module needed)
- [x] 6.2 Include the full docstring listing all four supported service names with exact spelling
- [x] 6.3 Add empty-service guard returning `"Please provide a service name, e.g. 'API_BUSINESS_PARTNER'."`
- [x] 6.4 Test in Kiro: ask "What fields does API_BUSINESS_PARTNER have?" and verify Kiro explains the schema

## Task 7: Material Tools

- [x] 7.1 Create `tools/materials.py` with module-level docstring, `from app import mcp`, and `SapODataClient` instance
- [x] 7.2 Implement `list_materials(top: int = 10)` querying `A_Product` entity set with material number, description, type, and UoM fields
- [x] 7.3 Implement `get_material(material_id: str)` with full material header output and "not found" message
- [x] 7.4 Wire `tools/materials` import into `mcp_server.py`
- [x] 7.5 Test in Kiro: ask "Show me the first 10 materials" and "Get details for material TG11"

## Task 8: Purchase Order Tools

- [x] 8.1 Create `tools/purchase_orders.py` with module-level docstring, `from app import mcp`, and `SapODataClient` instance
- [x] 8.2 Implement `list_purchase_orders(top: int = 10)` querying `A_PurchaseOrder` with PO number, vendor, date, org, value, and currency
- [x] 8.3 Wire `tools/purchase_orders` import into `mcp_server.py`
- [x] 8.4 Test in Kiro: ask "List the latest purchase orders"

## ~~Task 9: mcp-abap-adt Wiring~~ — CANCELLED

> **Cancelled:** The SAP trial blocks ADT access. Focusing on the OData server instead.

- [x] ~~9.1 Enable the SAP ADT SICF service~~
- [x] ~~9.2 Clone the repo~~
- [x] ~~9.3 Run `npm install`~~
- [x] ~~9.4 Run `npm run build`~~
- [x] ~~9.5 Create `mcp-abap-adt/.env`~~
- [x] ~~9.6 Add the `sap-abap-adt` server entry to `mcp.json`~~
- [x] ~~9.7 Test in Kiro~~

## Task 10: Polish and Hardening

- [x] 10.1 Review all tool docstrings — ensure every tool has exactly 4 example natural language queries that are distinct and realistic
- [x] 10.2 Add inline `# WHY:` comments to `sap_client.py` for: `verify=False`, `sap-client` header, `$format=json`, `d.results` envelope unwrapping, `substringof` filter syntax
- [x] 10.3 Verify `.gitignore` covers all `.env` files — run `git status` and confirm no `.env` files appear as untracked
- [x] 10.4 Verify `mcp.json` contains no credential values — only `command`, `args`, `cwd`, and empty `env`
- [x] 10.5 Test the full error path: temporarily set a wrong `SAP_PASSWORD` in `.env` and confirm Kiro shows `"SAP authentication failed — check SAP_USER and SAP_PASSWORD in .env"` (not a stack trace)
- [ ] 10.6 Test the not-found path: ask Kiro for a business partner ID that does not exist and confirm the human-readable "not found" message appears
- [ ] 10.7 Update `README.md` (or create one) with: prerequisites (Python 3.12, Node.js), setup steps, how to fill in `.env`, and how to connect Kiro

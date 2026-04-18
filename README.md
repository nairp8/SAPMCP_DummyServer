# SAP S/4HANA MCP Server

A local MCP (Model Context Protocol) server that connects Kiro IDE to SAP S/4HANA
OData V2 APIs. Ask Kiro natural language questions about your SAP data and it calls
the right tool automatically.

## What you can ask Kiro

```
"List the first 10 business partners"
"Get details for business partner 1000001"
"Find business partners named Acme"
"Show me the latest 5 sales orders"
"Get full details for sales order 0000000001"
"List the first 10 materials"
"Get details for material TG11"
"Show me the latest purchase orders"
"What fields does API_SALES_ORDER_SRV have?"
```

## Prerequisites

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.12+ | `python --version` |
| pip | any | comes with Python |

## Project structure

```
sap-mcp/
+-- .kiro/settings/mcp.json     <- wires the server to Kiro
+-- .gitignore                  <- excludes all .env files
+-- .env.example                <- credential template
+-- odata-server/
|   +-- app.py                  <- shared FastMCP instance
|   +-- mcp_server.py           <- entry point Kiro spawns
|   +-- sap_client.py           <- async OData HTTP client
|   +-- mock_server.py          <- local mock for development
|   +-- tools/
|   |   +-- business_partners.py
|   |   +-- sales_orders.py
|   |   +-- materials.py
|   |   +-- purchase_orders.py
|   +-- requirements.txt
|   +-- .env                    <- your credentials (gitignored)
```

## Setup

### 1. Install Python dependencies

```
pip install -r odata-server/requirements.txt
```

### 2. Fill in your credentials

Copy `.env.example` to `odata-server/.env` and fill in your values:

```
SAP_HOST=https://your-trial-host.s4hana.cloud.sap:44300
SAP_USER=your_sap_username
SAP_PASSWORD=your_sap_password
SAP_CLIENT=100
SAP_MOCK=true
```

**SAP_MOCK=true** points the server at the local mock (port 8001) instead of
the real SAP host. Use this while SAP Basic Auth is unavailable. Set to `false`
when you have working SAP credentials.

### 3. Start the mock server (development mode)

Open a terminal and leave it running:

```
python odata-server/mock_server.py
```

You should see:
```
SAP OData mock server running on http://localhost:8001
```

### 4. Connect Kiro

The `.kiro/settings/mcp.json` file is already configured. Kiro will
automatically spawn `mcp_server.py` when you open this workspace.

To verify the connection: open Kiro chat and ask:

```
List the first 5 business partners
```

You should get a formatted response like:
```
BP 1000001: Acme Corporation [Organisation]
BP 1000002: John Smith [Person]
...
```

## Switching to real SAP

When you have working SAP credentials:

1. Set `SAP_MOCK=false` in `odata-server/.env`
2. Stop the mock server (Ctrl+C in its terminal)
3. Reload the Kiro MCP server (Command Palette > "MCP: Restart Server")

## Available tools

| Tool | Description |
|------|-------------|
| `list_business_partners` | List BP records with name and category |
| `get_business_partner` | Single BP with address details |
| `search_business_partners` | Substring search by name |
| `list_sales_orders` | SO headers, optional customer filter |
| `get_sales_order` | Full SO with line items and partners |
| `list_materials` | Material master records |
| `get_material` | Single material with description |
| `list_purchase_orders` | PO headers |
| `get_odata_metadata` | Raw $metadata XML for any service |

## SAP OData services used

| Service | Entity Set | Description |
|---------|-----------|-------------|
| `API_BUSINESS_PARTNER` | `A_BusinessPartner` | Customers, vendors, persons |
| `API_SALES_ORDER_SRV` | `A_SalesOrder` | Sales order headers and items |
| `API_PRODUCT_SRV` | `A_Product` | Material master records |
| `API_PURCHASEORDER_PROCESS_SRV` | `A_PurchaseOrder` | Purchase order headers |

## Security notes

- Credentials are stored only in `odata-server/.env` which is gitignored
- `mcp.json` contains no credentials (`"env": {}`)
- TLS verification is disabled (`verify=False`) because SAP trial uses
  self-signed certificates -- this is intentional for local development only

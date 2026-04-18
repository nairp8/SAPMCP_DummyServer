"""
mock_server.py — Local HTTP mock server that simulates SAP S/4HANA OData V2 responses.

WHY this exists: The SAP trial blocks Communication User creation, which means
Basic Auth against the real system is unavailable during development. This mock
lets you build and test all MCP tools locally without any SAP connectivity.

The mock returns realistic JSON that matches the SAP OData V2 "d.results" envelope
so sap_client.py parses the responses identically to real SAP data.

Usage:
    python mock_server.py          # starts on http://localhost:8001
    Set SAP_MOCK=true in .env      # sap_client.py will point here instead of SAP_HOST

Endpoints served:
    GET /sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner
    GET /sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder
    GET /sap/opu/odata/sap/API_PRODUCT_SRV/A_Product
    GET /sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
import json

MOCK_PORT = 8001

# ── Mock data ─────────────────────────────────────────────────────────────────
# Each dataset mirrors the field names returned by the real SAP OData V2 API.
# Values are fictional but structurally correct so tool formatting code works
# without modification against both mock and real SAP.

BUSINESS_PARTNERS = [
    {
        "BusinessPartner": "1000001",
        "BusinessPartnerFullName": "Acme Corporation",
        "BusinessPartnerCategory": "2",  # 1=Person, 2=Organisation
        "BusinessPartnerType": "BP001",
        "to_BusinessPartnerAddress": {
            "results": [
                {
                    "AddressID": "1",
                    "StreetName": "123 Main Street",
                    "CityName": "New York",
                    "PostalCode": "10001",
                    "Country": "US",
                    "Region": "NY",
                }
            ]
        },
    },
    {
        "BusinessPartner": "1000002",
        "BusinessPartnerFullName": "John Smith",
        "BusinessPartnerCategory": "1",
        "BusinessPartnerType": "BP002",
        "to_BusinessPartnerAddress": {
            "results": [
                {
                    "AddressID": "2",
                    "StreetName": "456 Oak Avenue",
                    "CityName": "Chicago",
                    "PostalCode": "60601",
                    "Country": "US",
                    "Region": "IL",
                }
            ]
        },
    },
    {
        "BusinessPartner": "1000003",
        "BusinessPartnerFullName": "Global Supplies Ltd",
        "BusinessPartnerCategory": "2",
        "BusinessPartnerType": "BP001",
        "to_BusinessPartnerAddress": {
            "results": [
                {
                    "AddressID": "3",
                    "StreetName": "789 Industrial Park",
                    "CityName": "Hamburg",
                    "PostalCode": "20095",
                    "Country": "DE",
                    "Region": "HH",
                }
            ]
        },
    },
    {
        "BusinessPartner": "1000004",
        "BusinessPartnerFullName": "Tech Innovations GmbH",
        "BusinessPartnerCategory": "2",
        "BusinessPartnerType": "BP001",
        "to_BusinessPartnerAddress": {
            "results": [
                {
                    "AddressID": "4",
                    "StreetName": "Unter den Linden 10",
                    "CityName": "Berlin",
                    "PostalCode": "10117",
                    "Country": "DE",
                    "Region": "BE",
                }
            ]
        },
    },
    {
        "BusinessPartner": "1000005",
        "BusinessPartnerFullName": "Mueller & Partner KG",
        "BusinessPartnerCategory": "2",
        "BusinessPartnerType": "BP003",
        "to_BusinessPartnerAddress": {
            "results": [
                {
                    "AddressID": "5",
                    "StreetName": "Maximilianstrasse 5",
                    "CityName": "Munich",
                    "PostalCode": "80333",
                    "Country": "DE",
                    "Region": "BY",
                }
            ]
        },
    },
]

SALES_ORDERS = [
    {
        "SalesOrder": "0000000001",
        "SalesOrderType": "OR",
        "SoldToParty": "1000001",
        "CreationDate": "/Date(1704067200000)/",
        "TotalNetAmount": "5000.00",
        "TransactionCurrency": "USD",
        "SalesOrganization": "1010",
        "OverallSDProcessStatus": "C",
        "to_Item": {
            "results": [
                {
                    "SalesOrder": "0000000001",
                    "SalesOrderItem": "000010",
                    "Material": "TG11",
                    "SalesOrderItemText": "Laptop Computer",
                    "RequestedQuantity": "5",
                    "RequestedQuantityUnit": "EA",
                    "NetAmount": "5000.00",
                    "TransactionCurrency": "USD",
                }
            ]
        },
        "to_Partner": {
            "results": [
                {
                    "SalesOrder": "0000000001",
                    "PartnerFunction": "AG",  # Sold-to
                    "Customer": "1000001",
                },
                {
                    "SalesOrder": "0000000001",
                    "PartnerFunction": "WE",  # Ship-to
                    "Customer": "1000001",
                },
            ]
        },
    },
    {
        "SalesOrder": "0000000002",
        "SalesOrderType": "OR",
        "SoldToParty": "1000002",
        "CreationDate": "/Date(1704153600000)/",
        "TotalNetAmount": "1200.00",
        "TransactionCurrency": "EUR",
        "SalesOrganization": "1010",
        "OverallSDProcessStatus": "B",
        "to_Item": {
            "results": [
                {
                    "SalesOrder": "0000000002",
                    "SalesOrderItem": "000010",
                    "Material": "MG23",
                    "SalesOrderItemText": "Office Chair",
                    "RequestedQuantity": "4",
                    "RequestedQuantityUnit": "EA",
                    "NetAmount": "1200.00",
                    "TransactionCurrency": "EUR",
                }
            ]
        },
        "to_Partner": {
            "results": [
                {
                    "SalesOrder": "0000000002",
                    "PartnerFunction": "AG",
                    "Customer": "1000002",
                }
            ]
        },
    },
    {
        "SalesOrder": "0000000003",
        "SalesOrderType": "OR",
        "SoldToParty": "1000003",
        "CreationDate": "/Date(1704240000000)/",
        "TotalNetAmount": "8750.00",
        "TransactionCurrency": "EUR",
        "SalesOrganization": "1010",
        "OverallSDProcessStatus": "A",
        "to_Item": {
            "results": [
                {
                    "SalesOrder": "0000000003",
                    "SalesOrderItem": "000010",
                    "Material": "FG01",
                    "SalesOrderItemText": "Industrial Pump",
                    "RequestedQuantity": "2",
                    "RequestedQuantityUnit": "EA",
                    "NetAmount": "8750.00",
                    "TransactionCurrency": "EUR",
                }
            ]
        },
        "to_Partner": {
            "results": [
                {
                    "SalesOrder": "0000000003",
                    "PartnerFunction": "AG",
                    "Customer": "1000003",
                }
            ]
        },
    },
]

MATERIALS = [
    {
        "Product": "TG11",
        "ProductType": "FERT",  # Finished good
        "BaseUnit": "EA",
        "ProductGroup": "L001",
        "GrossWeight": "2.500",
        "WeightUnit": "KG",
        "IndustrySector": "M",
        "to_Description": {
            "results": [
                {"Language": "EN", "ProductDescription": "Laptop Computer 15-inch"}
            ]
        },
    },
    {
        "Product": "MG23",
        "ProductType": "FERT",
        "BaseUnit": "EA",
        "ProductGroup": "F001",
        "GrossWeight": "12.000",
        "WeightUnit": "KG",
        "IndustrySector": "M",
        "to_Description": {
            "results": [{"Language": "EN", "ProductDescription": "Ergonomic Office Chair"}]
        },
    },
    {
        "Product": "ROH01",
        "ProductType": "ROH",  # Raw material
        "BaseUnit": "KG",
        "ProductGroup": "R001",
        "GrossWeight": "1.000",
        "WeightUnit": "KG",
        "IndustrySector": "M",
        "to_Description": {
            "results": [{"Language": "EN", "ProductDescription": "Steel Sheet 2mm"}]
        },
    },
    {
        "Product": "FG01",
        "ProductType": "FERT",
        "BaseUnit": "EA",
        "ProductGroup": "P001",
        "GrossWeight": "45.000",
        "WeightUnit": "KG",
        "IndustrySector": "M",
        "to_Description": {
            "results": [{"Language": "EN", "ProductDescription": "Industrial Pump Model A"}]
        },
    },
    {
        "Product": "HALB01",
        "ProductType": "HALB",  # Semi-finished
        "BaseUnit": "EA",
        "ProductGroup": "H001",
        "GrossWeight": "5.200",
        "WeightUnit": "KG",
        "IndustrySector": "M",
        "to_Description": {
            "results": [{"Language": "EN", "ProductDescription": "Pump Housing Assembly"}]
        },
    },
]

PURCHASE_ORDERS = [
    {
        "PurchaseOrder": "4500000001",
        "PurchaseOrderType": "NB",
        "Supplier": "1000003",
        "CompanyCode": "1010",
        "PurchasingOrganization": "1010",
        "PurchasingGroup": "001",
        "CreationDate": "/Date(1704067200000)/",
        "NetPaymentAmount": "3500.00",
        "DocumentCurrency": "EUR",
    },
    {
        "PurchaseOrder": "4500000002",
        "PurchaseOrderType": "NB",
        "Supplier": "1000004",
        "CompanyCode": "1010",
        "PurchasingOrganization": "1010",
        "PurchasingGroup": "001",
        "CreationDate": "/Date(1704153600000)/",
        "NetPaymentAmount": "12000.00",
        "DocumentCurrency": "USD",
    },
    {
        "PurchaseOrder": "4500000003",
        "PurchaseOrderType": "NB",
        "Supplier": "1000005",
        "CompanyCode": "1010",
        "PurchasingOrganization": "1010",
        "PurchasingGroup": "002",
        "CreationDate": "/Date(1704240000000)/",
        "NetPaymentAmount": "750.00",
        "DocumentCurrency": "EUR",
    },
]

# ── Route table ───────────────────────────────────────────────────────────────
# Maps OData path segments to their mock datasets and key field names.

ROUTES = {
    "API_BUSINESS_PARTNER/A_BusinessPartner": {
        "data": BUSINESS_PARTNERS,
        "key_field": "BusinessPartner",
    },
    "API_SALES_ORDER_SRV/A_SalesOrder": {
        "data": SALES_ORDERS,
        "key_field": "SalesOrder",
    },
    "API_PRODUCT_SRV/A_Product": {
        "data": MATERIALS,
        "key_field": "Product",
    },
    "API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder": {
        "data": PURCHASE_ORDERS,
        "key_field": "PurchaseOrder",
    },
}

ODATA_BASE = "/sap/opu/odata/sap/"

# Minimal $metadata XML stubs for each service.
# Real SAP metadata documents are thousands of lines; these stubs contain
# the key EntitySets and a representative set of Properties so Kiro can
# explain the schema structure without connecting to real SAP.
METADATA_STUBS = {
    "API_BUSINESS_PARTNER": """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices>
    <Schema Namespace="API_BUSINESS_PARTNER" xmlns="http://schemas.microsoft.com/ado/2008/09/edm">
      <EntityType Name="A_BusinessPartnerType">
        <Key><PropertyRef Name="BusinessPartner"/></Key>
        <Property Name="BusinessPartner" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="BusinessPartnerFullName" Type="Edm.String" MaxLength="81"/>
        <Property Name="BusinessPartnerCategory" Type="Edm.String" MaxLength="1"/>
        <Property Name="BusinessPartnerType" Type="Edm.String" MaxLength="4"/>
        <NavigationProperty Name="to_BusinessPartnerAddress" ToRole="to_BusinessPartnerAddress"/>
      </EntityType>
      <EntityType Name="A_BusinessPartnerAddressType">
        <Key><PropertyRef Name="BusinessPartner"/><PropertyRef Name="AddressID"/></Key>
        <Property Name="BusinessPartner" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="AddressID" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="StreetName" Type="Edm.String" MaxLength="60"/>
        <Property Name="CityName" Type="Edm.String" MaxLength="40"/>
        <Property Name="PostalCode" Type="Edm.String" MaxLength="10"/>
        <Property Name="Country" Type="Edm.String" MaxLength="3"/>
        <Property Name="Region" Type="Edm.String" MaxLength="3"/>
      </EntityType>
      <EntityContainer Name="API_BUSINESS_PARTNER_Entities" m:IsDefaultEntityContainer="true">
        <EntitySet Name="A_BusinessPartner" EntityType="API_BUSINESS_PARTNER.A_BusinessPartnerType"/>
        <EntitySet Name="A_BusinessPartnerAddress" EntityType="API_BUSINESS_PARTNER.A_BusinessPartnerAddressType"/>
      </EntityContainer>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>""",

    "API_SALES_ORDER_SRV": """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices>
    <Schema Namespace="API_SALES_ORDER_SRV" xmlns="http://schemas.microsoft.com/ado/2008/09/edm">
      <EntityType Name="A_SalesOrderType">
        <Key><PropertyRef Name="SalesOrder"/></Key>
        <Property Name="SalesOrder" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="SalesOrderType" Type="Edm.String" MaxLength="4"/>
        <Property Name="SoldToParty" Type="Edm.String" MaxLength="10"/>
        <Property Name="CreationDate" Type="Edm.DateTime"/>
        <Property Name="TotalNetAmount" Type="Edm.Decimal" Precision="16" Scale="3"/>
        <Property Name="TransactionCurrency" Type="Edm.String" MaxLength="5"/>
        <Property Name="SalesOrganization" Type="Edm.String" MaxLength="4"/>
        <Property Name="OverallSDProcessStatus" Type="Edm.String" MaxLength="1"/>
        <NavigationProperty Name="to_Item" ToRole="to_Item"/>
        <NavigationProperty Name="to_Partner" ToRole="to_Partner"/>
      </EntityType>
      <EntityType Name="A_SalesOrderItemType">
        <Key><PropertyRef Name="SalesOrder"/><PropertyRef Name="SalesOrderItem"/></Key>
        <Property Name="SalesOrder" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="SalesOrderItem" Type="Edm.String" Nullable="false" MaxLength="6"/>
        <Property Name="Material" Type="Edm.String" MaxLength="40"/>
        <Property Name="SalesOrderItemText" Type="Edm.String" MaxLength="40"/>
        <Property Name="RequestedQuantity" Type="Edm.Decimal" Precision="13" Scale="3"/>
        <Property Name="RequestedQuantityUnit" Type="Edm.String" MaxLength="3"/>
        <Property Name="NetAmount" Type="Edm.Decimal" Precision="16" Scale="3"/>
        <Property Name="TransactionCurrency" Type="Edm.String" MaxLength="5"/>
      </EntityType>
      <EntityContainer Name="API_SALES_ORDER_SRV_Entities" m:IsDefaultEntityContainer="true">
        <EntitySet Name="A_SalesOrder" EntityType="API_SALES_ORDER_SRV.A_SalesOrderType"/>
        <EntitySet Name="A_SalesOrderItem" EntityType="API_SALES_ORDER_SRV.A_SalesOrderItemType"/>
      </EntityContainer>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>""",

    "API_PRODUCT_SRV": """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices>
    <Schema Namespace="API_PRODUCT_SRV" xmlns="http://schemas.microsoft.com/ado/2008/09/edm">
      <EntityType Name="A_ProductType">
        <Key><PropertyRef Name="Product"/></Key>
        <Property Name="Product" Type="Edm.String" Nullable="false" MaxLength="40"/>
        <Property Name="ProductType" Type="Edm.String" MaxLength="4"/>
        <Property Name="BaseUnit" Type="Edm.String" MaxLength="3"/>
        <Property Name="ProductGroup" Type="Edm.String" MaxLength="9"/>
        <Property Name="GrossWeight" Type="Edm.Decimal" Precision="13" Scale="3"/>
        <Property Name="WeightUnit" Type="Edm.String" MaxLength="3"/>
        <Property Name="IndustrySector" Type="Edm.String" MaxLength="1"/>
        <NavigationProperty Name="to_Description" ToRole="to_Description"/>
      </EntityType>
      <EntityType Name="A_ProductDescriptionType">
        <Key><PropertyRef Name="Product"/><PropertyRef Name="Language"/></Key>
        <Property Name="Product" Type="Edm.String" Nullable="false" MaxLength="40"/>
        <Property Name="Language" Type="Edm.String" Nullable="false" MaxLength="2"/>
        <Property Name="ProductDescription" Type="Edm.String" MaxLength="40"/>
      </EntityType>
      <EntityContainer Name="API_PRODUCT_SRV_Entities" m:IsDefaultEntityContainer="true">
        <EntitySet Name="A_Product" EntityType="API_PRODUCT_SRV.A_ProductType"/>
        <EntitySet Name="A_ProductDescription" EntityType="API_PRODUCT_SRV.A_ProductDescriptionType"/>
      </EntityContainer>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>""",

    "API_PURCHASEORDER_PROCESS_SRV": """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices>
    <Schema Namespace="API_PURCHASEORDER_PROCESS_SRV" xmlns="http://schemas.microsoft.com/ado/2008/09/edm">
      <EntityType Name="A_PurchaseOrderType">
        <Key><PropertyRef Name="PurchaseOrder"/></Key>
        <Property Name="PurchaseOrder" Type="Edm.String" Nullable="false" MaxLength="10"/>
        <Property Name="PurchaseOrderType" Type="Edm.String" MaxLength="4"/>
        <Property Name="Supplier" Type="Edm.String" MaxLength="10"/>
        <Property Name="CompanyCode" Type="Edm.String" MaxLength="4"/>
        <Property Name="PurchasingOrganization" Type="Edm.String" MaxLength="4"/>
        <Property Name="PurchasingGroup" Type="Edm.String" MaxLength="3"/>
        <Property Name="CreationDate" Type="Edm.DateTime"/>
        <Property Name="NetPaymentAmount" Type="Edm.Decimal" Precision="14" Scale="3"/>
        <Property Name="DocumentCurrency" Type="Edm.String" MaxLength="5"/>
      </EntityType>
      <EntityContainer Name="API_PURCHASEORDER_PROCESS_SRV_Entities" m:IsDefaultEntityContainer="true">
        <EntitySet Name="A_PurchaseOrder" EntityType="API_PURCHASEORDER_PROCESS_SRV.A_PurchaseOrderType"/>
      </EntityContainer>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>""",
}


def _odata_collection(records: list, top: int | None = None) -> dict:
    """Wrap a list of records in the OData V2 d.results envelope."""
    subset = records[:top] if top else records
    return {"d": {"results": subset}}


def _odata_single(record: dict) -> dict:
    """Wrap a single record in the OData V2 d envelope."""
    return {"d": record}


def _odata_error(code: int, message: str) -> dict:
    """Return an OData V2-shaped error body."""
    return {
        "error": {
            "code": str(code),
            "message": {"lang": "en", "value": message},
        }
    }


class MockHandler(BaseHTTPRequestHandler):
    """HTTP request handler that serves fake SAP OData V2 responses."""

    def log_message(self, format, *args):  # noqa: A002
        # Print a compact log line so the terminal stays readable.
        print(f"[mock] {self.command} {self.path} → {args[1] if len(args) > 1 else ''}")

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        # Must start with the OData base path
        if not path.startswith(ODATA_BASE):
            self._send(404, _odata_error(404, f"Path not found: {path}"))
            return

        # Strip the base prefix to get "<SERVICE>/<EntitySet>" or "<SERVICE>/<EntitySet>('<key>')"
        remainder = path[len(ODATA_BASE):]

        # Check for $metadata request: <SERVICE>/$metadata
        if remainder.endswith("/$metadata"):
            service_name = remainder[:-len("/$metadata")]
            if service_name in METADATA_STUBS:
                xml = METADATA_STUBS[service_name].encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(xml)))
                self.end_headers()
                self.wfile.write(xml)
            else:
                self._send(404, _odata_error(404, f"Service not found: {service_name}"))
            return

        # Check for single-entity key pattern: EntitySet('key')
        single_key = None
        for route_key in ROUTES:
            entity_set = route_key.split("/")[1]
            prefix = route_key + "('"
            if remainder.startswith(prefix) and remainder.endswith("')"):
                single_key = remainder[len(prefix):-2]
                route = ROUTES[route_key]
                record = next(
                    (r for r in route["data"] if r[route["key_field"]] == single_key),
                    None,
                )
                if record is None:
                    self._send(
                        404,
                        _odata_error(404, f"{entity_set} with key '{single_key}' not found"),
                    )
                else:
                    self._send(200, _odata_single(record))
                return

        # Collection request
        if remainder in ROUTES:
            route = ROUTES[remainder]
            top_param = qs.get("$top", [None])[0]
            top = int(top_param) if top_param else None

            # Optional $filter for business partner name search
            filter_param = qs.get("$filter", [None])[0]
            records = route["data"]
            if filter_param and "substringof" in filter_param:
                # Extract the search term from substringof('term', Field)
                try:
                    term = filter_param.split("substringof('")[1].split("'")[0].lower()
                    name_field = "BusinessPartnerFullName"
                    records = [r for r in records if term in r.get(name_field, "").lower()]
                except IndexError:
                    pass  # Malformed filter — return all records

            # Optional $filter for sales order customer
            if filter_param and "SoldToParty eq" in filter_param:
                try:
                    customer = filter_param.split("SoldToParty eq '")[1].split("'")[0]
                    records = [r for r in records if r.get("SoldToParty") == customer]
                except IndexError:
                    pass

            self._send(200, _odata_collection(records, top))
            return

        self._send(404, _odata_error(404, f"Unknown entity set: {remainder}"))

    def _send(self, status: int, body: dict):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    server = HTTPServer(("localhost", MOCK_PORT), MockHandler)
    print(f"SAP OData mock server running on http://localhost:{MOCK_PORT}")
    print("Set SAP_MOCK=true in odata-server/.env to use this instead of the real SAP host.")
    print("Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nMock server stopped.")

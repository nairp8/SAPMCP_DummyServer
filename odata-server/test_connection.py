import httpx
import os
import sys
from dotenv import load_dotenv

print("Script started")

result = load_dotenv()
print(f"dotenv loaded: {result}")

host = os.getenv("SAP_HOST")
user = os.getenv("SAP_USER")
pwd = os.getenv("SAP_PASSWORD")
client = os.getenv("SAP_CLIENT", "100")

print(f"Host: {host}")
print(f"User: {user}")
print(f"Client: {client}")
print(f"Password set: {pwd is not None}")

if not host or not user or not pwd:
    print("ERROR: Missing credentials in .env file")
    sys.exit(1)

print("Making SAP request...")

try:
    r = httpx.get(
        f"{host}/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner",
        params={"$top": "3", "$format": "json"},
        headers={"sap-client": client},
        auth=(user, pwd),
        verify=False,
        timeout=30,
    )
    print(f"Status: {r.status_code}")
    print(r.text[:500])
except Exception as e:
    print(f"ERROR: {type(e).__name__}: {e}")
import json
import requests
from mcp.server.fastmcp import FastMCP
from configs.settings import MOCK_ERP_URL

mcp_server = FastMCP("InvoiceAuditorTools")


@mcp_server.tool(
    name="fetch_erp_po",
    description="Queries the Mock ERP platform for Purchase Order validation records by PO number.",
)
def fetch_erp_po(po_number: str) -> str:
    try:
        response = requests.get(f"{MOCK_ERP_URL}/po/{po_number}", timeout=5)
        if response.status_code == 200:
            return json.dumps(response.json())
        return json.dumps({"error": f"PO '{po_number}' not found in ERP"})
    except Exception as e:
        return json.dumps({"error": f"ERP API connection failed via MCP: {str(e)}"})


@mcp_server.tool(
    name="fetch_erp_vendor",
    description="Queries the Mock ERP Vendor Master record by vendor_id.",
)
def fetch_erp_vendor(vendor_id: str) -> str:
    try:
        response = requests.get(f"{MOCK_ERP_URL}/vendor/{vendor_id}", timeout=5)
        if response.status_code == 200:
            return json.dumps(response.json())
        return json.dumps({"error": f"Vendor '{vendor_id}' not found in ERP"})
    except Exception as e:
        return json.dumps({"error": f"ERP Vendor lookup failed via MCP: {str(e)}"})


if __name__ == "__main__":
    mcp_server.run()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import json
from pathlib import Path

app = FastAPI(
    title="AI Invoice Auditor — Mock ERP API",
    version="1.0.0",
    description="Synthetic Purchase Order, Vendor Master, and SKU Master service for MCP invoice reconciliation.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_FOLDER = Path(__file__).resolve().parent.parent / "data" / "ERP_mockdata"


def load_json(filename: str):
    file_path = DATA_FOLDER / filename
    if not file_path.exists():
        return []
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/health")
def health():
    pos = load_json("PO Records.json")
    vendors = load_json("vendors.json")
    skus = load_json("sku_master.json")
    return {
        "status": "ok",
        "po_count": len(pos),
        "vendor_count": len(vendors),
        "sku_count": len(skus),
    }


@app.get("/pos")
def list_pos():
    return load_json("PO Records.json")


@app.get("/vendors")
def list_vendors():
    return load_json("vendors.json")


@app.get("/skus")
def list_skus():
    return load_json("sku_master.json")


@app.get("/po/{po_number}")
def get_po(po_number: str):
    for po in load_json("PO Records.json"):
        if po["po_number"].upper() == po_number.upper():
            return po
    raise HTTPException(status_code=404, detail=f"PO {po_number} not found")


@app.get("/vendor/{vendor_id}")
def get_vendor(vendor_id: str):
    for vendor in load_json("vendors.json"):
        if vendor["vendor_id"].upper() == vendor_id.upper():
            return vendor
    raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")


@app.get("/sku/{item_code}")
def get_sku(item_code: str):
    for sku in load_json("sku_master.json"):
        if sku["item_code"].upper() == item_code.upper():
            return sku
    raise HTTPException(status_code=404, detail=f"SKU {item_code} not found")

# Audit Report: Invoice INV-2026-1001

## Executive Summary
Automated multi-agent compliance audit for invoice **INV-2026-1001** submitted by **Global Logistics Ltd** (`VEND-001`) on **2026-03-14** referencing Purchase Order **PO-1001**. Final disposition: **APPROVE** (Validation Status: `PASSED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `INV-2026-1001` |
| Invoice Date | 2026-03-14 |
| Vendor | Global Logistics Ltd (`VEND-001`) |
| PO Reference | `PO-1001` |
| Currency | `USD` |
| Subtotal | USD 1,410.00 |
| Tax Amount | USD 141.00 |
| Grand Total | **USD 1,551.00** |
| Source Language | `EN` (Confidence: `0.94`) |

### Line Items (3)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-001 | Pallet Wrapping Film | 50 | USD 12.00 | USD 600.00 |
| SKU-002 | Industrial Gloves | 120 | USD 3.00 | USD 360.00 |
| SKU-003 | Safety Helmets | 30 | USD 15.00 | USD 450.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency USD is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 3 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 1410.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 1551.00. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1001 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-001 verified against PO. |
| `ERP_LINE_TOLERANCE` | **PASS** | All SKUs within 0% qty and ±5% price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| None | N/A | — | — | None | Zero discrepancies detected against Mock ERP. |

## Recommendation: **APPROVE**
- All header, arithmetic, and ERP `PO-1001` line-item tolerance rules passed.
- Language normalization (EN -> EN) achieved 0.94 confidence.

### Normalized Invoice Text
```text
Vendor Name: Global Logistics Ltd | Vendor ID: VEND-001
12 Harbor Street, London, UK
Invoice No: INV-2026-1001
Invoice Date: 2026-03-14
PO Reference: PO-1001
Currency: USD
------------------------------------------------------------
Item Code | Description | Qty | Unit Price | Total
SKU-001 | Pallet Wrapping Film | 50 | $12.00 | $600.00
SKU-002 | Industrial Gloves | 120 | $3.00 | $360.00
SKU-003 | Safety Helmets | 30 | $15.00 | $450.00
------------------------------------------------------------
Subtotal: $1410.00
Tax (10%): $141.00
Total Amount: $1551.00
```

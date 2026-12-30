# Audit Report: Invoice INV-2026-1005

## Executive Summary
Automated multi-agent compliance audit for invoice **INV-2026-1005** submitted by **SwiftMove Couriers** (`VEND-005`) on **2026-04-22** referencing Purchase Order **PO-1005**. Final disposition: **MANUAL REVIEW** (Validation Status: `FAILED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `INV-2026-1005` |
| Invoice Date | 2026-04-22 |
| Vendor | SwiftMove Couriers (`VEND-005`) |
| PO Reference | `PO-1005` |
| Currency | `USD` |
| Subtotal | USD 264.00 |
| Tax Amount | USD 26.40 |
| Grand Total | **USD 290.40** |
| Source Language | `EN` (Confidence: `0.80`) |

### Line Items (2)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-401 | Fuel Surcharge | 1 | USD 120.00 | USD 120.00 |
| SKU-402 | Express Delivery Boxes | 32 | USD 4.50 | USD 144.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency USD is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 2 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 264.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 290.40. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1005 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-005 verified against PO. |
| `ERP_LINE_TOLERANCE` | **FAIL** | One or more line items breached ERP quantity/price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| `SKU-402.qty` | QUANTITY_VARIANCE | 32 | 25 | **High** | SKU-402 quantity 32 differs from PO-1005 quantity 25 (tolerance 0%). |

## Recommendation: **MANUAL REVIEW**
- SKU-402 quantity 32 differs from PO-1005 quantity 25 (tolerance 0%).

### Normalized Invoice Text
```text
Vendor Name: SwiftMove Couriers | Vendor ID: VEND-005
88 Express Lane, Chicago, USA
Invoice No: INV-2026-1005
Invoice Date: 2026-04-22
PO Reference: PO-1005
Currency: USD
SKU-401 | Fuel Surcharge | 1 | $120.00 | $120.00
SKU-402 | Express Delivery Boxes | 32 | $4.50 | $144.00
Subtotal: $264.00
Tax (10%): $26.40
Total Amount: $290.40
```

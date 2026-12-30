# Audit Report: Invoice RE-2026-1004

## Executive Summary
Automated multi-agent compliance audit for invoice **RE-2026-1004** submitted by **Vendor ID: HafenLogistik GmbH | Vendor ID: VEND-004** (`VEND-004`) on **2026-04-18** referencing Purchase Order **PO-1004**. Final disposition: **MANUAL REVIEW** (Validation Status: `FAILED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `RE-2026-1004` |
| Invoice Date | 2026-04-18 |
| Vendor | Vendor ID: HafenLogistik GmbH | Vendor ID: VEND-004 (`VEND-004`) |
| PO Reference | `PO-1004` |
| Currency | `EUR` |
| Subtotal | EUR 1,740.00 |
| Tax Amount | EUR 174.00 |
| Grand Total | **EUR 1,914.00** |
| Source Language | `DE` (Confidence: `0.74`) |

### Line Items (2)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-301 | Transport Crates | 40 | EUR 28.50 | EUR 1140.00 |
| SKU-302 | Safety Vests | 60 | EUR 10.00 | EUR 600.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency EUR is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 2 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 1740.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 1914.00. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1004 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-004 verified against PO. |
| `ERP_LINE_TOLERANCE` | **FAIL** | One or more line items breached ERP quantity/price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| `SKU-301.unit_price` | PRICE_VARIANCE_EXCEEDED | EUR 28.50 | EUR 25.00 | **Medium** | SKU-301 unit price 28.50 deviates from PO-1004 price 25.00 by 14.0% (tolerance ±5%). |

## Recommendation: **MANUAL REVIEW**
- SKU-301 unit price 28.50 deviates from PO-1004 price 25.00 by 14.0% (tolerance ±5%).

### Normalized Invoice Text
```text
Vendor ID: HafenLogistik GmbH | Vendor ID: VEND-004
Am Kai 55, Hamburg, Germany
Invoice No: RE-2026-1004
Invoice Date: 2026-04-18
PO Reference: PO-1004
Waehrung: EUR
------------------------------------------------------------
SKU-301 | Transport Crates | 40 | 28.50 | 1140.00
SKU-302 | Safety Vests | 60 | 10.00 | 600.00
------------------------------------------------------------
Subtotal: 1740.00
Tax (10%): 174.00
Total: 1914.00
```

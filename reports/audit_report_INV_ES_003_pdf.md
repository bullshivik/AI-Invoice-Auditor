# Audit Report: Invoice FAC-2026-003

## Executive Summary
Automated multi-agent compliance audit for invoice **FAC-2026-003** submitted by **Transporte Iberico S.A.** (`VEND-003`) on **2026-04-10** referencing Purchase Order **PO-1003**. Final disposition: **APPROVE** (Validation Status: `PASSED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `FAC-2026-003` |
| Invoice Date | 2026-04-10 |
| Vendor | Transporte Iberico S.A. (`VEND-003`) |
| PO Reference | `PO-1003` |
| Currency | `EUR` |
| Subtotal | EUR 340.00 |
| Tax Amount | EUR 34.00 |
| Grand Total | **EUR 374.00** |
| Source Language | `ES` (Confidence: `0.88`) |

### Line Items (2)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-201 | Cardboard Boxes | 100 | EUR 2.50 | EUR 250.00 |
| SKU-202 | Adhesive Labels | 300 | EUR 0.30 | EUR 90.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency EUR is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 2 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 340.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 374.00. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1003 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-003 verified against PO. |
| `ERP_LINE_TOLERANCE` | **PASS** | All SKUs within 0% qty and ±5% price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| None | N/A | — | — | None | Zero discrepancies detected against Mock ERP. |

## Recommendation: **APPROVE**
- All header, arithmetic, and ERP `PO-1003` line-item tolerance rules passed.
- Language normalization (ES -> EN) achieved 0.88 confidence.

### Normalized Invoice Text
```text
Vendor: Transporte Iberico S.A. | Codigo de Vendor: VEND-003
Avenida del Puerto 89, Valencia, Spain
Invoice No: FAC-2026-003
Invoice Date: 2026-04-10
PO Reference: PO-1003
Currency: EUR
------------------------------------------------------------
SKU-201 | Cardboard Boxes | 100 | 2.50 | 250.00
SKU-202 | Adhesive Labels | 300 | 0.30 | 90.00
------------------------------------------------------------
Subtotal: 340.00
Tax (10%): 34.00
Total: 374.00
```

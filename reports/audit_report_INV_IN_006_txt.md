# Audit Report: Invoice INV-IN-2026-006

## Executive Summary
Automated multi-agent compliance audit for invoice **INV-IN-2026-006** submitted by **OceanFreight Pvt Ltd** (`VEND-006`) on **2026-04-25** referencing Purchase Order **PO-1006**. Final disposition: **APPROVE** (Validation Status: `PASSED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `INV-IN-2026-006` |
| Invoice Date | 2026-04-25 |
| Vendor | OceanFreight Pvt Ltd (`VEND-006`) |
| PO Reference | `PO-1006` |
| Currency | `INR` |
| Subtotal | INR 40,000.00 |
| Tax Amount | INR 4,000.00 |
| Grand Total | **INR 44,000.00** |
| Source Language | `EN` (Confidence: `0.94`) |

### Line Items (1)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-501 | Container Transport | 5 | INR 8000.00 | INR 40000.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency INR is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 1 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 40000.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 44000.00. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1006 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-006 verified against PO. |
| `ERP_LINE_TOLERANCE` | **PASS** | All SKUs within 0% qty and ±5% price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| None | N/A | — | — | None | Zero discrepancies detected against Mock ERP. |

## Recommendation: **APPROVE**
- All header, arithmetic, and ERP `PO-1006` line-item tolerance rules passed.
- Language normalization (EN -> EN) achieved 0.94 confidence.

### Normalized Invoice Text
```text
Vendor Name: OceanFreight Pvt Ltd | Vendor ID: VEND-006
Nariman Point, Mumbai, India
Invoice No: INV-IN-2026-006
Invoice Date: 2026-04-25
PO Reference: PO-1006
Currency: INR
SKU-501 | Container Transport | 5 | 8000.00 | 40000.00
Subtotal: 40000.00
GST (10%): 4000.00
Total Amount: 44000.00
```

# Audit Report: Invoice FAC-FR-2026-008

## Executive Summary
Automated multi-agent compliance audit for invoice **FAC-FR-2026-008** submitted by **Vendor ID: Fret Maritime Lyon SARL | Vendor ID: VEND-008** (`VEND-008`) on **2026-04-28** referencing Purchase Order **PO-1008**. Final disposition: **APPROVE** (Validation Status: `PASSED`).

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `FAC-FR-2026-008` |
| Invoice Date | 2026-04-28 |
| Vendor | Vendor ID: Fret Maritime Lyon SARL | Vendor ID: VEND-008 (`VEND-008`) |
| PO Reference | `PO-1008` |
| Currency | `EUR` |
| Subtotal | EUR 830.00 |
| Tax Amount | EUR 83.00 |
| Grand Total | **EUR 913.00** |
| Source Language | `FR` (Confidence: `0.88`) |

### Line Items (2)
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
| SKU-701 | Customs Brokerage Handling | 2 | EUR 275.00 | EUR 550.00 |
| SKU-702 | RFID Dock Seals | 80 | EUR 3.50 | EUR 280.00 |

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
| `HEADER_COMPLETENESS` | **PASS** | All mandatory header fields present. |
| `ACCEPTED_CURRENCY` | **PASS** | Currency EUR is policy-approved. |
| `LINE_ITEMS_PRESENT` | **PASS** | 2 line item(s) parsed. |
| `SUBTOTAL_CALCULATION` | **PASS** | Subtotal verified at 830.00. |
| `TOTAL_ARITHMETIC` | **PASS** | Grand total verified at 913.00. |
| `ERP_PO_LOOKUP` | **PASS** | Matched ERP PO-1008 (embedded_erp_fallback). |
| `ERP_VENDOR_MATCH` | **PASS** | Vendor VEND-008 verified against PO. |
| `ERP_LINE_TOLERANCE` | **PASS** | All SKUs within 0% qty and ±5% price tolerances. |

### Missing Mandatory Fields
- None

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
| None | N/A | — | — | None | Zero discrepancies detected against Mock ERP. |

## Recommendation: **APPROVE**
- All header, arithmetic, and ERP `PO-1008` line-item tolerance rules passed.
- Language normalization (FR -> EN) achieved 0.88 confidence.

### Normalized Invoice Text
```text
Vendor ID: Fret Maritime Lyon SARL | Vendor ID: VEND-008
24 Quai Rambaud, Lyon, France
Invoice No: FAC-FR-2026-008
Invoice Date: 2026-04-28
PO Reference: PO-1008
Currency: EUR
SKU-701 | Customs Brokerage Handling | 2 | 275.00 | 550.00
SKU-702 | RFID Dock Seals | 80 | 3.50 | 280.00
Subtotal: 830.00
Tax (10%): 83.00
Total: 913.00
```

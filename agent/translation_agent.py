import json
import os
import re
from typing import Dict, Any, Tuple
from langdetect import detect
import litellm
from configs.prompts import TRANSLATION_PROMPT_TEMPLATE
from configs.settings import LITELLM_MODEL, AWS_REGION
from agent.telemetry import observe


class SecurityException(Exception):
    pass


class ResponsibleAIGuardrails:
    INJECTION_PATTERNS = [
        r"ignore\s+(?:all\s+)?previous\s+instructions",
        r"system\s+override",
        r"make\s+total\s+zero",
        r"bypass\s+(?:erp|validation|audit)",
        r"auto[- ]?approve\s+immediately",
    ]

    @classmethod
    def inspect_input_anomalies(cls, text: str) -> None:
        for pattern in cls.INJECTION_PATTERNS:
            if re.search(pattern, text or "", re.IGNORECASE):
                raise SecurityException(
                    f"RAI Guardrail Intercept: Prompt-injection or override payload blocked (pattern: {pattern})."
                )

    @staticmethod
    def verify_output_faithfulness(original_text: str, translated_text: str) -> str:
        original_ids = {
            m.upper() for m in re.findall(r"\b(?:PO|VEND|SKU)-\d+\b", original_text or "", re.IGNORECASE)
        }
        translated_ids = {
            m.upper() for m in re.findall(r"\b(?:PO|VEND|SKU)-\d+\b", translated_text or "", re.IGNORECASE)
        }
        if not original_ids.issubset(translated_ids):
            missing = sorted(original_ids - translated_ids)
            raise ValueError(f"RAI Error: Compliance identifiers dropped during translation: {missing}")
        return translated_text


MULTILINGUAL_LEXICON = [
    # Spanish -> English
    (r"\bFactura\s*N[oº°.]*\b", "Invoice No"),
    (r"\bFactura\b", "Invoice"),
    (r"\bFecha(?:\s+de\s+emisi[oó]n)?\b", "Invoice Date"),
    (r"\bProveedor\b", "Vendor"),
    (r"\bC[oó]digo\s+de\s+Proveedor\b", "Vendor ID"),
    (r"\bReferencia\s+de\s+Pedido\b", "PO Reference"),
    (r"\bPedido\b", "PO Number"),
    (r"\bMoneda\b", "Currency"),
    (r"\bCajas\s+de\s+cart[oó]n\b", "Cardboard Boxes"),
    (r"\bEtiquetas\s+adhesivas\b", "Adhesive Labels"),
    (r"\bCantidad\b", "Quantity"),
    (r"\bPrecio\s+Unitario\b", "Unit Price"),
    (r"\bImpuesto\b|\bIVA\b", "Tax"),
    # German -> English
    (r"\bRechnungsnummer\b|\bRechnung\s*Nr\.?\b", "Invoice No"),
    (r"\bRechnungsdatum\b|\bDatum\b", "Invoice Date"),
    (r"\bLieferant\s*-\s*ID\b", "Vendor ID"),
    (r"\bLieferant\b", "Vendor Name"),
    (r"\bBestellnummer\b|\bBestellreferenz\b", "PO Reference"),
    (r"\bW[aä]hrung\b|\bWaehrung\b", "Currency"),
    (r"\bTransportkisten\b", "Transport Crates"),
    (r"\bSicherheitswesten\b", "Safety Vests"),
    (r"\bZwischensumme\b", "Subtotal"),
    (r"\bMwSt\.?\b|\bSteuer\b", "Tax"),
    (r"\bGesamtbetrag\b|\bGesamt\b", "Total"),
    # French -> English
    (r"\bFacture\s*N[oº°.]*\b", "Invoice No"),
    (r"\bDate\s+de\s+facture\b", "Invoice Date"),
    (r"\bFournisseur\b", "Vendor Name"),
    (r"\bBon\s+de\s+commande\b|\bCommande\b", "PO Reference"),
    (r"\bDevise\b", "Currency"),
    (r"\bFrais\s+de\s+courtage\s+en\s+douane\b", "Customs Brokerage Handling"),
    (r"\bScell[eé]s\s+de\s+quai\s+RFID\b", "RFID Dock Seals"),
    (r"\bSous-total\b", "Subtotal"),
    (r"\bTVA\b", "Tax"),
]


def _cloud_llm_configured() -> bool:
    return bool(os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"))


def _deterministic_translate(text: str) -> str:
    out = text
    for pattern, repl in MULTILINGUAL_LEXICON:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)
    return out


def _detect_language_safe(text: str) -> str:
    lowered = (text or "").lower()
    if any(w in lowered for w in ["factura", "cajas de cart", "etiquetas adhesivas", "iva"]):
        return "es"
    if any(w in lowered for w in ["rechnungsnummer", "transportkisten", "sicherheitswesten", "mwst", "zwischensumme"]):
        return "de"
    if any(w in lowered for w in ["facture", "fournisseur", "bon de commande", "sous-total", "scell"]):
        return "fr"
    try:
        lang = detect(text)
        return lang if lang in {"en", "es", "de", "fr"} else "en"
    except Exception:
        return "en"


def _parse_num(raw: str) -> float:
    cleaned = re.sub(r"[^0-9.,-]", "", raw or "")
    if not cleaned:
        return 0.0
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = ".".join(parts)
        else:
            cleaned = "".join(parts)
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def parse_invoice_fields_deterministic(translated_text: str, source_language: str = "en") -> Dict[str, Any]:
    text = translated_text or ""

    inv_match = re.search(
        r"(?:Invoice\s*(?:No\.?|Number|#)?|Factura\s*N[oº°.]*|FAC|INV)\s*[:#-]?\s*([A-Z]{2,5}[-_][A-Z0-9-]+)",
        text,
        re.IGNORECASE,
    )
    invoice_no = inv_match.group(1).strip() if inv_match else ""

    po_match = re.search(r"\b(PO-\d{3,6})\b", text, re.IGNORECASE)
    po_number = po_match.group(1).upper() if po_match else ""

    vend_match = re.search(r"\b(VEND-\d{3,6})\b", text, re.IGNORECASE)
    vendor_id = vend_match.group(1).upper() if vend_match else ""

    vendor_name = ""
    vname_match = re.search(r"Vendor(?:\s+Name)?\s*:\s*(.+)", text, re.IGNORECASE)
    if vname_match:
        vendor_name = vname_match.group(1).split("|")[0].strip()
    else:
        for line in [ln.strip() for ln in text.splitlines() if ln.strip()]:
            if not any(k in line.lower() for k in ["invoice", "date:", "po ", "po-", "item code", "---"]):
                vendor_name = line
                break

    date_match = re.search(
        r"(?:Invoice\s+Date|Date)\s*:\s*([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}[\s/-][A-Za-z]+[\s/-][0-9]{4}|[A-Za-z]+\s+[0-9]{1,2},\s*[0-9]{4})",
        text,
        re.IGNORECASE,
    )
    invoice_date = date_match.group(1).strip() if date_match else ""

    curr_match = re.search(r"\b(USD|EUR|INR|GBP|JPY|CAD|AUD)\b", text)
    if curr_match:
        currency = curr_match.group(1).upper()
    elif "€" in text:
        currency = "EUR"
    elif "₹" in text:
        currency = "INR"
    elif "£" in text:
        currency = "GBP"
    elif "¥" in text:
        currency = "JPY"
    elif "$" in text:
        currency = "USD"
    else:
        currency = ""

    # Vendor inference from ERP vendor names if vendor_id wasn't explicitly printed on the PDF
    if not vendor_id:
        known_vendors = {
            "global logistics": ("VEND-001", "Global Logistics Ltd"),
            "blueocean": ("VEND-002", "BlueOcean Transport Co."),
            "iberico": ("VEND-003", "Transporte Ibérico S.A."),
            "iberian transport": ("VEND-003", "Transporte Ibérico S.A."),
            "hafenlogistik": ("VEND-004", "HafenLogistik GmbH"),
            "harbor logistics": ("VEND-004", "HafenLogistik GmbH"),
            "swiftmove": ("VEND-005", "SwiftMove Couriers"),
            "oceanfreight": ("VEND-006", "OceanFreight Pvt Ltd"),
            "thames coldchain": ("VEND-007", "Thames ColdChain PLC"),
            "fret maritime": ("VEND-008", "Fret Maritime Lyon SARL"),
        }
        lower_txt = text.lower()
        for key, (vid, vlabel) in known_vendors.items():
            if key in lower_txt:
                vendor_id = vid
                if not vendor_name:
                    vendor_name = vlabel
                break

    line_items = []
    # Pattern A: Pipe-separated or whitespace-separated SKU table rows:
    # SKU-201 | Cardboard Boxes | 100 | 2.50 | 250.00
    row_pattern = re.compile(
        r"\b(SKU-\d{3,5})\b\s*[|\t,]?\s*([A-Za-z0-9 ,./()'-]+?)\s*[|\t,]+\s*(\d+(?:\.\d+)?)\s*[|\t,]+\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)[$€₹£¥]?(?:\s*[|\t,]+\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)[$€₹£¥]?)?",
        re.IGNORECASE,
    )
    for m in row_pattern.finditer(text):
        code = m.group(1).upper()
        desc = m.group(2).strip(" |-:")
        qty = _parse_num(m.group(3))
        unit_price = _parse_num(m.group(4))
        line_total = _parse_num(m.group(5)) if m.group(5) else round(qty * unit_price, 2)
        line_items.append(
            {
                "item_code": code,
                "description": desc,
                "qty": int(qty) if qty.is_integer() else qty,
                "unit_price": round(unit_price, 2),
                "total": round(line_total, 2),
            }
        )

    # Pattern B: Single-item block format (e.g. Item Code: SKU-101, Quantity: 200, Unit Price: $1.25)
    if not line_items:
        sku_m = re.search(r"\b(SKU-\d{3,5})\b", text, re.IGNORECASE)
        desc_m = re.search(r"Description\s*:\s*(.+)", text, re.IGNORECASE)
        qty_m = re.search(r"Quantity\s*:\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
        up_m = re.search(r"Unit\s*Price\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
        if sku_m and qty_m and up_m:
            q = _parse_num(qty_m.group(1))
            u = _parse_num(up_m.group(1))
            line_items.append(
                {
                    "item_code": sku_m.group(1).upper(),
                    "description": desc_m.group(1).strip() if desc_m else sku_m.group(1).upper(),
                    "qty": int(q) if q.is_integer() else q,
                    "unit_price": round(u, 2),
                    "total": round(q * u, 2),
                }
            )

    sub_m = re.search(r"Subtotal\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
    tax_m = re.search(r"(?:Tax|VAT|GST)(?:\s*\([^)]*\))?\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
    tot_m = re.search(r"(?:Grand\s+Total|(?<!Sub)Total(?:\s+Amount)?)\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)

    computed_sub = round(sum(item["total"] for item in line_items), 2)
    subtotal = round(_parse_num(sub_m.group(1)), 2) if sub_m else computed_sub
    tax_amount = round(_parse_num(tax_m.group(1)), 2) if tax_m else 0.0
    total_amount = round(_parse_num(tot_m.group(1)), 2) if tot_m else round(subtotal + tax_amount, 2)

    return {
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "vendor_id": vendor_id,
        "vendor_name": vendor_name,
        "po_number": po_number,
        "currency": currency,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "total_amount": total_amount,
        "source_language": source_language,
        "translated_text": text,
        "line_items": line_items,
    }


class TranslationAgent:
    """Multilingual Translation Agent with Responsible AI Guardrails and offline-safe fallback."""

    def __init__(self):
        self.model_gateway = LITELLM_MODEL

    @observe(name="Lang-Bridge Tool Execution")
    def lang_bridge_tool(self, text: str) -> Tuple[str, str]:
        if not text or not text.strip():
            return "", "en"

        ResponsibleAIGuardrails.inspect_input_anomalies(text)
        source_lang = _detect_language_safe(text)

        if source_lang == "en":
            return text, "en"

        if _cloud_llm_configured():
            prompt = TRANSLATION_PROMPT_TEMPLATE.format(invoice_text=text)
            try:
                response = litellm.completion(
                    model=self.model_gateway,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    aws_region_name=AWS_REGION,
                )
                translated_raw = response.choices[0].message.content.strip()
                if "[RAI_ALERT_PROPAGATED]" in translated_raw:
                    raise SecurityException("RAI Guardrail Intercept: LLM flagged embedded injection attempt.")
                verified = ResponsibleAIGuardrails.verify_output_faithfulness(text, translated_raw)
                return verified, source_lang
            except SecurityException:
                raise
            except Exception:
                pass

        translated_local = _deterministic_translate(text)
        verified_local = ResponsibleAIGuardrails.verify_output_faithfulness(text, translated_local)
        return verified_local, source_lang

    @observe(name="Structured Invoice Schema Extraction")
    def structure_invoice_tool(self, translated_text: str, source_lang: str = "en") -> Dict[str, Any]:
        deterministic = parse_invoice_fields_deterministic(translated_text, source_language=source_lang)
        if not _cloud_llm_configured():
            return deterministic

        prompt = f"""Extract structured JSON from the invoice text below. Return ONLY valid JSON matching keys:
invoice_no, invoice_date, vendor_id, vendor_name, po_number, currency, subtotal, tax_amount, total_amount, line_items (list of item_code, description, qty, unit_price, total).

Invoice Text:
{translated_text}"""
        try:
            response = litellm.completion(
                model=self.model_gateway,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                aws_region_name=AWS_REGION,
            )
            cleaned = response.choices[0].message.content.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("```json")[-1].split("```")[0].strip()
            parsed = json.loads(cleaned)
            for k, v in deterministic.items():
                if not parsed.get(k):
                    parsed[k] = v
            parsed["translated_text"] = translated_text
            parsed["source_language"] = source_lang
            return parsed
        except Exception:
            return deterministic

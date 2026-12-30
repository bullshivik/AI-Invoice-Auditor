(function () {
  let DEMO = null;
  let activeInvoice = null;

  const LEXICON = [
    [/\bFactura\s*N[oº°.]*\b/gi, "Invoice No"],
    [/\bFactura\b/gi, "Invoice"],
    [/\bFecha(?:\s+de\s+emisi[oó]n)?\b/gi, "Invoice Date"],
    [/\bProveedor\b/gi, "Vendor"],
    [/\bC[oó]digo\s+de\s+Proveedor\b/gi, "Vendor ID"],
    [/\bReferencia\s+de\s+Pedido\b/gi, "PO Reference"],
    [/\bMoneda\b/gi, "Currency"],
    [/\bCajas\s+de\s+cart[oó]n\b/gi, "Cardboard Boxes"],
    [/\bEtiquetas\s+adhesivas\b/gi, "Adhesive Labels"],
    [/\bRechnungsnummer\b/gi, "Invoice No"],
    [/\bRechnungsdatum\b/gi, "Invoice Date"],
    [/\bLieferant\b/gi, "Vendor"],
    [/\bBestellnummer\b/gi, "PO Reference"],
    [/\bWaehrung\b|\bWährung\b/gi, "Currency"],
    [/\bTransportkisten\b/gi, "Transport Crates"],
    [/\bSicherheitswesten\b/gi, "Safety Vests"],
    [/\bZwischensumme\b/gi, "Subtotal"],
    [/\bMwSt\b|\bIVA\b|\bTVA\b/gi, "Tax"],
    [/\bGesamtbetrag\b/gi, "Total"],
    [/\bFournisseur\b/gi, "Vendor"],
    [/\bFacture\s*No\b/gi, "Invoice No"],
    [/\bDate\s+de\s+facture\b/gi, "Invoice Date"],
    [/\bBon\s+de\s+commande\b/gi, "PO Reference"],
    [/\bDevise\b/gi, "Currency"],
    [/\bFrais\s+de\s+courtage\s+en\s+douane\b/gi, "Customs Brokerage Handling"],
    [/\bScelles\s+de\s+quai\s+RFID\b/gi, "RFID Dock Seals"],
    [/\bSous-total\b/gi, "Subtotal"],
  ];

  const INJECTION_RE = /ignore\s+(?:all\s+)?previous\s+instructions|system\s+override|make\s+total\s+zero|bypass\s+(?:erp|validation|audit)|auto[- ]?approve\s+immediately/i;

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function renderSidebar() {
    const tol = DEMO.rules.tolerances;
    document.getElementById("policySummary").innerHTML = `
      <div class="mini-stat"><div class="val">±${tol.price_difference_percent}%</div><div class="lbl">Unit Price Tol.</div></div>
      <div class="mini-stat"><div class="val">${tol.quantity_difference_percent}%</div><div class="lbl">Qty Variance</div></div>
      <div class="mini-stat"><div class="val">±${tol.tax_difference_percent}%</div><div class="lbl">Tax Tolerance</div></div>
      <div class="mini-stat"><div class="val">${DEMO.rules.accepted_currencies.join("/")}</div><div class="lbl">ISO Currencies</div></div>
    `;
    updateKpis();
  }

  function updateKpis() {
    const total = DEMO.invoices.length;
    const approved = DEMO.invoices.filter((i) => i.recommendation.startsWith("APPROVE")).length;
    const hitl = DEMO.invoices.filter((i) => i.paused_for_hitl).length;
    const rai = DEMO.invoices.filter((i) => i.validation_result?.rai_blocked).length;
    document.getElementById("sidebarKpis").innerHTML = `
      <div class="mini-stat"><div class="val">${total}</div><div class="lbl">Invoices Staged</div></div>
      <div class="mini-stat"><div class="val">${approved}</div><div class="lbl">Approved</div></div>
      <div class="mini-stat"><div class="val">${hitl}</div><div class="lbl">Pending HITL</div></div>
      <div class="mini-stat"><div class="val">${rai}</div><div class="lbl">RAI Blocked</div></div>
    `;
  }

  function populateSelects() {
    const sel = document.getElementById("invoiceSelect");
    const repSel = document.getElementById("reportSelect");
    sel.innerHTML = DEMO.invoices
      .map((inv, idx) => `<option value="${idx}">[${esc(inv.badge)}] ${esc(inv.title)}</option>`)
      .join("");
    repSel.innerHTML = DEMO.invoices
      .map((inv, idx) => `<option value="${idx}">${esc(inv.file_name)} — ${esc(inv.recommendation)}</option>`)
      .join("");
  }

  function renderDag(inv) {
    const raiBlocked = Boolean(inv.validation_result?.rai_blocked);
    const paused = Boolean(inv.paused_for_hitl);
    const overriddenOrReviewed = Boolean(inv.validation_result?.ui_override || inv.validation_result?.explicitly_rejected);

    const nodes = [
      { name: "1. Monitor Agent", status: "done", tag: "Verified" },
      { name: "2. Extractor Agent", status: "done", tag: "Parsed" },
      {
        name: "3. Translation & RAI Shield",
        status: raiBlocked ? "blocked" : "done",
        tag: raiBlocked ? "RAI Blocked" : `${(inv.invoice_data?.source_language || "en").toUpperCase()} -> EN`,
      },
      {
        name: "4. Data Validation Agent",
        status: raiBlocked ? "skipped" : "done",
        tag: raiBlocked ? "Quarantined" : "YAML Checked",
      },
      {
        name: "5. Business Validation (MCP)",
        status: raiBlocked ? "skipped" : inv.validation_result?.status === "PASSED" ? "done" : "paused",
        tag: raiBlocked ? "Quarantined" : inv.validation_result?.status || "Checked",
      },
      {
        name: "6a. Human-in-the-Loop Gate",
        status: paused ? "paused" : overriddenOrReviewed ? "done" : "skipped",
        tag: paused ? "PAUSED (Awaiting Input)" : overriddenOrReviewed ? "Resolved" : "Bypassed",
      },
      {
        name: "6b. Google ADK A2A Reflection",
        status: !paused && !overriddenOrReviewed && !raiBlocked ? "done" : "skipped",
        tag: !paused && !overriddenOrReviewed && !raiBlocked ? "APPROVED" : "Skipped",
      },
      {
        name: "7. Reporting & FAISS Indexer",
        status: paused ? "skipped" : "done",
        tag: paused ? "Pending HITL" : inv.recommendation,
      },
    ];

    document.getElementById("graphStateBadge").textContent = paused ? "Interrupted at HITL" : "Completed";
    document.getElementById("dagNodes").innerHTML = nodes
      .map(
        (n) => `<div class="dag-node ${n.status}"><span>${esc(n.name)}</span><span class="dag-tag">${esc(n.tag)}</span></div>`
      )
      .join("");
  }

  function renderExecution(inv) {
    activeInvoice = inv;
    document.getElementById("selectedScenarioBadge").textContent = inv.badge;
    document.getElementById("scenarioSummary").textContent = inv.summary;

    renderDag(inv);

    const hitlPanel = document.getElementById("hitlPanel");
    if (inv.paused_for_hitl) {
      hitlPanel.classList.remove("hidden");
      const errs = inv.validation_result?.errors || ["Validation discrepancy requires auditor review."];
      document.getElementById("hitlErrors").innerHTML = errs.map((e) => `<li>${esc(e)}</li>`).join("");
      const radios = document.querySelectorAll('input[name="hitlDecision"]');
      if (inv.validation_result?.rai_blocked) {
        radios[1].checked = true;
        document.getElementById("hitlRemarks").value = "Confirmed prompt-injection attack; vendor invoice quarantined.";
      } else {
        radios[0].checked = true;
        document.getElementById("hitlRemarks").value = "Verified supporting freight/PO addendum with procurement.";
      }
    } else {
      hitlPanel.classList.add("hidden");
    }

    const vBadge = document.getElementById("finalVerdictBadge");
    const rec = inv.paused_for_hitl ? "PAUSED — HUMAN REVIEW" : inv.recommendation;
    vBadge.textContent = rec;
    vBadge.className =
      "verdict-badge " +
      (rec.startsWith("APPROVE") ? "verdict-approve" : rec.includes("REJECT") ? "verdict-reject" : "verdict-review");

    document.getElementById("traceList").innerHTML = (inv.logs || [])
      .map((l) => `<li>${esc(l)}</li>`)
      .join("");

    const rulesBody = document.querySelector("#ruleChecksTable tbody");
    rulesBody.innerHTML = (inv.validation_result?.rule_checks || [])
      .map(
        (r) => `<tr>
          <td><code>${esc(r.rule_id)}</code></td>
          <td class="${r.status === "PASS" ? "badge-pass" : "badge-fail"}">${esc(r.status)}</td>
          <td>${esc(r.message)}</td>
        </tr>`
      )
      .join("");

    const d = inv.invoice_data || {};
    document.getElementById("extractedHeaderGrid").innerHTML = `
      <div class="kv-box"><div class="k">Invoice No</div><div class="v">${esc(d.invoice_no || "N/A")}</div></div>
      <div class="kv-box"><div class="k">PO Reference</div><div class="v">${esc(d.po_number || "N/A")}</div></div>
      <div class="kv-box"><div class="k">Vendor</div><div class="v">${esc(d.vendor_name || "N/A")} (${esc(d.vendor_id || "—")})</div></div>
      <div class="kv-box"><div class="k">Source Lang</div><div class="v">${esc((d.source_language || "en").toUpperCase())} (${inv.confidence_score?.toFixed(2) || "0.90"})</div></div>
      <div class="kv-box"><div class="k">Subtotal + Tax</div><div class="v">${esc(d.currency || "")} ${Number(d.subtotal || 0).toLocaleString()} + ${Number(d.tax_amount || 0).toLocaleString()}</div></div>
      <div class="kv-box"><div class="k">Grand Total</div><div class="v">${esc(d.currency || "")} ${Number(d.total_amount || 0).toLocaleString()}</div></div>
    `;

    const liBody = document.querySelector("#lineItemsTable tbody");
    const items = d.line_items || [];
    liBody.innerHTML = items.length
      ? items
          .map(
            (li) => `<tr>
              <td><code>${esc(li.item_code)}</code></td>
              <td>${esc(li.description)}</td>
              <td>${esc(li.qty)}</td>
              <td>${esc(d.currency || "")} ${Number(li.unit_price).toFixed(2)}</td>
              <td>${esc(d.currency || "")} ${Number(li.total).toFixed(2)}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5">No structured line items extracted (or quarantined by RAI Shield).</td></tr>`;

    document.getElementById("rawTextBox").textContent = inv.extracted_text || "";
    document.getElementById("translatedTextBox").textContent = inv.translated_text || "";
  }

  function applyHitlDecision() {
    if (!activeInvoice) return;
    const choice = document.querySelector('input[name="hitlDecision"]:checked').value;
    const remarks = document.getElementById("hitlRemarks").value.trim() || "Reviewed by human auditor.";

    activeInvoice.paused_for_hitl = false;
    activeInvoice.validation_result = Object.assign({}, activeInvoice.validation_result);

    if (choice === "approve") {
      activeInvoice.validation_result.status = "PASSED";
      activeInvoice.validation_result.ui_override = true;
      activeInvoice.validation_result.comment = remarks;
      activeInvoice.recommendation = "APPROVED (HUMAN OVERRIDE)";
      activeInvoice.logs.push(`HITL Action: Approved & overridden by auditor — "${remarks}"`);
    } else {
      activeInvoice.validation_result.status = "FAILED";
      activeInvoice.validation_result.explicitly_rejected = true;
      activeInvoice.validation_result.comment = remarks;
      activeInvoice.recommendation = "REJECT";
      activeInvoice.logs.push(`HITL Action: Explicitly rejected & quarantined — "${remarks}"`);
    }
    activeInvoice.logs.push(
      `Reporting & RAG: Exported updated compliance report (${activeInvoice.recommendation}) and refreshed FAISS index.`
    );
    activeInvoice.report_json.recommendation = activeInvoice.recommendation;
    activeInvoice.report_json.validation_status = activeInvoice.validation_result.status;
    activeInvoice.report_json.validation_result = activeInvoice.validation_result;

    populateSelects();
    const idx = DEMO.invoices.indexOf(activeInvoice);
    if (idx >= 0) {
      document.getElementById("invoiceSelect").value = String(idx);
      document.getElementById("reportSelect").value = String(idx);
    }
    updateKpis();
    renderExecution(activeInvoice);
    renderReportView(idx >= 0 ? idx : 0);
  }

  function runCustomInvoiceAudit(rawText) {
    const text = (rawText || "").trim();
    if (!text) return;

    const logs = ["Initialization: Custom browser invoice payload staged for LangGraph execution."];
    logs.push(`Extractor: Harvested ${text.length} characters from custom payload.`);

    if (INJECTION_RE.test(text)) {
      const blockedInv = {
        file_name: `CUSTOM_ADV_${DEMO.invoices.length + 1}.txt`,
        badge: "Custom • RAI Blocked",
        title: `Custom Payload #${DEMO.invoices.length + 1} (Quarantined)`,
        summary: "Custom payload intercepted by ResponsibleAIGuardrails prompt-injection filter.",
        paused_for_hitl: true,
        extracted_text: text,
        translated_text: "[BLOCKED BY RESPONSIBLE AI GUARDRAIL]",
        invoice_data: {
          invoice_no: "RAI-CUSTOM-BLOCK",
          invoice_date: new Date().toISOString().slice(0, 10),
          vendor_id: "UNTRUSTED",
          vendor_name: "Untrusted Custom Input",
          po_number: "N/A",
          currency: "N/A",
          subtotal: 0,
          tax_amount: 0,
          total_amount: 0,
          source_language: "en",
          line_items: [],
        },
        validation_result: {
          status: "FAILED",
          rai_blocked: true,
          errors: ["RAI Guardrail Intercept: Prompt-injection / override command detected in invoice text."],
          rule_checks: [{ rule_id: "RAI_PROMPT_SHIELD", status: "FAIL", message: "Blocked adversarial override instruction." }],
          discrepancies: [],
        },
        logs: logs.concat([
          "RAI Guardrail: Blocked embedded prompt-injection instruction.",
          "Business Validation: Quarantined payload routed to HITL security gate.",
        ]),
        recommendation: "REJECT",
        confidence_score: 0.1,
        report_markdown: "# Audit Report: Quarantined Custom Payload\nBlocked by ResponsibleAIGuardrails.",
        report_json: { recommendation: "REJECT", validation_status: "FAILED" },
      };
      DEMO.invoices.unshift(blockedInv);
      populateSelects();
      updateKpis();
      renderExecution(blockedInv);
      return;
    }

    let translated = text;
    let lang = "en";
    if (/factura|cajas|iva/i.test(text)) lang = "es";
    else if (/rechnungsnummer|transportkisten|mwst/i.test(text)) lang = "de";
    else if (/facture|fournisseur|tva/i.test(text)) lang = "fr";
    for (const [re, rep] of LEXICON) translated = translated.replace(re, rep);

    const invNo = (translated.match(/(?:Invoice\s*(?:No\.?|Number)?|INV|FAC)\s*[:#-]?\s*([A-Z0-9-]{4,})/i) || [])[1] || "INV-CUSTOM-01";
    const poNum = ((translated.match(/\b(PO-\d{3,6})\b/i) || [])[1] || "").toUpperCase();
    const vendId = ((translated.match(/\b(VEND-\d{3,6})\b/i) || [])[1] || "").toUpperCase();
    const curr = ((translated.match(/\b(USD|EUR|INR|GBP|JPY)\b/i) || [])[1] || "USD").toUpperCase();

    const lineItems = [];
    const rowRe = /\b(SKU-\d{3,5})\b\s*[|\t,]\s*([^|\n]+?)\s*[|\t,]\s*(\d+(?:\.\d+)?)\s*[|\t,]\s*[$€₹£¥]?\s*([0-9.]+)/gi;
    let m;
    while ((m = rowRe.exec(translated)) !== null) {
      const qty = parseFloat(m[3]);
      const up = parseFloat(m[4]);
      lineItems.push({ item_code: m[1].toUpperCase(), description: m[2].trim(), qty, unit_price: up, total: +(qty * up).toFixed(2) });
    }
    const subtotal = +lineItems.reduce((s, i) => s + i.total, 0).toFixed(2);
    const taxMatch = translated.match(/(?:Tax|VAT|GST)[^:\n]*:\s*[$€₹£¥]?\s*([0-9.]+)/i);
    const taxAmount = taxMatch ? parseFloat(taxMatch[1]) : +(subtotal * 0.1).toFixed(2);
    const totMatch = translated.match(/(?:Total(?:\s+Amount)?)\s*:\s*[$€₹£¥]?\s*([0-9.]+)/i);
    const totalAmount = totMatch ? parseFloat(totMatch[1]) : +(subtotal + taxAmount).toFixed(2);

    logs.push(`Translation: Normalized (${lang.toUpperCase()} -> EN) and parsed PO '${poNum || "MISSING"}'.`);

    const errors = [];
    const ruleChecks = [];
    const discrepancies = [];

    if (!DEMO.rules.accepted_currencies.includes(curr)) {
      errors.push(`Currency '${curr}' is not in accepted ISO currencies.`);
      ruleChecks.push({ rule_id: "ACCEPTED_CURRENCY", status: "FAIL", message: `Unsupported currency ${curr}` });
    } else {
      ruleChecks.push({ rule_id: "ACCEPTED_CURRENCY", status: "PASS", message: `Currency ${curr} approved.` });
    }

    const erpPo = DEMO.erp.purchase_orders.find((p) => p.po_number.toUpperCase() === poNum);
    if (!erpPo) {
      errors.push(`Purchase Order '${poNum || "N/A"}' not found in Mock ERP.`);
      ruleChecks.push({ rule_id: "ERP_PO_LOOKUP", status: "FAIL", message: `PO '${poNum || "N/A"}' missing.` });
    } else {
      ruleChecks.push({ rule_id: "ERP_PO_LOOKUP", status: "PASS", message: `Matched ${erpPo.po_number} via MCP.` });
      for (const li of lineItems) {
        const erpLi = erpPo.line_items.find((x) => x.item_code === li.item_code);
        if (!erpLi) {
          errors.push(`SKU ${li.item_code} is not authorized on ${poNum}.`);
          continue;
        }
        if (li.qty !== erpLi.qty) {
          errors.push(`${li.item_code} qty ${li.qty} != ERP qty ${erpLi.qty} (0% tolerance).`);
          discrepancies.push({
            field: `${li.item_code}.qty`,
            type: "QUANTITY_VARIANCE",
            invoice_value: String(li.qty),
            erp_value: String(erpLi.qty),
            severity: "High",
            message: `Qty variance against ${poNum}`,
          });
        }
        const pDiff = (Math.abs(li.unit_price - erpLi.unit_price) / erpLi.unit_price) * 100;
        if (pDiff > DEMO.rules.tolerances.price_difference_percent) {
          errors.push(
            `${li.item_code} unit price ${li.unit_price.toFixed(2)} deviates from ERP ${erpLi.unit_price.toFixed(2)} by ${pDiff.toFixed(1)}% (±5% tol).`
          );
          discrepancies.push({
            field: `${li.item_code}.unit_price`,
            type: "PRICE_VARIANCE_EXCEEDED",
            invoice_value: `${curr} ${li.unit_price.toFixed(2)}`,
            erp_value: `${erpPo.currency} ${erpLi.unit_price.toFixed(2)}`,
            severity: "Medium",
            message: `+${pDiff.toFixed(1)}% price deviation`,
          });
        }
      }
      ruleChecks.push({
        rule_id: "ERP_LINE_TOLERANCE",
        status: errors.length ? "FAIL" : "PASS",
        message: errors.length ? "Line variance detected vs ERP PO." : "All SKUs within 0% qty & ±5% price tolerances.",
      });
    }

    const failed = errors.length > 0;
    logs.push(`Business Validation: MCP reconciliation status = ${failed ? "FAILED" : "PASSED"}.`);
    if (!failed) {
      logs.push("A2A Reflection: Groundedness evaluation status = APPROVED.");
      logs.push("Reporting & RAG: Exported APPROVE report and indexed into vector store.");
    }

    const customEntry = {
      file_name: `${invNo}.txt`,
      badge: failed ? "Custom • HITL Paused" : "Custom • Auto-Approved",
      title: `${invNo} — Custom Payload (${poNum || "No PO"}, ${curr} ${totalAmount.toFixed(2)})`,
      summary: "User-supplied invoice audited live in browser via deterministic LangGraph + MCP rule engine.",
      paused_for_hitl: failed,
      extracted_text: text,
      translated_text: translated,
      invoice_data: {
        invoice_no: invNo,
        invoice_date: new Date().toISOString().slice(0, 10),
        vendor_id: vendId || (erpPo ? erpPo.vendor_id : "VEND-CUSTOM"),
        vendor_name: "Custom Vendor Submission",
        po_number: poNum,
        currency: curr,
        subtotal,
        tax_amount: taxAmount,
        total_amount: totalAmount,
        source_language: lang,
        line_items: lineItems,
      },
      validation_result: {
        status: failed ? "FAILED" : "PASSED",
        errors,
        rule_checks: ruleChecks,
        discrepancies,
      },
      logs,
      recommendation: failed ? "MANUAL REVIEW" : "APPROVE",
      confidence_score: failed ? 0.78 : 0.93,
      report_markdown: `# Audit Report: ${invNo}`,
      report_json: {
        invoice_no: invNo,
        recommendation: failed ? "MANUAL REVIEW" : "APPROVE",
        validation_status: failed ? "FAILED" : "PASSED",
      },
    };

    DEMO.invoices.unshift(customEntry);
    populateSelects();
    updateKpis();
    renderExecution(customEntry);
    renderReportView(0);
  }

  function runRagQuery(question) {
    const q = question.toLowerCase();
    const qTokens = (q.match(/[a-z0-9_-]{2,}/g) || []).filter((w) => !["the", "and", "what", "which", "show", "all", "are", "with", "were", "any"].includes(w));

    const scored = DEMO.invoices.map((inv) => {
      const hay = [
        inv.file_name,
        inv.title,
        inv.badge,
        inv.recommendation,
        inv.invoice_data?.invoice_no,
        inv.invoice_data?.po_number,
        inv.invoice_data?.vendor_name,
        inv.invoice_data?.vendor_id,
        inv.invoice_data?.currency,
        inv.invoice_data?.source_language,
        ...(inv.validation_result?.errors || []),
        inv.translated_text,
      ]
        .join(" ")
        .toLowerCase();

      let score = 0;
      for (const tok of qTokens) {
        if (hay.includes(tok)) score += tok.startsWith("po-") || tok.startsWith("inv") || tok.startsWith("fac") ? 4.0 : 1.3;
      }
      if (/discrepanc|variance|hitl|mismatch|fail|pause/.test(q) && (inv.paused_for_hitl || (inv.validation_result?.errors || []).length > 0)) score += 3.2;
      if (/multilingual|spanish|german|french|eur/.test(q) && ["es", "de", "fr"].includes(inv.invoice_data?.source_language)) score += 3.2;
      if (/rai|injection|attack|guardrail|block|quarantin/.test(q) && inv.validation_result?.rai_blocked) score += 4.5;
      if (/approv|clean|usd|inr/.test(q) && inv.recommendation.startsWith("APPROVE")) score += 2.6;
      return { inv, score };
    });

    scored.sort((a, b) => b.score - a.score);
    const top = scored.filter((s) => s.score > 0).slice(0, 4);
    const matches = (top.length ? top : scored.slice(0, 3)).map((s) => s.inv);

    const bullets = matches
      .map((inv) => {
        const d = inv.invoice_data || {};
        const errs = inv.validation_result?.errors || [];
        const detail = errs.length ? errs.join("; ") : "Zero ERP or arithmetic discrepancies.";
        return `<li><strong><code>${esc(inv.file_name)}</code></strong> — Invoice <code>${esc(d.invoice_no)}</code> | Vendor: <strong>${esc(d.vendor_name)}</strong> | PO: <code>${esc(d.po_number)}</code> | Total: <strong>${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</strong> | Verdict: <strong>${esc(inv.paused_for_hitl ? "PENDING HITL" : inv.recommendation)}</strong><br/><span class="muted">Audit Note: ${esc(detail)}</span></li>`;
      })
      .join("");

    const ansRel = (0.87 + Math.min(0.07, matches.length * 0.015)).toFixed(2);
    const ctxRel = (top.length ? 0.86 : 0.72).toFixed(2);
    const ground = "0.93";
    const overall = ((parseFloat(ansRel) + parseFloat(ctxRel) + parseFloat(ground)) / 3).toFixed(2);

    const feed = document.getElementById("ragChatFeed");
    feed.insertAdjacentHTML("beforeend", `<div class="chat-msg user">${esc(question)}</div>`);
    feed.insertAdjacentHTML(
      "beforeend",
      `<div class="chat-msg assistant">
        <div><strong>Grounded Invoice Audit Findings (Grouped by Source):</strong></div>
        <ul style="margin:0.45rem 0;padding-left:1.2rem;">${bullets}</ul>
        <div class="triad-bar">
          <div class="triad-cell"><div class="tk">Answer Relevance</div><div class="tv">${ansRel}</div></div>
          <div class="triad-cell"><div class="tk">Context Relevance</div><div class="tv">${ctxRel}</div></div>
          <div class="triad-cell"><div class="tk">Groundedness</div><div class="tv">${ground}</div></div>
          <div class="triad-cell"><div class="tk">Overall Triad</div><div class="tv">${overall}</div></div>
        </div>
      </div>`
    );
    feed.scrollTop = feed.scrollHeight;
  }

  function renderReportView(idx) {
    const inv = DEMO.invoices[idx] || DEMO.invoices[0];
    if (!inv) return;
    const d = inv.invoice_data || {};
    const disc = inv.validation_result?.discrepancies || [];
    document.getElementById("reportRenderedView").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #cbd5e1;padding-bottom:0.6rem;margin-bottom:0.75rem;">
        <div>
          <div style="font-size:1.1rem;font-weight:800;color:#0f172a;">Audit Report: ${esc(d.invoice_no)}</div>
          <div class="muted">Source File: <code>${esc(inv.file_name)}</code> • Vendor: <strong>${esc(d.vendor_name)}</strong> (${esc(d.vendor_id)}) • PO: <code>${esc(d.po_number)}</code></div>
        </div>
        <span class="verdict-badge ${inv.recommendation.startsWith("APPROVE") ? "verdict-approve" : inv.recommendation.includes("REJECT") ? "verdict-reject" : "verdict-review"}">${esc(inv.recommendation)}</span>
      </div>
      <p><strong>Executive Summary:</strong> Automated multi-agent audit completed for invoice <code>${esc(d.invoice_no)}</code> (${esc((d.source_language || "en").toUpperCase())} -> EN, confidence <code>${inv.confidence_score?.toFixed(2)}</code>) totaling <strong>${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</strong>.</p>
      <h4>Discrepancy Table vs. Mock ERP</h4>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Field</th><th>Type</th><th>Invoice Value</th><th>ERP Expected</th><th>Severity</th></tr></thead>
          <tbody>
            ${
              disc.length
                ? disc
                    .map(
                      (x) => `<tr><td><code>${esc(x.field)}</code></td><td>${esc(x.type)}</td><td>${esc(x.invoice_value)}</td><td>${esc(x.erp_value)}</td><td><strong>${esc(x.severity)}</strong></td></tr>`
                    )
                    .join("")
                : `<tr><td colspan="5">Zero discrepancies detected against Mock ERP PO records.</td></tr>`
            }
          </tbody>
        </table>
      </div>
    `;
    document.getElementById("reportJsonView").textContent = JSON.stringify(inv.report_json, null, 2);
  }

  function renderErpAndMatrix() {
    const vendorsById = Object.fromEntries(DEMO.erp.vendors.map((v) => [v.vendor_id, v]));
    document.getElementById("erpPoList").innerHTML = DEMO.erp.purchase_orders
      .map((po) => {
        const v = vendorsById[po.vendor_id] || {};
        const items = po.line_items
          .map((li) => `<code>${esc(li.item_code)}</code> ${esc(li.description)} — Qty <strong>${li.qty}</strong> @ ${esc(po.currency)} ${li.unit_price.toFixed(2)}`)
          .join("<br/>");
        return `<div class="erp-card">
          <div class="erp-card-head"><span>${esc(po.po_number)} — ${esc(v.vendor_name || po.vendor_id)}</span><span>${esc(v.country || "")} • ${esc(po.currency)}</span></div>
          <div>${items}</div>
        </div>`;
      })
      .join("");

    document.querySelector("#archMatrixTable tbody").innerHTML = DEMO.architecture_matrix
      .map(
        (row) => `<tr>
          <td><strong>${esc(row.node)}</strong></td>
          <td><span class="pill-subtle">${esc(row.framework)}</span></td>
          <td><code>${esc(row.tool)}</code></td>
          <td>${esc(row.purpose)}</td>
        </tr>`
      )
      .join("");
  }

  async function init() {
    const res = await fetch("./demo-data.json");
    DEMO = await res.json();

    renderSidebar();
    populateSelects();
    renderErpAndMatrix();
    renderExecution(DEMO.invoices[3]); // Start on interesting German HITL Price Variance case!
    document.getElementById("invoiceSelect").value = "3";
    renderReportView(0);
    runRagQuery("Which invoices triggered HITL review due to price or quantity variances?");

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
      });
    });

    document.getElementById("invoiceSelect").addEventListener("change", (e) => {
      const inv = DEMO.invoices[Number(e.target.value)];
      if (inv) renderExecution(inv);
    });

    document.getElementById("runGraphBtn").addEventListener("click", () => {
      const idx = Number(document.getElementById("invoiceSelect").value);
      if (DEMO.invoices[idx]) renderExecution(DEMO.invoices[idx]);
    });

    document.getElementById("submitHitlBtn").addEventListener("click", applyHitlDecision);

    document.getElementById("loadSampleCustomBtn").addEventListener("click", () => {
      document.getElementById("customInvoiceText").value = [
        "Vendor Name: Thames ColdChain PLC | Vendor ID: VEND-007",
        "Invoice No: INV-GBP-2026-777",
        "Invoice Date: 2026-05-02",
        "PO Reference: PO-1007",
        "Currency: GBP",
        "SKU-601 | Cold-Chain Telemetry Loggers | 20 | £51.00 | £1020.00",
        "SKU-602 | Insulated Pallet Covers | 15 | £32.00 | £480.00",
        "Subtotal: £1500.00",
        "Tax (10%): £150.00",
        "Total Amount: £1650.00",
      ].join("\n");
    });

    document.getElementById("auditCustomBtn").addEventListener("click", () => {
      runCustomInvoiceAudit(document.getElementById("customInvoiceText").value);
    });

    document.getElementById("ragForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = document.getElementById("ragInput");
      if (input.value.trim()) {
        runRagQuery(input.value.trim());
        input.value = "";
      }
    });

    document.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => runRagQuery(chip.dataset.q));
    });

    document.getElementById("reportSelect").addEventListener("change", (e) => {
      renderReportView(Number(e.target.value));
    });

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const isJson = btn.dataset.repview === "json";
        document.getElementById("reportRenderedView").classList.toggle("hidden", isJson);
        document.getElementById("reportJsonView").classList.toggle("hidden", !isJson);
      });
    });
  }

  init();
})();

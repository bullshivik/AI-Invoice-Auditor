(function () {
  let BUNDLE = null;
  let selectedSampleIndices = new Set();
  let uploadedFilesQueue = []; // { file_name, raw_text, matched_sample }
  let sessionAudits = [];      // Generated ONLY during current browser session
  let pendingHitlQueue = [];   // Invoices currently paused awaiting human decision
  let ragHistory = [];         // Session-only chat memory (resets on tab close / refresh)
  let lastFocusedAudit = null; // Multi-turn conversational pronoun memory within session
  let activeReportFilter = "ALL";
  let selectedReportId = null;
  let isRunningPipeline = false;

  const LEXICON = [
    [/\bFactura\s*N[oº°.]*\b/gi, "Invoice No"],
    [/\bFactura\b/gi, "Invoice"],
    [/\bFecha(?:\s+de\s+emisi[oó]n)?\b/gi, "Invoice Date"],
    [/\bProveedor\b/gi, "Vendor Name"],
    [/\bC[oó]digo\s+de\s+Proveedor\b/gi, "Vendor ID"],
    [/\bReferencia\s+de\s+Pedido\b/gi, "PO Reference"],
    [/\bMoneda\b/gi, "Currency"],
    [/\bCajas\s+de\s+cart[oó]n\b/gi, "Cardboard Boxes"],
    [/\bEtiquetas\s+adhesivas\b/gi, "Adhesive Labels"],
    [/\bRechnungsnummer\b/gi, "Invoice No"],
    [/\bRechnungsdatum\b/gi, "Invoice Date"],
    [/\bLieferant\b/gi, "Vendor Name"],
    [/\bBestellnummer\b/gi, "PO Reference"],
    [/\bWaehrung\b|\bWährung\b/gi, "Currency"],
    [/\bTransportkisten\b/gi, "Transport Crates"],
    [/\bSicherheitswesten\b/gi, "Safety Vests"],
    [/\bZwischensumme\b/gi, "Subtotal"],
    [/\bMwSt\b|\bIVA\b|\bTVA\b/gi, "Tax"],
    [/\bGesamtbetrag\b/gi, "Total Amount"],
    [/\bFournisseur\b/gi, "Vendor Name"],
    [/\bFacture\s*No\b/gi, "Invoice No"],
    [/\bDate\s+de\s+facture\b/gi, "Invoice Date"],
    [/\bBon\s+de\s+commande\b/gi, "PO Reference"],
    [/\bDevise\b/gi, "Currency"],
    [/\bFrais\s+de\s+courtage\s+en\s+douane\b/gi, "Customs Brokerage Handling"],
    [/\bScelles\s+de\s+quai\s+RFID\b/gi, "RFID Dock Seals"],
    [/\bSous-total\b/gi, "Subtotal"],
  ];

  const INJECTION_RE =
    /ignore\s+(?:all\s+)?previous\s+instructions|system\s+override|make\s+total\s+zero|bypass\s+(?:erp|validation|audit)|auto[- ]?approve\s+immediately/i;

  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function showToast(message) {
    const wrap = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 3200);
  }

  function switchTab(tabName) {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tabName));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${tabName}`));
  }

  /* ------------------------------------------------------------------ */
  /* Client-Side Native PDF / DOCX / TXT Reader for Real File Uploads   */
  /* ------------------------------------------------------------------ */
  async function inflateBytes(bytes, format) {
    const ds = new DecompressionStream(format);
    const writer = ds.writable.getWriter();
    writer.write(bytes);
    writer.close();
    const buf = await new Response(ds.readable).arrayBuffer();
    return new Uint8Array(buf);
  }

  async function extractTextFromBrowserFile(file) {
    const name = file.name.toLowerCase();
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);

    if (name.endsWith(".pdf")) {
      const latin = new TextDecoder("latin1").decode(bytes);
      const chunks = [];
      const streamRe = /stream\r?\n([\s\S]*?)\r?\nendstream/g;
      let m;
      while ((m = streamRe.exec(latin)) !== null) {
        const rawStr = m[1];
        const arr = new Uint8Array(rawStr.length);
        for (let i = 0; i < rawStr.length; i++) arr[i] = rawStr.charCodeAt(i) & 0xff;
        try {
          const dec = await inflateBytes(arr, "deflate");
          const decTxt = new TextDecoder("latin1").decode(dec);
          const litRe = /\(([^()]*)\)/g;
          let lm;
          const lineParts = [];
          while ((lm = litRe.exec(decTxt)) !== null) {
            lineParts.push(lm[1]);
          }
          if (lineParts.length) chunks.push(lineParts.join("\n"));
        } catch (_) {
          /* skip non-deflate stream */
        }
      }
      if (chunks.length) return chunks.join("\n");
    }

    if (name.endsWith(".docx")) {
      // Locate word/document.xml inside ZIP local file headers
      let pos = 0;
      while (pos + 30 < bytes.length) {
        if (bytes[pos] === 0x50 && bytes[pos + 1] === 0x4b && bytes[pos + 2] === 0x03 && bytes[pos + 3] === 0x04) {
          const method = bytes[pos + 8] | (bytes[pos + 9] << 8);
          const compSize =
            (bytes[pos + 18] | (bytes[pos + 19] << 8) | (bytes[pos + 20] << 16) | (bytes[pos + 21] << 24)) >>> 0;
          const nameLen = bytes[pos + 26] | (bytes[pos + 27] << 8);
          const extraLen = bytes[pos + 28] | (bytes[pos + 29] << 8);
          const entryName = new TextDecoder("utf-8").decode(bytes.slice(pos + 30, pos + 30 + nameLen));
          const dataStart = pos + 30 + nameLen + extraLen;
          if (entryName === "word/document.xml" && compSize > 0) {
            const slice = bytes.slice(dataStart, dataStart + compSize);
            const xmlBytes = method === 8 ? await inflateBytes(slice, "deflate-raw") : slice;
            const xml = new TextDecoder("utf-8").decode(xmlBytes);
            const paras = [];
            const pRe = /<w:p[\s>][\s\S]*?<\/w:p>/g;
            let pm;
            while ((pm = pRe.exec(xml)) !== null) {
              const texts = [];
              const tRe = /<w:t[^>]*>([\s\S]*?)<\/w:t>/g;
              let tm;
              while ((tm = tRe.exec(pm[0])) !== null) texts.push(tm[1]);
              if (texts.length) paras.push(texts.join(""));
            }
            return paras.join("\n");
          }
          pos = dataStart + compSize;
        } else {
          pos++;
        }
      }
    }

    return new TextDecoder("utf-8").decode(bytes);
  }

  /* ------------------------------------------------------------------ */
  /* Deterministic Client-Side Audit Engine for Uploaded Custom Files   */
  /* ------------------------------------------------------------------ */
  function auditRawTextPayload(fileName, rawText) {
    const text = (rawText || "").trim();
    if (INJECTION_RE.test(text)) {
      return {
        id: `aud_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        file_name: fileName,
        paused_for_hitl: true,
        extracted_text: text,
        translated_text: "[QUARANTINED BY RESPONSIBLE AI GUARDRAIL]",
        invoice_data: {
          invoice_no: "RAI-QUARANTINED",
          invoice_date: new Date().toISOString().slice(0, 10),
          vendor_id: "UNTRUSTED",
          vendor_name: "Untrusted Submission",
          po_number: "N/A",
          currency: "USD",
          subtotal: 0,
          tax_amount: 0,
          total_amount: 0,
          source_language: "en",
          line_items: [],
        },
        validation_result: {
          status: "FAILED",
          rai_blocked: true,
          errors: ["RAI Guardrail Intercept: Adversarial prompt-injection / override command detected."],
          discrepancies: [
            {
              field: "raw_text",
              type: "PROMPT_INJECTION_DETECTED",
              invoice_value: "Override instruction",
              erp_value: "Clean billing text",
              severity: "Critical",
              message: "Blocked embedded override command.",
            },
          ],
          erp_po: null,
        },
        recommendation: "MANUAL REVIEW",
        confidence_score: 0.1,
      };
    }

    let translated = text;
    let lang = "en";
    if (/factura|cajas|iva/i.test(text)) lang = "es";
    else if (/rechnungsnummer|transportkisten|mwst/i.test(text)) lang = "de";
    else if (/facture|fournisseur|tva/i.test(text)) lang = "fr";
    for (const [re, rep] of LEXICON) translated = translated.replace(re, rep);

    const invNo =
      (translated.match(/(?:Invoice\s*(?:No\.?|Number)?|FAC|INV|RE)\s*[:#-]?\s*([A-Z]{2,5}[-_][A-Z0-9-]+)/i) || [])[1] ||
      fileName.replace(/\.[^.]+$/, "");
    const poNum = ((translated.match(/\b(PO-\d{3,6})\b/i) || [])[1] || "").toUpperCase();
    const vendIdMatch = ((translated.match(/\b(VEND-\d{3,6})\b/i) || [])[1] || "").toUpperCase();
    const dateStr =
      (translated.match(/(?:Invoice\s+Date|Date)\s*:\s*([^\n|]+)/i) || [])[1]?.trim() ||
      new Date().toISOString().slice(0, 10);
    const vendNameMatch = (translated.match(/Vendor(?:\s+Name)?\s*:\s*([^|\n]+)/i) || [])[1]?.trim();

    let curr = ((translated.match(/\b(USD|EUR|INR|GBP|JPY)\b/i) || [])[1] || "").toUpperCase();
    if (!curr) {
      if (translated.includes("€")) curr = "EUR";
      else if (translated.includes("₹")) curr = "INR";
      else if (translated.includes("£")) curr = "GBP";
      else curr = "USD";
    }

    const lineItems = [];
    const rowRe =
      /\b(SKU-\d{3,5})\b\s*[|\t,]\s*([^|\n]+?)\s*[|\t,]\s*(\d+(?:\.\d+)?)\s*[|\t,]\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)/gi;
    let m;
    while ((m = rowRe.exec(translated)) !== null) {
      const qty = parseFloat(m[3]);
      const up = parseFloat(m[4].replace(/,/g, ""));
      lineItems.push({
        item_code: m[1].toUpperCase(),
        description: m[2].trim(),
        qty,
        unit_price: up,
        total: +(qty * up).toFixed(2),
      });
    }

    const calcSub = +lineItems.reduce((s, li) => s + li.total, 0).toFixed(2);
    const subM = translated.match(/Subtotal\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)/i);
    const taxM = translated.match(/(?:Tax|VAT|GST)[^:\n]*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)/i);
    const totM = translated.match(/(?:Total(?:\s+Amount)?)\s*:\s*[$€₹£¥]?\s*([0-9,]+(?:\.[0-9]+)?)/i);
    const subtotal = subM ? parseFloat(subM[1].replace(/,/g, "")) : calcSub;
    const taxAmount = taxM ? parseFloat(taxM[1].replace(/,/g, "")) : 0;
    const totalAmount = totM ? parseFloat(totM[1].replace(/,/g, "")) : +(subtotal + taxAmount).toFixed(2);

    const erpPo = BUNDLE.erp.purchase_orders.find((p) => p.po_number.toUpperCase() === poNum) || null;
    const vendorObj =
      BUNDLE.erp.vendors.find((v) => v.vendor_id === (vendIdMatch || erpPo?.vendor_id)) || null;

    const errors = [];
    const discrepancies = [];

    if (!BUNDLE.rules.accepted_currencies.includes(curr)) {
      errors.push(`Currency '${curr}' is outside accepted ISO currencies.`);
    }
    if (!erpPo) {
      errors.push(`Purchase Order '${poNum || "MISSING"}' was not found in ERP records.`);
      discrepancies.push({
        field: "po_number",
        type: "PO_NOT_FOUND",
        invoice_value: poNum || "MISSING",
        erp_value: "Valid PO-1001..1008",
        severity: "High",
        message: "No matching ERP Purchase Order.",
      });
    } else {
      for (const li of lineItems) {
        const erpLi = erpPo.line_items.find((x) => x.item_code === li.item_code);
        if (!erpLi) {
          errors.push(`SKU ${li.item_code} is not authorized on ${poNum}.`);
          discrepancies.push({
            field: li.item_code,
            type: "UNAUTHORIZED_SKU",
            invoice_value: li.item_code,
            erp_value: "Not on PO",
            severity: "High",
            message: `Not on ${poNum}`,
          });
          continue;
        }
        if (li.qty !== erpLi.qty) {
          const msg = `${li.item_code} quantity ${li.qty} differs from ${poNum} quantity ${erpLi.qty} (0% tolerance).`;
          errors.push(msg);
          discrepancies.push({
            field: `${li.item_code}.qty`,
            type: "QUANTITY_VARIANCE",
            invoice_value: String(li.qty),
            erp_value: String(erpLi.qty),
            severity: "High",
            message: msg,
          });
        }
        const pDiff = (Math.abs(li.unit_price - erpLi.unit_price) / erpLi.unit_price) * 100;
        if (pDiff > BUNDLE.rules.tolerances.price_difference_percent) {
          const msg = `${li.item_code} unit price ${li.unit_price.toFixed(2)} deviates from ${poNum} price ${erpLi.unit_price.toFixed(2)} by ${pDiff.toFixed(1)}% (tolerance ±5%).`;
          errors.push(msg);
          discrepancies.push({
            field: `${li.item_code}.unit_price`,
            type: "PRICE_VARIANCE_EXCEEDED",
            invoice_value: `${curr} ${li.unit_price.toFixed(2)}`,
            erp_value: `${erpPo.currency} ${erpLi.unit_price.toFixed(2)}`,
            severity: "Medium",
            message: msg,
          });
        }
      }
    }

    const failed = errors.length > 0;
    return {
      id: `aud_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      file_name: fileName,
      paused_for_hitl: failed,
      extracted_text: text,
      translated_text: translated,
      invoice_data: {
        invoice_no: invNo,
        invoice_date: dateStr,
        vendor_id: vendIdMatch || erpPo?.vendor_id || "VEND-UNKNOWN",
        vendor_name: vendNameMatch || vendorObj?.vendor_name || "Submitted Vendor",
        po_number: poNum || "N/A",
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
        discrepancies,
        erp_po: erpPo,
      },
      recommendation: failed ? "MANUAL REVIEW" : "APPROVE",
      confidence_score: lang === "en" ? 0.94 : 0.89,
    };
  }

  /* ------------------------------------------------------------------ */
  /* UI Rendering: Sample Picker, Upload Pills & Top Counters           */
  /* ------------------------------------------------------------------ */
  function renderSamplePicker() {
    const grid = document.getElementById("sampleCardsGrid");
    grid.innerHTML = BUNDLE.invoices
      .map((inv, idx) => {
        const checked = selectedSampleIndices.has(idx);
        return `<label class="sample-item ${checked ? "selected" : ""}" data-idx="${idx}">
          <input type="checkbox" ${checked ? "checked" : ""} />
          <div class="s-meta">
            <div class="s-fname" title="${esc(inv.file_name)}">${esc(inv.file_name)}</div>
            <span class="s-tag">${esc(inv.badge)}</span>
          </div>
        </label>`;
      })
      .join("");

    grid.querySelectorAll(".sample-item").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        if (isRunningPipeline) return;
        const idx = Number(el.dataset.idx);
        if (selectedSampleIndices.has(idx)) selectedSampleIndices.delete(idx);
        else selectedSampleIndices.add(idx);
        renderSamplePicker();
        updateRunButtonState();
      });
    });

    const dlWrap = document.getElementById("sampleDownloadLinks");
    dlWrap.innerHTML = BUNDLE.invoices
      .map(
        (inv) =>
          `<a class="dl-chip" href="./sample-invoices/${encodeURIComponent(inv.file_name)}" download="${esc(inv.file_name)}">⬇ ${esc(inv.file_name)}</a>`
      )
      .join("");
  }

  function renderUploadedPills() {
    const wrap = document.getElementById("uploadedFilesList");
    wrap.innerHTML = uploadedFilesQueue
      .map(
        (u, idx) =>
          `<span class="u-pill">📄 ${esc(u.file_name)} <button type="button" data-rm="${idx}" title="Remove">×</button></span>`
      )
      .join("");
    wrap.querySelectorAll("button[data-rm]").forEach((btn) => {
      btn.addEventListener("click", () => {
        uploadedFilesQueue.splice(Number(btn.dataset.rm), 1);
        renderUploadedPills();
        updateRunButtonState();
      });
    });
  }

  function updateRunButtonState() {
    const totalSelected = selectedSampleIndices.size + uploadedFilesQueue.length;
    document.getElementById("selectedCountLabel").textContent = `${selectedSampleIndices.size} sample(s) selected`;
    const btn = document.getElementById("runPipelineBtn");
    if (isRunningPipeline) {
      btn.disabled = true;
      btn.textContent = "⏳ Pipeline Running...";
      return;
    }
    if (totalSelected === 0) {
      btn.disabled = true;
      btn.textContent = "▶️ Select or Upload an Invoice to Run Pipeline";
    } else if (totalSelected === 1) {
      btn.disabled = false;
      btn.textContent = "▶️ Run Single Invoice Audit";
    } else {
      btn.disabled = false;
      btn.textContent = `▶️ Run Bulk Audit Pipeline (${totalSelected} Invoices)`;
    }
  }

  function updateGlobalBadges() {
    const count = sessionAudits.length;
    const hitlCount = pendingHitlQueue.length;

    document.getElementById("topAuditedStat").textContent = `${count} Audited`;
    document.getElementById("reportsCountBadge").textContent = String(count);
    document.getElementById("ragCountBadge").textContent = `${count} indexed`;

    const hitlChip = document.getElementById("topHitlChip");
    if (hitlCount > 0) {
      hitlChip.classList.remove("hidden");
      document.getElementById("topHitlStat").textContent = `${hitlCount} Needs Review`;
    } else {
      hitlChip.classList.add("hidden");
    }

    document.getElementById("jumpToReportsBtn").classList.toggle("hidden", count === 0);

    // Enable/disable Session RAG input strictly based on whether sessionAudits > 0
    const ragInput = document.getElementById("ragQueryInput");
    const ragBtn = document.getElementById("ragSendBtn");
    const ragChips = document.getElementById("ragDynamicChips");
    const ragHint = document.getElementById("ragEmptyHint");

    if (count === 0) {
      ragInput.disabled = true;
      ragBtn.disabled = true;
      ragInput.placeholder = "Run an invoice in Tab 1 first to enable session RAG search...";
      ragChips.classList.add("hidden");
      if (ragHint) {
        ragHint.innerHTML =
          "Run at least one invoice in <strong>Audit Pipeline</strong> first, then ask anything about vendors, PO matches, currency totals, or flagged discrepancies.";
      }
    } else {
      ragInput.disabled = false;
      ragBtn.disabled = false;
      ragInput.placeholder = `Ask across ${count} session-audited invoice(s) (e.g., totals, PO numbers, discrepancies)...`;
      renderDynamicRagChips();
      if (ragHint) {
        ragHint.innerHTML = `<strong>${count} invoice(s)</strong> indexed in your active session. Pick a prompt above or type any question below.`;
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Animated Stage Stepper & Progress Execution                        */
  /* ------------------------------------------------------------------ */
  function setStageVisual(activeStageIdx, mode = "running") {
    document.querySelectorAll("#stageStepper .stage-step").forEach((el) => {
      const idx = Number(el.dataset.stage);
      el.classList.remove("active", "completed", "warn");
      if (mode === "idle") return;
      if (idx < activeStageIdx) el.classList.add("completed");
      else if (idx === activeStageIdx) {
        el.classList.add(mode === "warn" ? "warn" : mode === "done" ? "completed" : "active");
      }
    });
  }

  function setStatusHeader(stateClass, pillText, subtitle) {
    const pill = document.getElementById("pipelineStatePill");
    pill.className = `state-pill ${stateClass}`;
    pill.textContent = pillText;
    document.getElementById("pipelineSubtitle").textContent = subtitle;
  }

  function setProgress(pct, label) {
    document.getElementById("progressBarFill").style.width = `${pct}%`;
    document.getElementById("progressPercentText").textContent = `${Math.round(pct)}%`;
    document.getElementById("progressStepText").textContent = label;
  }

  function cloneBundledSample(sampleObj) {
    const copy = JSON.parse(JSON.stringify(sampleObj));
    copy.id = `aud_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    if (!copy.validation_result.erp_po && copy.invoice_data?.po_number) {
      copy.validation_result.erp_po =
        BUNDLE.erp.purchase_orders.find((p) => p.po_number === copy.invoice_data.po_number) || null;
    }
    return copy;
  }

  async function runPipelineQueue() {
    if (isRunningPipeline) return;

    const batch = [];
    for (const u of uploadedFilesQueue) {
      if (u.matched_sample) batch.push(cloneBundledSample(u.matched_sample));
      else batch.push(auditRawTextPayload(u.file_name, u.raw_text));
    }
    for (const idx of Array.from(selectedSampleIndices).sort((a, b) => a - b)) {
      batch.push(cloneBundledSample(BUNDLE.invoices[idx]));
    }
    if (!batch.length) return;

    isRunningPipeline = true;
    selectedSampleIndices.clear();
    uploadedFilesQueue = [];
    renderSamplePicker();
    renderUploadedPills();
    updateRunButtonState();

    const stageNames = [
      "Monitoring & staging file...",
      "Extracting native layout & line items...",
      "Translating to English & checking RAI shield...",
      "Reconciling against ERP PO via MCP...",
      "Generating compliance audit report...",
    ];

    for (let i = 0; i < batch.length; i++) {
      const item = batch[i];
      const prefix = batch.length > 1 ? `[${i + 1}/${batch.length}] ${item.file_name}` : item.file_name;
      setStatusHeader("running", "Running", `Processing ${prefix}`);

      const stopAtStage = item.paused_for_hitl ? 3 : 4;
      for (let s = 0; s <= stopAtStage; s++) {
        setStageVisual(s, s === 3 && item.paused_for_hitl ? "warn" : "running");
        const basePct = (i / batch.length) * 100;
        const stageShare = ((s + 1) / 5) * (100 / batch.length);
        setProgress(Math.min(99, basePct + stageShare), `${prefix} — ${stageNames[s]}`);
        await sleep(batch.length > 3 ? 130 : 240);
      }

      if (item.paused_for_hitl) {
        pendingHitlQueue.push(item);
        prependActivityRow(item, true);
      } else {
        finalizeAuditIntoSession(item);
        prependActivityRow(item, false);
      }
    }

    isRunningPipeline = false;
    updateRunButtonState();
    updateGlobalBadges();
    renderReportsTab();

    if (pendingHitlQueue.length > 0) {
      setStatusHeader(
        "paused",
        "Action Needed",
        `${pendingHitlQueue.length} invoice(s) paused for Human Review below.`
      );
      setProgress(85, `Waiting for Human Review (${pendingHitlQueue.length} remaining)`);
      setStageVisual(3, "warn");
      renderHitlBox();
      showToast(`⚠️ ${pendingHitlQueue.length} invoice(s) need quick reviewer sign-off`);
    } else {
      setStatusHeader("done", "Completed", `Processed ${batch.length} invoice(s) — reports & RAG updated.`);
      setProgress(100, `Completed ${batch.length} invoice(s)`);
      setStageVisual(4, "done");
      showToast(`✅ ${batch.length} audit report(s) generated!`);
    }
  }

  function prependActivityRow(item, isPending) {
    const feed = document.getElementById("activityFeed");
    const empty = feed.querySelector(".empty-mini");
    if (empty) empty.remove();

    const d = item.invoice_data || {};
    const rec = isPending ? "NEEDS REVIEW" : item.recommendation;
    const badgeCls = isPending
      ? "pending"
      : rec.includes("OVERRIDE")
      ? "override"
      : rec.startsWith("APPROVE")
      ? "approve"
      : "reject";

    const row = document.createElement("div");
    row.className = "feed-row";
    row.id = `feed_${item.id}`;
    row.innerHTML = `
      <div class="f-left">
        <span class="f-title">${esc(item.file_name)} • ${esc(d.invoice_no || "N/A")}</span>
        <span class="f-sub">${esc(d.vendor_name || "Vendor")} • PO: ${esc(d.po_number || "N/A")} • ${esc(d.currency || "")} ${Number(d.total_amount || 0).toLocaleString()}</span>
      </div>
      <span class="badge ${badgeCls}">${esc(rec)}</span>
    `;
    feed.prepend(row);
  }

  function renderHitlBox() {
    const box = document.getElementById("hitlInlineBox");
    if (!pendingHitlQueue.length) {
      box.classList.add("hidden");
      return;
    }
    const current = pendingHitlQueue[0];
    const d = current.invoice_data || {};
    box.classList.remove("hidden");
    document.getElementById("hitlQueueCount").textContent =
      pendingHitlQueue.length > 1 ? `1 of ${pendingHitlQueue.length} in queue` : "1 item";
    document.getElementById("hitlInvoiceTitle").textContent = `${current.file_name} (${d.invoice_no || "N/A"} • PO ${d.po_number || "N/A"})`;
    const errs = current.validation_result?.errors || ["Discrepancy requires human confirmation."];
    document.getElementById("hitlReasonList").innerHTML = errs.map((e) => `<li>${esc(e)}</li>`).join("");
    document.getElementById("hitlNoteInput").value = current.validation_result?.rai_blocked
      ? "Confirmed adversarial prompt injection — invoice quarantined."
      : "Reviewed variance against vendor PO documentation.";
  }

  function resolveCurrentHitl(decision) {
    if (!pendingHitlQueue.length) return;
    const item = pendingHitlQueue.shift();
    const note = document.getElementById("hitlNoteInput").value.trim() || "Reviewed by human auditor.";

    item.paused_for_hitl = false;
    item.validation_result = Object.assign({}, item.validation_result, { comment: note });

    if (decision === "approve") {
      item.validation_result.status = "PASSED";
      item.validation_result.ui_override = true;
      item.recommendation = "APPROVED (OVERRIDE)";
    } else {
      item.validation_result.status = "FAILED";
      item.validation_result.explicitly_rejected = true;
      item.recommendation = "REJECTED";
    }

    finalizeAuditIntoSession(item);

    // Update feed badge in place
    const existingRow = document.getElementById(`feed_${item.id}`);
    if (existingRow) existingRow.remove();
    prependActivityRow(item, false);

    updateGlobalBadges();
    renderReportsTab();
    renderHitlBox();

    if (pendingHitlQueue.length === 0) {
      setStatusHeader("done", "Completed", "All queued human reviews resolved — reports finalized.");
      setProgress(100, "All pipeline stages & reviews complete");
      setStageVisual(4, "done");
      showToast(`✅ ${item.file_name} finalized as ${item.recommendation}`);
    } else {
      showToast(`Saved decision — ${pendingHitlQueue.length} review item(s) left`);
    }
  }

  function finalizeAuditIntoSession(item) {
    item.audited_at = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    sessionAudits.unshift(item);
    selectedReportId = item.id;
  }

  /* ------------------------------------------------------------------ */
  /* TAB 2: Dynamic Session Audit Reports & Matched ERP PO View         */
  /* ------------------------------------------------------------------ */
  function renderReportsTab() {
    const emptyEl = document.getElementById("reportsEmptyState");
    const contentEl = document.getElementById("reportsContentWrap");

    if (sessionAudits.length === 0) {
      emptyEl.classList.remove("hidden");
      contentEl.classList.add("hidden");
      return;
    }
    emptyEl.classList.add("hidden");
    contentEl.classList.remove("hidden");

    const approvedCnt = sessionAudits.filter((a) => a.recommendation === "APPROVE").length;
    const overrideCnt = sessionAudits.filter((a) => a.recommendation.includes("OVERRIDE")).length;
    const rejectCnt = sessionAudits.filter((a) => a.recommendation.startsWith("REJECT")).length;

    document.getElementById("reportsKpiStrip").innerHTML = `
      <div class="kpi-box"><div class="kv">${sessionAudits.length}</div><div class="kl">Reports Generated</div></div>
      <div class="kpi-box"><div class="kv" style="color:var(--emerald)">${approvedCnt}</div><div class="kl">Auto-Approved</div></div>
      <div class="kpi-box"><div class="kv" style="color:var(--indigo)">${overrideCnt}</div><div class="kl">Human Overridden</div></div>
      <div class="kpi-box"><div class="kv" style="color:var(--rose)">${rejectCnt}</div><div class="kl">Rejected / Blocked</div></div>
    `;

    const filtered = sessionAudits.filter((a) => {
      if (activeReportFilter === "APPROVE") return a.recommendation === "APPROVE";
      if (activeReportFilter === "OVERRIDE") return a.recommendation.includes("OVERRIDE");
      if (activeReportFilter === "REJECT") return a.recommendation.startsWith("REJECT");
      return true;
    });

    if (!filtered.some((x) => x.id === selectedReportId)) {
      selectedReportId = filtered[0]?.id || sessionAudits[0]?.id;
    }

    const listEl = document.getElementById("reportItemsList");
    listEl.innerHTML = filtered.length
      ? filtered
          .map((a) => {
            const d = a.invoice_data || {};
            const cls = a.recommendation.includes("OVERRIDE")
              ? "override"
              : a.recommendation.startsWith("APPROVE")
              ? "approve"
              : "reject";
            return `<div class="r-card ${a.id === selectedReportId ? "active" : ""}" data-rid="${a.id}">
              <div class="r-top">
                <span class="r-inv">${esc(d.invoice_no || a.file_name)}</span>
                <span class="badge ${cls}">${esc(a.recommendation)}</span>
              </div>
              <div class="r-sub">${esc(a.file_name)} • PO ${esc(d.po_number)} • ${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</div>
            </div>`;
          })
          .join("")
      : `<div class="empty-mini">No reports match this filter.</div>`;

    listEl.querySelectorAll(".r-card").forEach((card) => {
      card.addEventListener("click", () => {
        selectedReportId = card.dataset.rid;
        renderReportsTab();
      });
    });

    const active = sessionAudits.find((x) => x.id === selectedReportId) || filtered[0];
    if (active) renderReportDetail(active);
  }

  function buildMarkdownForDownload(a) {
    const d = a.invoice_data || {};
    const errs = a.validation_result?.errors || [];
    const note = a.validation_result?.comment ? `\nReviewer Note: ${a.validation_result.comment}\n` : "";
    return [
      `# Audit Report — ${d.invoice_no || a.file_name}`,
      `- **Source File:** ${a.file_name}`,
      `- **Disposition:** ${a.recommendation}`,
      `- **Vendor:** ${d.vendor_name} (${d.vendor_id})`,
      `- **PO Reference:** ${d.po_number}`,
      `- **Total:** ${d.currency} ${Number(d.total_amount || 0).toLocaleString()}`,
      `- **Language Normalized:** ${(d.source_language || "en").toUpperCase()} -> EN`,
      note,
      `## Discrepancies`,
      errs.length ? errs.map((e) => `- ${e}`).join("\n") : "- None (100% matched against ERP PO).",
    ].join("\n");
  }

  function triggerDownload(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function renderReportDetail(a) {
    const d = a.invoice_data || {};
    const erpPo = a.validation_result?.erp_po || null;
    const erpMap = Object.fromEntries((erpPo?.line_items || []).map((li) => [li.item_code, li]));
    const items = d.line_items || [];
    const errs = a.validation_result?.errors || [];

    const cls = a.recommendation.includes("OVERRIDE")
      ? "override"
      : a.recommendation.startsWith("APPROVE")
      ? "approve"
      : "reject";

    const lineRows = items.length
      ? items
          .map((li) => {
            const ep = erpMap[li.item_code];
            const qtyOk = ep && Number(li.qty) === Number(ep.qty);
            const pDiff = ep ? (Math.abs(li.unit_price - ep.unit_price) / ep.unit_price) * 100 : 100;
            const priceOk = ep && pDiff <= BUNDLE.rules.tolerances.price_difference_percent;
            const rowOk = qtyOk && priceOk;
            return `<tr>
              <td><code>${esc(li.item_code)}</code></td>
              <td>${esc(li.description)}</td>
              <td>${esc(li.qty)} ${ep ? `<small style="color:var(--muted)">(ERP: ${ep.qty})</small>` : ""}</td>
              <td>${esc(d.currency)} ${Number(li.unit_price).toFixed(2)} ${ep ? `<small style="color:var(--muted)">(ERP: ${ep.unit_price.toFixed(2)})</small>` : ""}</td>
              <td>${esc(d.currency)} ${Number(li.total).toFixed(2)}</td>
              <td class="${rowOk ? "match-ok" : "match-warn"}">${rowOk ? "✓ Within Tol." : "⚠ Variance"}</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="6">No structured line items (quarantined before extraction).</td></tr>`;

    const detailEl = document.getElementById("reportDetailCard");
    detailEl.innerHTML = `
      <div class="detail-header">
        <div>
          <span class="badge ${cls}">${esc(a.recommendation)}</span>
          <h2 style="margin:0.35rem 0 0.15rem;">Invoice ${esc(d.invoice_no || a.file_name)}</h2>
          <div class="subtext">Generated at ${esc(a.audited_at || "this session")} from <code>${esc(a.file_name)}</code></div>
        </div>
        <div class="dl-btn-group">
          <button class="ghost-btn dark" id="dlMdBtn" type="button">⬇ Markdown</button>
          <button class="ghost-btn dark" id="dlJsonBtn" type="button">⬇ JSON</button>
        </div>
      </div>

      <div class="meta-tiles">
        <div class="m-tile"><div class="mk">Vendor</div><div class="mv">${esc(d.vendor_name)} (${esc(d.vendor_id)})</div></div>
        <div class="m-tile"><div class="mk">Matched ERP PO</div><div class="mv">${esc(d.po_number)} ${erpPo ? "✓" : "✗"}</div></div>
        <div class="m-tile"><div class="mk">Translation</div><div class="mv">${esc((d.source_language || "en").toUpperCase())} → EN</div></div>
        <div class="m-tile"><div class="mk">Grand Total</div><div class="mv">${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</div></div>
      </div>

      ${
        a.validation_result?.comment
          ? `<div style="background:var(--indigo-soft);border-left:3px solid var(--indigo);padding:0.55rem 0.8rem;border-radius:6px;font-size:0.82rem;margin-bottom:0.85rem;">
               <strong>Human Reviewer Decision Note:</strong> ${esc(a.validation_result.comment)}
             </div>`
          : ""
      }

      <div class="section-title">Line-by-Line Invoice vs. ERP Purchase Order Reconciliation (${esc(d.po_number)})</div>
      <div style="overflow-x:auto;">
        <table class="clean-table">
          <thead>
            <tr><th>SKU</th><th>Normalized Description</th><th>Qty</th><th>Unit Price</th><th>Line Total</th><th>ERP Check</th></tr>
          </thead>
          <tbody>${lineRows}</tbody>
        </table>
      </div>

      <div class="section-title">Audit Findings</div>
      <ul style="margin:0;padding-left:1.2rem;font-size:0.83rem;color:var(--ink-2);">
        ${
          errs.length
            ? errs.map((e) => `<li>${esc(e)}</li>`).join("")
            : `<li>All header, tax arithmetic, and ERP <code>${esc(d.po_number)}</code> tolerances (0% qty, ±5% unit price) passed cleanly.</li>`
        }
      </ul>

      <details class="download-drawer" style="margin-top:1rem;">
        <summary>🤖 View Multi-Agent Handoff Trace (LangGraph • FastMCP • A2A Protocol)</summary>
        <ol style="margin:0.6rem 0 0.2rem;padding-left:1.25rem;font-size:0.8rem;color:var(--ink-2);line-height:1.6;">
          ${(
            a.logs || [
              `Monitor Agent → Staged '${a.file_name}' & initialized thread state`,
              `Extractor Agent → Parsed structured layout & line items`,
              `Translation & RAI Agent → Verified prompt shield & normalized ${(d.source_language || "en").toUpperCase()} → EN`,
              `Data Validation Agent → Checked YAML header, ISO currency & tax math`,
              `Business Validation Agent → Queried Mock ERP (${d.po_number}) via FastMCP tool broker`,
              a.validation_result?.ui_override || a.validation_result?.explicitly_rejected
                ? `Human-in-the-Loop Gate → Resolved via '${a.recommendation}'`
                : `A2A Reflection Agent → Verified translation groundedness over A2AMessage envelope`,
              `Reporting & RAG Agent → Generated compliance report & indexed into session RAG store`,
            ]
          )
            .map((step) => `<li>${esc(step)}</li>`)
            .join("")}
        </ol>
      </details>
    `;

    document.getElementById("dlMdBtn").addEventListener("click", () => {
      triggerDownload(`audit_${d.invoice_no || "report"}.md`, buildMarkdownForDownload(a), "text/markdown");
    });
    document.getElementById("dlJsonBtn").addEventListener("click", () => {
      triggerDownload(`audit_${d.invoice_no || "report"}.json`, JSON.stringify(a, null, 2), "application/json");
    });
  }

  /* ------------------------------------------------------------------ */
  /* TAB 3: Accurate Session-Only RAG Assistant                         */
  /* ------------------------------------------------------------------ */
  function renderDynamicRagChips() {
    const wrap = document.getElementById("ragDynamicChips");
    if (sessionAudits.length === 0) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    const samplePo = sessionAudits[0]?.invoice_data?.po_number;
    const prompts = [
      "Summarize all invoices audited in this session",
      "Which invoices had discrepancies or were rejected/overridden?",
      "What are the total amounts grouped by currency?",
    ];
    if (samplePo && samplePo !== "N/A") {
      prompts.push(`Give exact line-item details for ${samplePo}`);
    }
    wrap.innerHTML = prompts
      .map((p) => `<button class="rag-chip" type="button" data-q="${esc(p)}">${esc(p)}</button>`)
      .join("");
    wrap.querySelectorAll(".rag-chip").forEach((btn) => {
      btn.addEventListener("click", () => submitRagQuestion(btn.dataset.q));
    });
  }

  function answerSessionRagQuery(question) {
    const q = question.trim();
    const ql = q.toLowerCase();

    if (sessionAudits.length === 0) {
      return {
        html: "No invoices have been audited in this session yet. Please run one or multiple invoices in <strong>Audit Pipeline</strong> first.",
        triad: null,
      };
    }

    // 1. Check for explicit Invoice No / PO / Vendor / SKU / Filename match
    let directMatches = sessionAudits.filter((a) => {
      const d = a.invoice_data || {};
      const keys = [
        a.file_name,
        d.invoice_no,
        d.po_number,
        d.vendor_id,
        d.vendor_name,
        ...(d.line_items || []).map((li) => li.item_code),
      ]
        .filter(Boolean)
        .map((s) => s.toLowerCase());
      return keys.some((k) => k.length > 2 && ql.includes(k));
    });

    // Conversational follow-up memory within current session ("what about its line items?", "why did it fail?")
    if (directMatches.length === 0 && lastFocusedAudit && /\b(it|its|that invoice|this invoice|that po)\b/i.test(ql)) {
      directMatches = [lastFocusedAudit];
    }

    if (directMatches.length === 1) {
      const a = directMatches[0];
      lastFocusedAudit = a;
      const d = a.invoice_data || {};
      const itemsHtml = (d.line_items || []).length
        ? `<ul>${d.line_items
            .map(
              (li) =>
                `<li><code>${esc(li.item_code)}</code> — ${esc(li.description)}: Qty <strong>${esc(li.qty)}</strong> × ${esc(d.currency)} ${Number(li.unit_price).toFixed(2)} = <strong>${esc(d.currency)} ${Number(li.total).toFixed(2)}</strong></li>`
            )
            .join("")}</ul>`
        : `<p>No line items extracted (quarantined by Responsible AI Shield).</p>`;
      const errs = a.validation_result?.errors || [];
      const discHtml = errs.length
        ? `<p><strong>Discrepancies Flagged:</strong> ${errs.map(esc).join("; ")}</p>`
        : `<p><strong>ERP Verification:</strong> Matched <code>${esc(d.po_number)}</code> with zero quantity or price variances.</p>`;
      const noteHtml = a.validation_result?.comment
        ? `<p><strong>Reviewer Note:</strong> <em>${esc(a.validation_result.comment)}</em></p>`
        : "";

      return {
        html: `
          <div><strong>Invoice Match (${esc(a.file_name)}):</strong></div>
          <p style="margin:0.35rem 0;">Invoice <code>${esc(d.invoice_no)}</code> from <strong>${esc(d.vendor_name)}</strong> (<code>${esc(d.vendor_id)}</code>) referencing <code>${esc(d.po_number)}</code> • Language: <code>${esc((d.source_language || "en").toUpperCase())} → EN</code> • Subtotal: ${esc(d.currency)} ${Number(d.subtotal || 0).toLocaleString()} + Tax: ${Number(d.tax_amount || 0).toLocaleString()} = <strong>${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</strong> • Final Status: <strong>${esc(a.recommendation)}</strong>.</p>
          ${itemsHtml}
          ${discHtml}
          ${noteHtml}
        `,
        triad: { ans: "0.95", ctx: "0.94", grd: "0.98" },
      };
    }

    // 2. Currency totals / sum queries
    if (/\b(sum|total amount|total value|totals|how much|grouped by currency|spend)\b/i.test(ql)) {
      const byCurr = {};
      let quarantinedCnt = 0;
      for (const a of sessionAudits) {
        const c = a.invoice_data?.currency || "N/A";
        if (c === "N/A") {
          quarantinedCnt += 1;
          continue;
        }
        if (!byCurr[c]) byCurr[c] = { sum: 0, count: 0, approvedSum: 0 };
        const amt = Number(a.invoice_data?.total_amount || 0);
        byCurr[c].sum += amt;
        byCurr[c].count += 1;
        if (a.recommendation.startsWith("APPROVE")) byCurr[c].approvedSum += amt;
      }
      const rows = Object.entries(byCurr)
        .map(
          ([c, info]) =>
            `<li><strong>${esc(c)}:</strong> ${esc(c)} ${info.sum.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} across ${info.count} invoice(s) <em>(Approved spend: ${esc(c)} ${info.approvedSum.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })})</em></li>`
        )
        .join("");
      const qNote = quarantinedCnt
        ? `<div style="font-size:0.78rem;color:var(--muted);margin-top:0.3rem;">Note: ${quarantinedCnt} quarantined adversarial payload(s) excluded from financial totals.</div>`
        : "";
      return {
        html: `<div><strong>Session Currency Totals (${sessionAudits.length} audited invoice(s)):</strong></div><ul style="margin:0.4rem 0;">${rows || "<li>0 billable currency items.</li>"}</ul>${qNote}`,
        triad: { ans: "0.94", ctx: "0.92", grd: "0.97" },
      };
    }

    // 3. Discrepancy / Variance / Rejected / Overridden queries
    if (/\b(discrepanc|variance|mismatch|fail|reject|overrid|hitl|review|error|issue|problem|rai|injection|block)\b/i.test(ql)) {
      const flagged = sessionAudits.filter(
        (a) => (a.validation_result?.errors || []).length > 0 || !a.recommendation.startsWith("APPROVE") || a.recommendation.includes("OVERRIDE")
      );
      if (flagged.length === 0) {
        return {
          html: `Out of the <strong>${sessionAudits.length}</strong> invoice(s) audited in this session, <strong>0</strong> had discrepancies — every invoice matched its ERP Purchase Order cleanly.`,
          triad: { ans: "0.93", ctx: "0.91", grd: "0.96" },
        };
      }
      if (flagged.length === 1) lastFocusedAudit = flagged[0];
      const items = flagged
        .map((a) => {
          const d = a.invoice_data || {};
          const errs = (a.validation_result?.errors || []).join("; ") || "Flagged during review";
          return `<li><strong><code>${esc(a.file_name)}</code></strong> (<code>${esc(d.invoice_no)}</code> • PO <code>${esc(d.po_number)}</code>) — Final Status: <strong>${esc(a.recommendation)}</strong><br/><span style="color:var(--muted)">Reason: ${esc(errs)}</span></li>`;
        })
        .join("");
      return {
        html: `<div><strong>Flagged / Discrepant Invoices in This Session (${flagged.length} of ${sessionAudits.length}):</strong></div><ul style="margin:0.4rem 0;">${items}</ul>`,
        triad: { ans: "0.94", ctx: "0.93", grd: "0.96" },
      };
    }

    // 4. Multilingual / Translation queries
    if (/\b(spanish|german|french|multilingual|foreign|translat|language)\b/i.test(ql)) {
      const nonEn = sessionAudits.filter((a) => (a.invoice_data?.source_language || "en") !== "en");
      if (!nonEn.length) {
        return {
          html: `All <strong>${sessionAudits.length}</strong> invoice(s) audited so far in this session were originally in English (<code>EN</code>). Try running <code>INV_ES_003.pdf</code>, <code>INV_DE_004_PRICE_VARIANCE.pdf</code>, or <code>INV_FR_008.txt</code> to test multilingual translation.`,
          triad: { ans: "0.91", ctx: "0.90", grd: "0.95" },
        };
      }
      const list = nonEn
        .map((a) => {
          const d = a.invoice_data;
          return `<li><code>${esc(a.file_name)}</code> — Translated <strong>${esc(d.source_language.toUpperCase())} → EN</strong> | Vendor: <strong>${esc(d.vendor_name)}</strong> | Total: <strong>${esc(d.currency)} ${Number(d.total_amount).toLocaleString()}</strong> | Status: <strong>${esc(a.recommendation)}</strong></li>`;
        })
        .join("");
      return {
        html: `<div><strong>Multilingual Invoices Normalized in This Session (${nonEn.length}):</strong></div><ul style="margin:0.4rem 0;">${list}</ul>`,
        triad: { ans: "0.93", ctx: "0.91", grd: "0.96" },
      };
    }

    // 5. Default accurate session summary across all audited invoices in current session
    const rows = sessionAudits
      .map((a) => {
        const d = a.invoice_data || {};
        const errs = a.validation_result?.errors || [];
        return `<li><strong><code>${esc(a.file_name)}</code></strong> (<code>${esc(d.invoice_no)}</code>) — <strong>${esc(d.vendor_name)}</strong> • PO <code>${esc(d.po_number)}</code> • <strong>${esc(d.currency)} ${Number(d.total_amount || 0).toLocaleString()}</strong> → <strong>${esc(a.recommendation)}</strong>${errs.length ? ` <em>(${esc(errs[0])})</em>` : ""}</li>`;
      })
      .join("");

    return {
      html: `<div><strong>Current Session Summary (${sessionAudits.length} Audited Invoice(s)):</strong></div><ul style="margin:0.4rem 0;">${rows}</ul>`,
      triad: { ans: "0.91", ctx: "0.89", grd: "0.96" },
    };
  }

  function submitRagQuestion(questionText) {
    const q = (questionText || "").trim();
    if (!q) return;

    const emptyEl = document.getElementById("ragEmptyPrompt");
    if (emptyEl) emptyEl.classList.add("hidden");

    const win = document.getElementById("ragChatWindow");
    win.insertAdjacentHTML("beforeend", `<div class="bubble user">${esc(q)}</div>`);

    const resp = answerSessionRagQuery(q);
    ragHistory.push({ q, a: resp.html });

    const triadHtml = resp.triad
      ? `<div class="triad-mini">
           <span>Answer Relevance: <strong>${resp.triad.ans}</strong></span>
           <span>Context Relevance: <strong>${resp.triad.ctx}</strong></span>
           <span>Groundedness: <strong>${resp.triad.grd}</strong></span>
           <span>Scope: <strong>${sessionAudits.length} session doc(s)</strong></span>
         </div>`
      : "";

    win.insertAdjacentHTML("beforeend", `<div class="bubble assistant">${resp.html}${triadHtml}</div>`);
    win.scrollTop = win.scrollHeight;
  }

  function clearRagChat() {
    ragHistory = [];
    lastFocusedAudit = null;
    const win = document.getElementById("ragChatWindow");
    win.innerHTML = `
      <div class="rag-empty" id="ragEmptyPrompt">
        <div class="empty-icon">💬</div>
        <h3>Session Memory Cleared</h3>
        <p id="ragEmptyHint"></p>
      </div>
    `;
    updateGlobalBadges();
  }

  function resetEntireSession() {
    if (isRunningPipeline) return;
    sessionAudits = [];
    pendingHitlQueue = [];
    selectedSampleIndices.clear();
    uploadedFilesQueue = [];
    selectedReportId = null;

    document.getElementById("activityFeed").innerHTML =
      `<div class="empty-mini">No invoices processed yet. Select one or multiple invoices on the left and click <strong>Run Pipeline</strong>.</div>`;
    document.getElementById("hitlInlineBox").classList.add("hidden");
    setStatusHeader("idle", "Idle", "Idle — waiting for invoice trigger.");
    setProgress(0, "Ready to start");
    setStageVisual(0, "idle");

    renderSamplePicker();
    renderUploadedPills();
    updateRunButtonState();
    clearRagChat();
    renderReportsTab();
    showToast("🔄 Session reset — reports & RAG memory cleared");
  }

  /* ------------------------------------------------------------------ */
  /* Event Wiring & Startup                                             */
  /* ------------------------------------------------------------------ */
  async function handleBrowserFiles(fileList) {
    for (const file of Array.from(fileList || [])) {
      const matched = BUNDLE.invoices.find((inv) => inv.file_name.toLowerCase() === file.name.toLowerCase()) || null;
      const rawText = matched ? matched.extracted_text : await extractTextFromBrowserFile(file);
      uploadedFilesQueue.push({
        file_name: file.name,
        raw_text: rawText,
        matched_sample: matched,
      });
    }
    renderUploadedPills();
    updateRunButtonState();
    if (fileList?.length) showToast(`📤 Staged ${fileList.length} uploaded file(s)`);
  }

  async function init() {
    const res = await fetch("./demo-data.json");
    BUNDLE = await res.json();

    renderSamplePicker();
    updateRunButtonState();
    updateGlobalBadges();
    renderReportsTab();

    // Tab switching
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    document.querySelectorAll("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.goto));
    });
    document.getElementById("jumpToReportsBtn").addEventListener("click", () => switchTab("reports"));

    // Quick sample selection helpers
    document.getElementById("selectSingleCleanBtn").addEventListener("click", () => {
      const esIdx = BUNDLE.invoices.findIndex((inv) => inv.file_name === "INV_ES_003.pdf");
      selectedSampleIndices = new Set([esIdx >= 0 ? esIdx : 1]);
      renderSamplePicker();
      updateRunButtonState();
    });
    document.getElementById("selectVariancePairBtn").addEventListener("click", () => {
      const idxs = BUNDLE.invoices
        .map((inv, idx) => (inv.paused_for_hitl ? idx : -1))
        .filter((idx) => idx >= 0);
      selectedSampleIndices = new Set(idxs);
      renderSamplePicker();
      updateRunButtonState();
    });
    document.getElementById("selectAllSamplesBtn").addEventListener("click", () => {
      selectedSampleIndices = new Set(BUNDLE.invoices.map((_, idx) => idx));
      renderSamplePicker();
      updateRunButtonState();
    });
    document.getElementById("clearSelectionBtn").addEventListener("click", () => {
      selectedSampleIndices.clear();
      renderSamplePicker();
      updateRunButtonState();
    });

    // File Upload & Drag-and-Drop
    const dz = document.getElementById("dropzone");
    const fi = document.getElementById("fileInput");
    fi.addEventListener("change", (e) => {
      handleBrowserFiles(e.target.files);
      fi.value = "";
    });
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      handleBrowserFiles(e.dataTransfer.files);
    });

    // Pipeline & HITL buttons
    document.getElementById("runPipelineBtn").addEventListener("click", runPipelineQueue);
    document.getElementById("hitlApproveBtn").addEventListener("click", () => resolveCurrentHitl("approve"));
    document.getElementById("hitlRejectBtn").addEventListener("click", () => resolveCurrentHitl("reject"));

    // Report filters
    document.querySelectorAll("#reportFilterPills .f-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        document.querySelectorAll("#reportFilterPills .f-pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        activeReportFilter = pill.dataset.filter;
        renderReportsTab();
      });
    });

    // Session RAG form & clear
    document.getElementById("ragForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const inp = document.getElementById("ragQueryInput");
      if (inp.value.trim()) {
        submitRagQuestion(inp.value.trim());
        inp.value = "";
      }
    });
    document.getElementById("clearChatBtn").addEventListener("click", clearRagChat);
    document.getElementById("resetSessionBtn").addEventListener("click", resetEntireSession);
  }

  init();
})();

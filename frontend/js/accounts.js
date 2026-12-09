import { api } from "./api.js";
import { initAppShell, updateTopbarSyncTime } from "./layout.js";
import { escapeHTML, formatINR, showToast, statusBadge, timeAgo } from "./utils.js";

let providersList = [];
let accountsList = [];
let pendingOAuth = { brokerCode: null, brokerName: "", reconnectId: null };
let selectedFile = null;
let parsedCsvHeaders = [];

function openModal(id) {
  document.getElementById(id)?.classList.add("is-open");
}

function closeModal(id) {
  document.getElementById(id)?.classList.remove("is-open");
}

document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
});

async function loadAccounts() {
  const [provRes, accRes] = await Promise.all([
    api.get("/brokers/providers/"),
    api.get("/brokers/accounts/"),
  ]);
  providersList = provRes.providers || [];
  accountsList = accRes.accounts || [];

  const latestSync = accountsList
    .map((a) => a.last_synced_at)
    .filter(Boolean)
    .sort()
    .pop();
  updateTopbarSyncTime(latestSync || null);

  renderBrokerPicker();
  renderAccountsGrid();
  renderWizardAccountsSelect();
}

function renderBrokerPicker() {
  const grid = document.getElementById("brokerPickerGrid");
  grid.innerHTML = providersList
    .map(
      (p) => `
      <div class="card broker-card">
        <div>
          <h3 style="margin-bottom:4px;">${escapeHTML(p.broker_name)}</h3>
          <p class="text-muted" style="font-size:0.75rem;">${escapeHTML(p.access_scope)}</p>
          <div style="margin-top:8px;">
            ${
              p.has_own_key
                ? `<span class="badge badge--gain">Your API Key Saved</span>`
                : p.oauth_configured
                ? `<span class="badge badge--gain">Platform OAuth Ready</span>`
                : `<span class="badge badge--warn">Add Your Key in Settings</span>`
            }
          </div>
        </div>
        <div class="broker-card__actions">
          ${
            p.oauth_configured
              ? `<button type="button" class="btn btn--primary btn--sm" data-pick-broker="${escapeHTML(p.broker_code)}" data-pick-name="${escapeHTML(p.broker_name)}">Connect via OAuth</button>`
              : `<a href="/pages/settings.html#brokerKeysCard" class="btn btn--primary btn--sm">Add API Key in Settings</a>`
          }
          <button type="button" class="btn btn--secondary btn--sm" data-pick-csv="${escapeHTML(p.broker_code)}">
            Use CSV / CAS
          </button>
        </div>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll("[data-pick-broker]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openConsentFlow(btn.dataset.pickBroker, btn.dataset.pickName, null);
    });
  });

  grid.querySelectorAll("[data-pick-csv]").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeModal("brokerPickerModal");
      document.getElementById("csvBrokerCode").value = btn.dataset.pickCsv;
      openModal("csvAccountModal");
    });
  });
}

function openConsentFlow(brokerCode, brokerName, reconnectId) {
  closeModal("brokerPickerModal");
  pendingOAuth = { brokerCode, brokerName, reconnectId };
  document.getElementById("consentBrokerName").textContent = brokerName;
  document.getElementById("consentAgreeCheck").checked = false;
  document.getElementById("consentAccountLabel").value = "";
  openModal("consentModal");
}

function renderAccountsGrid() {
  const grid = document.getElementById("accountsGrid");
  if (!accountsList.length) {
    grid.innerHTML = `
      <div class="empty-state" style="grid-column:1 / -1;padding:32px 16px;">
        <h3 class="empty-state__title">No broker accounts connected yet</h3>
        <p class="empty-state__desc">Connect Zerodha, Upstox, or Groww via read-only OAuth, or create a statement account below to upload CSV/Excel files.</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = accountsList
    .map((a) => {
      const isOAuth = a.connection_type === "oauth";
      const showReconnect = isOAuth && (a.status === "token_expired" || a.status === "disconnected");
      const showSync = isOAuth && (a.status === "connected" || a.status === "sync_failed");
      return `
        <article class="card broker-card">
          <div>
            <div class="broker-card__top">
              <div>
                <h3>${escapeHTML(a.account_label || a.broker_name)}</h3>
                <p class="text-muted" style="font-size:0.75rem;">
                  ${escapeHTML(a.broker_name)} ${a.broker_user_id ? `· ID: ${escapeHTML(a.broker_user_id)}` : ""}
                </p>
              </div>
              ${statusBadge(a.status)}
            </div>
            <div style="margin-top:12px;display:flex;justify-content:space-between;font-size:0.875rem;">
              <span class="text-muted">Value</span>
              <strong class="mono">${formatINR(a.current_value)}</strong>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.8125rem;margin-top:4px;">
              <span class="text-muted">Holdings</span>
              <span>${a.holdings_count}</span>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.8125rem;margin-top:4px;">
              <span class="text-muted">Last synced</span>
              <span>${escapeHTML(timeAgo(a.last_synced_at))}</span>
            </div>
            ${
              a.last_sync_error
                ? `<p class="text-loss" style="font-size:0.75rem;margin-top:8px;">${escapeHTML(a.last_sync_error)}</p>`
                : ""
            }
          </div>
          <div class="broker-card__actions">
            ${
              showSync
                ? `<button type="button" class="btn btn--secondary btn--sm" data-acc-sync="${a.id}">${a.status === "sync_failed" ? "Retry Sync" : "Sync Now"}</button>`
                : ""
            }
            ${
              showReconnect
                ? `<button type="button" class="btn btn--primary btn--sm" data-acc-reconnect="${a.id}" data-broker-code="${escapeHTML(a.broker_code)}" data-broker-name="${escapeHTML(a.broker_name)}">Reconnect</button>`
                : ""
            }
            ${
              isOAuth && a.status !== "disconnected"
                ? `<button type="button" class="btn btn--secondary btn--sm" data-acc-disconnect="${a.id}">Disconnect</button>`
                : ""
            }
            <button type="button" class="btn btn--danger btn--sm" data-acc-delete="${a.id}">Remove</button>
          </div>
        </article>
      `;
    })
    .join("");

  grid.querySelectorAll("[data-acc-sync]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      btn.textContent = "Syncing…";
      try {
        const res = await api.post(`/brokers/accounts/${btn.dataset.accSync}/sync/`, {});
        if (res.result?.status === "connected") {
          showToast(`Synced ${res.result.synced_count} holdings.`, "success");
        } else {
          showToast(res.result?.error || "Sync encountered an issue.", "error");
        }
        await loadAccounts();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  grid.querySelectorAll("[data-acc-reconnect]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openConsentFlow(btn.dataset.brokerCode, btn.dataset.brokerName, Number(btn.dataset.accReconnect));
    });
  });

  grid.querySelectorAll("[data-acc-disconnect]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Disconnect this broker and revoke/delete its stored OAuth access token?")) return;
      const deleteData = confirm("Also delete holdings and transactions synced from this connection? Click OK to delete them, or Cancel to keep historical holdings.");
      try {
        await api.post(`/brokers/accounts/${btn.dataset.accDisconnect}/disconnect/`, { delete_data: deleteData });
        showToast("Broker token revoked and disconnected.", "success");
        await loadAccounts();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  grid.querySelectorAll("[data-acc-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Remove this account and all holdings imported under it?")) return;
      try {
        await api.del(`/brokers/accounts/${btn.dataset.accDelete}/`);
        showToast("Account removed.", "success");
        await loadAccounts();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderWizardAccountsSelect() {
  const sel = document.getElementById("wizAccountSelect");
  if (!accountsList.length) {
    sel.innerHTML = `<option value="">No accounts yet — create one first</option>`;
    return;
  }
  sel.innerHTML = accountsList
    .map((a) => `<option value="${a.id}">${escapeHTML(a.account_label || a.broker_name)} (${escapeHTML(a.broker_name)})</option>`)
    .join("");
}

// Modal triggers
document.getElementById("openConnectModalBtn").addEventListener("click", () => openModal("brokerPickerModal"));
document.getElementById("wizQuickCreateBtn").addEventListener("click", () => openModal("csvAccountModal"));

document.getElementById("syncAllBtn").addEventListener("click", async () => {
  try {
    const res = await api.post("/brokers/sync-all/", {});
    showToast(`Processed ${(res.results || []).length} OAuth account(s).`, "success");
    await loadAccounts();
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("proceedOAuthBtn").addEventListener("click", async () => {
  if (!document.getElementById("consentAgreeCheck").checked) {
    showToast("Please accept the read-only consent checkbox to continue.", "error");
    return;
  }
  try {
    const res = await api.post("/brokers/connect/", {
      broker_code: pendingOAuth.brokerCode,
      account_label: document.getElementById("consentAccountLabel").value.trim(),
      consent_accepted: true,
      account_id: pendingOAuth.reconnectId,
    });
    window.location.href = res.auth_url;
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("csvAccountForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api.post("/brokers/accounts/csv/", {
      broker_code: document.getElementById("csvBrokerCode").value,
      broker_name: document.getElementById("csvBrokerName").value.trim(),
      account_label: document.getElementById("csvAccountLabel").value.trim(),
    });
    closeModal("csvAccountModal");
    showToast("Statement account created.", "success");
    await loadAccounts();
    document.getElementById("wizAccountSelect").value = res.account.id;
  } catch (err) {
    showToast(err.message, "error");
  }
});

// CSV / Excel Upload Wizard
const dropzone = document.getElementById("csvDropzone");
const fileInput = document.getElementById("csvFileInput");
const previewStep = document.getElementById("wizPreviewStep");

function parseCSVLine(line) {
  const result = [];
  let current = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      inQuotes = !inQuotes;
    } else if (ch === "," && !inQuotes) {
      result.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  result.push(current.trim());
  return result;
}

function renderMappingFields(headers) {
  const mode = document.getElementById("wizImportMode").value;
  const fields =
    mode === "transactions"
      ? [
          { key: "symbol", label: "Symbol *" },
          { key: "tx_type", label: "Tx Type (BUY/SELL) *" },
          { key: "quantity", label: "Quantity *" },
          { key: "price", label: "Price *" },
          { key: "executed_at", label: "Trade Date" },
          { key: "isin", label: "ISIN" },
        ]
      : [
          { key: "symbol", label: "Symbol *" },
          { key: "quantity", label: "Quantity *" },
          { key: "average_price", label: "Average Price *" },
          { key: "last_price", label: "Last Price (LTP)" },
          { key: "isin", label: "ISIN" },
          { key: "sector", label: "Sector" },
        ];

  const options = [`<option value="">Auto-detect</option>`]
    .concat(headers.map((h) => `<option value="${escapeHTML(h)}">${escapeHTML(h)}</option>`))
    .join("");

  document.getElementById("wizMappingFields").innerHTML = fields
    .map((f) => {
      const autoMatch = headers.find((h) => h.toLowerCase().replace(/[^a-z0-9]/g, "") === f.key.replace("_", ""));
      return `
        <div class="form-group">
          <label class="form-label" for="map_${f.key}">${escapeHTML(f.label)}</label>
          <select id="map_${f.key}" data-map-field="${f.key}" class="form-control">
            ${options}
          </select>
        </div>
      `;
    })
    .join("");

  fields.forEach((f) => {
    const match = headers.find((h) => {
      const norm = h.toLowerCase().replace(/[\s\-_.]/g, "");
      if (f.key === "symbol") return ["symbol", "tradingsymbol", "scrip", "stock"].includes(norm);
      if (f.key === "quantity") return ["quantity", "qty", "units"].includes(norm);
      if (f.key === "average_price") return ["averageprice", "avgprice", "avgcost", "buyavg"].includes(norm);
      if (f.key === "last_price") return ["lastprice", "ltp", "closingprice", "nav"].includes(norm);
      if (f.key === "tx_type") return ["txtype", "transactiontype", "tradetype", "type", "side"].includes(norm);
      return norm === f.key.replace("_", "");
    });
    if (match) {
      document.getElementById(`map_${f.key}`).value = match;
    }
  });
}

function handleSelectedFile(file) {
  if (!file) return;
  selectedFile = file;
  document.getElementById("dropzoneFileLabel").textContent = `${file.name} (${Math.round(file.size / 1024)} KB)`;
  previewStep.style.display = "flex";

  if (file.name.toLowerCase().endsWith(".csv")) {
    const reader = new FileReader();
    reader.onload = () => {
      const lines = String(reader.result || "").split(/\r?\n/).filter((l) => l.trim());
      if (!lines.length) {
        showToast("CSV file appears empty.", "error");
        return;
      }
      parsedCsvHeaders = parseCSVLine(lines[0]);
      const sampleRows = lines.slice(1, 6).map(parseCSVLine);
      renderMappingFields(parsedCsvHeaders);

      document.getElementById("wizPreviewTableWrap").innerHTML = `
        <table class="table">
          <thead><tr>${parsedCsvHeaders.map((h) => `<th scope="col">${escapeHTML(h)}</th>`).join("")}</tr></thead>
          <tbody>
            ${sampleRows
              .map(
                (r) =>
                  `<tr>${parsedCsvHeaders.map((_, idx) => `<td>${escapeHTML(r[idx] ?? "")}</td>`).join("")}</tr>`
              )
              .join("")}
          </tbody>
        </table>
      `;
      const valMsg = document.getElementById("wizValidationMsg");
      valMsg.style.display = "flex";
      valMsg.textContent = `Previewing ${sampleRows.length} of ${Math.max(0, lines.length - 1)} data rows.`;
    };
    reader.readAsText(file);
  } else if (file.name.toLowerCase().endsWith(".pdf")) {
    parsedCsvHeaders = [];
    document.getElementById("wizImportMode").value = "cas_pdf";
    document.getElementById("casPasswordWrap").style.display = "block";
    document.getElementById("wizMappingFields").innerHTML = "";
    document.getElementById("wizPreviewTableWrap").innerHTML = `<p class="text-muted" style="padding:12px;">CAS PDF selected (${escapeHTML(file.name)}). Enter password above if your statement is password-protected, then click Confirm Import.</p>`;
    document.getElementById("wizValidationMsg").style.display = "none";
  } else {
    parsedCsvHeaders = [];
    renderMappingFields([]);
    document.getElementById("wizPreviewTableWrap").innerHTML = `<p class="text-muted" style="padding:12px;">Excel file selected (${escapeHTML(file.name)}). Columns will be auto-detected on upload by Pandas.</p>`;
    document.getElementById("wizValidationMsg").style.display = "none";
  }
}

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
});
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("is-dragover"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("is-dragover");
  if (e.dataTransfer?.files?.length) handleSelectedFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => {
  if (fileInput.files?.length) handleSelectedFile(fileInput.files[0]);
});
document.getElementById("wizImportMode").addEventListener("change", (e) => {
  document.getElementById("casPasswordWrap").style.display = e.target.value === "cas_pdf" ? "block" : "none";
  if (selectedFile && selectedFile.name.toLowerCase().endsWith(".csv")) renderMappingFields(parsedCsvHeaders);
});
document.getElementById("wizResetBtn").addEventListener("click", () => {
  selectedFile = null;
  fileInput.value = "";
  previewStep.style.display = "none";
  document.getElementById("dropzoneFileLabel").textContent = "or click to browse from your computer";
});

document.getElementById("wizConfirmImportBtn").addEventListener("click", async () => {
  const accountId = document.getElementById("wizAccountSelect").value;
  if (!accountId) {
    showToast("Please select or create a target account first.", "error");
    return;
  }
  if (!selectedFile) {
    showToast("Please select a CSV or Excel file.", "error");
    return;
  }
  const mapping = {};
  document.querySelectorAll("[data-map-field]").forEach((sel) => {
    if (sel.value) mapping[sel.dataset.mapField] = sel.value;
  });

  const fd = new FormData();
  fd.append("file", selectedFile);
  fd.append("account_id", accountId);
  fd.append("import_mode", document.getElementById("wizImportMode").value);
  fd.append("replace_existing", document.getElementById("wizReplaceExisting").checked ? "true" : "false");
  const pdfPwd = document.getElementById("casPdfPassword")?.value || "";
  if (pdfPwd) fd.append("pdf_password", pdfPwd);
  if (Object.keys(mapping).length) fd.append("column_mapping", JSON.stringify(mapping));

  const btn = document.getElementById("wizConfirmImportBtn");
  btn.disabled = true;
  btn.textContent = "Importing…";
  try {
    const res = await api.upload("/portfolio/import/", fd);
    if (document.getElementById("casPdfPassword")) document.getElementById("casPdfPassword").value = "";
    showToast(`Imported ${res.imported_count} ${res.mode} record(s).`, "success");
    const valMsg = document.getElementById("wizValidationMsg");
    valMsg.style.display = "flex";
    valMsg.className = res.skipped_count ? "alert alert--warn" : "alert alert--gain";
    valMsg.textContent = `Imported: ${res.imported_count} · Skipped: ${res.skipped_count}${res.errors?.length ? ` (${res.errors[0]})` : ""}`;
    await loadAccounts();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Confirm Import";
  }
});

async function handleQueryParams() {
  const params = new URLSearchParams(window.location.search);
  const oauth = params.get("oauth");
  const banner = document.getElementById("oauthBanner");
  if (oauth === "success") {
    const skel = document.getElementById("oauthSyncSkeleton");
    skel.style.display = "block";
    banner.innerHTML = `<div class="alert alert--gain"><span>Broker connected successfully! Holdings have been synchronized.</span></div>`;
    setTimeout(() => { skel.style.display = "none"; }, 600);
  } else if (oauth === "error") {
    const reason = params.get("reason") || "Broker authorization failed.";
    banner.innerHTML = `<div class="alert alert--loss"><span>OAuth connection failed: ${escapeHTML(reason)}</span></div>`;
  }
  const connectParam = params.get("connect");
  if (connectParam) {
    const match = providersList.find((p) => p.broker_code === connectParam);
    if (match) openConsentFlow(match.broker_code, match.broker_name, null);
  }
  const modeParam = params.get("mode");
  if (modeParam) {
    const modeSel = document.getElementById("wizImportMode");
    if (modeSel) modeSel.value = modeParam;
  }
}

initAppShell({ pageId: "accounts", pageTitle: "Multi-Broker Account Management", onSynced: loadAccounts }).then(
  async (ok) => {
    if (!ok) return;
    await loadAccounts();
    await handleQueryParams();
  }
);

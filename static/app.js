(() => {
  "use strict";
  const state = {apiKey: sessionStorage.getItem("crop_api_key") || "", shipments: [], selectedShipment: null, toastTimer: null, searchTimer: null};
  const $ = (selector) => document.querySelector(selector);
  const count = (value) => new Intl.NumberFormat().format(value || 0);
  const safe = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
  const title = (value) => String(value || "").replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
  const temp = (value) => value === null || value === undefined || value === "" ? "—" : (Number.isFinite(Number(value)) ? Number(value).toFixed(1) + "°C" : "—");
  const dateText = (value) => {
    if (!value) return "Not set";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Not set" : date.toLocaleString([], {dateStyle:"medium",timeStyle:"short"});
  };

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body) headers.set("Content-Type", "application/json");
    if (state.apiKey) headers.set("X-API-Key", state.apiKey);
    const response = await fetch(path, {...options, headers});
    const body = (response.headers.get("content-type") || "").includes("application/json") ? await response.json() : null;
    if (!response.ok) {
      const detail = body?.detail;
      const message = Array.isArray(detail) ? detail.map((item) => item.msg).join("; ") : (detail || "Request failed (" + response.status + ")");
      throw new Error(message);
    }
    return body;
  }

  function notify(message) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => toast.classList.remove("show"), 3200);
  }
  function showDialog(id) {
    const dialog = document.getElementById(id);
    if (dialog && !dialog.open) dialog.showModal();
  }
  function closeDialog(id) {
    const dialog = document.getElementById(id);
    if (dialog?.open) dialog.close();
  }
  function auditDescription(event) {
    const details = event.details || {};
    if (event.event_type === "shipment.created") {
      return "Shipment registered with " + safe(title(details.status || "planned")) + " status.";
    }
    if (event.event_type === "shipment.updated") {
      const fields = (details.changed_fields || []).join(", ");
      const statusChange = details.before?.status !== details.after?.status
        ? " Status: " + title(details.before?.status) + " → " + title(details.after?.status) + "."
        : "";
      return "Updated " + safe(fields || "shipment details") + "." + safe(statusChange);
    }
    if (event.event_type === "telemetry.recorded") {
      return "Recorded " + safe(temp(details.temperature_c)) + " from " +
        safe(details.source || "sensor") + (details.door_open ? " with door open." : ".");
    }
    return "Operational event recorded.";
  }

  function riskMarkup(risk) {
    const level = risk?.level || "unknown";
    const score = risk?.score === null || risk?.score === undefined ? "No data" : risk.score + "/100";
    return '<span class="risk-pill risk-' + safe(level) + '">' + safe(title(level)) + ' · ' + safe(score) + '</span>';
  }

  function renderMetrics(metrics) {
    $("#metric-total").textContent = count(metrics.total_shipments);
    $("#metric-active").textContent = count(metrics.active_shipments);
    $("#metric-compliance").innerHTML = metrics.temperature_compliance_pct === null ? '—<small>%</small>' : Number(metrics.temperature_compliance_pct).toFixed(1) + '<small>%</small>';
    $("#metric-attention").textContent = count(metrics.shipments_needing_attention);
    $("#metric-planned").textContent = count(metrics.planned_shipments) + " planned";
    $("#metric-transit").textContent = count(metrics.in_transit_shipments) + " in transit";
    $("#metric-readings").textContent = count(metrics.telemetry_readings) + " readings";
    $("#metric-exceptions").textContent = count(metrics.exception_shipments) + " exceptions";
    $("#in-band-count").textContent = count(metrics.telemetry_readings - metrics.excursion_readings);
    $("#out-band-count").textContent = count(metrics.excursion_readings);
    const compliance = metrics.temperature_compliance_pct;
    const ring = $("#compliance-ring");
    if (compliance === null) {
      $("#compliance-ring-value").textContent = "—";
      ring.style.background = "conic-gradient(#2b3d54 0deg 360deg)";
      ring.setAttribute("aria-label", "Temperature compliance not yet available");
      $("#compliance-note").textContent = "No telemetry has been recorded yet. Compliance will appear after the first reading.";
    } else {
      const degrees = Math.max(0, Math.min(100, compliance)) * 3.6;
      $("#compliance-ring-value").textContent = Number(compliance).toFixed(1) + "%";
      ring.style.background = "conic-gradient(var(--green) 0deg " + degrees + "deg, #2b3d54 " + degrees + "deg 360deg)";
      ring.setAttribute("aria-label", "Temperature compliance " + Number(compliance).toFixed(1) + " percent");
      $("#compliance-note").textContent = count(metrics.excursion_readings) + " out-of-band samples from " + count(metrics.telemetry_readings) + " recorded readings.";
    }
  }

  function renderAttention(items, total = items.length) {
    $("#queue-count").textContent = total;
    const target = $("#attention-list");
    if (!items.length) {
      target.innerHTML = '<div class="empty-note">No shipments currently meet the attention threshold. Shipments without readings remain marked unknown rather than receiving an assumed risk score.</div>';
      return;
    }
    target.innerHTML = items.slice(0, 5).map((item) => {
      const risk = item.risk || {};
      const score = risk.score === null ? "No data" : safe(risk.score) + " / 100";
      return '<button class="attention-item" type="button" data-action="view" data-id="' + safe(item.id) + '">' +
        '<span class="attention-indicator ' + safe(risk.level) + '"></span><span><strong>' + safe(item.reference) +
        '</strong><small>' + safe(item.product_name) + ' · ' + safe(title(risk.level)) + '</small></span>' +
        '<span class="risk-mini ' + safe(risk.level) + '">' + score + '</span></button>';
    }).join("");
  }

  function renderShipments(items, total) {
    state.shipments = items;
    const target = $("#shipment-rows");
    if (!items.length) {
      target.innerHTML = '<tr><td colspan="6" class="table-empty">No shipments match this view. Create a shipment to begin tracking cold-chain movements.</td></tr>';
    } else {
      target.innerHTML = items.map((item) => {
        const risk = item.risk || {};
        return '<tr><td><div class="shipment-ref">' + safe(item.reference) + '</div><div class="shipment-product">' + safe(item.product_name) + '</div></td>' +
          '<td><span class="route-text">' + safe(item.origin) + '</span><span class="route-arrow">→</span><span class="route-text">' + safe(item.destination) + '</span></td>' +
          '<td><span class="status-pill status-' + safe(item.status) + '">' + safe(title(item.status)) + '</span></td>' +
          '<td><span class="temp-value">' + safe(temp(risk.latest_temperature_c)) + '</span></td><td>' + riskMarkup(risk) + '</td>' +
          '<td><button class="row-action" type="button" data-action="view" data-id="' + safe(item.id) + '">View details →</button></td></tr>';
      }).join("");
    }
    $("#table-count").textContent = "Showing " + items.length + " of " + count(total) + " shipments";
    const select = $("#telemetry-shipment");
    const current = select.value;
    select.innerHTML = items.map((item) => '<option value="' + safe(item.id) + '">' + safe(item.reference) + ' · ' + safe(item.product_name) + '</option>').join("");
    if (items.some((item) => item.id === current)) select.value = current;
    if (!items.length) select.innerHTML = '<option value="">No shipments available</option>';
  }

  async function refresh() {
    $("#last-updated").textContent = "Syncing…";
    try {
      const query = new URLSearchParams();
      const search = $("#search-input").value.trim();
      const filter = $("#status-filter").value;
      if (search) query.set("q", search);
      if (filter) query.set("status", filter);
      const results = await Promise.all([api("/api/v1/dashboard"), api("/api/v1/shipments?" + query.toString())]);
      renderMetrics(results[0].metrics);
      renderAttention(results[0].attention_queue, results[0].attention_count);
      renderShipments(results[1].items, results[1].total);
      $("#service-state").classList.remove("offline");
      $("#service-state").lastChild.textContent = " API connected";
      $("#last-updated").textContent = "Updated " + new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
    } catch (error) {
      $("#service-state").classList.add("offline");
      $("#service-state").lastChild.textContent = " API unavailable";
      $("#last-updated").textContent = "Sync failed";
      $("#shipment-rows").innerHTML = '<tr><td colspan="6" class="table-empty">' + safe(error.message) + '. Check the service and API settings, then refresh.</td></tr>';
      notify(error.message);
    }
  }

  async function openDetails(id) {
    try {
      const item = await api("/api/v1/shipments/" + encodeURIComponent(id));
      state.selectedShipment = item;
      const risk = item.risk || {};
      const reasons = (risk.reasons || []).map((reason) => '<div class="detail-reason">' + safe(reason) + '</div>').join("");
      const recommendations = (risk.recommendations || []).map((value) => '<div class="detail-recommendation">• ' + safe(value) + '</div>').join("");
      const readings = (item.telemetry || []).slice(0, 4).map((reading) =>
        '<div class="detail-reason">' + safe(dateText(reading.recorded_at)) + ' · ' + safe(temp(reading.temperature_c)) + ' · ' +
        (reading.door_open ? "Door open" : "Door closed") + '</div>').join("");
      const activity = (item.audit_events || []).map((entry) =>
        '<div class="detail-reason"><strong>' + safe(title(entry.event_type)) + '</strong> · ' +
        safe(dateText(entry.occurred_at)) + '<br>' + auditDescription(entry) + '</div>').join("");
      $("#detail-title").textContent = item.reference;
      $("#detail-content").innerHTML = '<div class="detail-grid">' +
        '<div class="detail-cell"><small>Product</small><strong>' + safe(item.product_name) + '</strong></div>' +
        '<div class="detail-cell"><small>Carrier</small><strong>' + safe(item.carrier || "Not assigned") + '</strong></div>' +
        '<div class="detail-cell"><small>Route</small><strong>' + safe(item.origin) + ' → ' + safe(item.destination) + '</strong></div>' +
        '<div class="detail-cell"><small>Status / priority</small><strong>' + safe(title(item.status)) + ' · ' + safe(title(item.priority)) + '</strong></div>' +
        '<div class="detail-cell"><small>Temperature band</small><strong>' + safe(temp(item.target_min_c)) + ' to ' + safe(temp(item.target_max_c)) + '</strong></div>' +
        '<div class="detail-cell"><small>Estimated arrival</small><strong>' + safe(dateText(item.eta_utc)) + '</strong></div>' +
        '<div class="detail-cell"><small>Latest temperature</small><strong>' + safe(temp(risk.latest_temperature_c)) + '</strong></div>' +
        '<div class="detail-cell"><small>Risk assessment</small><strong>' + safe(title(risk.level)) + ' · ' + (risk.score === null ? "No score" : safe(risk.score) + "/100") + '</strong></div></div>' +
        '<div class="detail-section"><h3>Risk factors</h3>' + (reasons || '<div class="detail-reason">No active risk factors recorded.</div>') + '</div>' +
        '<div class="detail-section"><h3>Operator recommendations</h3>' + (recommendations || '<div class="detail-reason">No recommendation is available.</div>') + '</div>' +
        '<div class="detail-section"><h3>Latest telemetry</h3>' + (readings || '<div class="detail-reason">No readings recorded.</div>') + '</div>' +
        '<div class="detail-section"><h3>Recent activity</h3>' + (activity || '<div class="detail-reason">No activity recorded.</div>') + '</div>' +
        '<div class="detail-actions"><select id="detail-status" aria-label="New shipment status">' +
        ["planned","in_transit","exception","delivered","cancelled"].map((value) =>
          '<option value="' + value + '"' + (item.status === value ? " selected" : "") + '>' + safe(title(value)) + '</option>').join("") +
        '</select><button class="button button-secondary" type="button" data-action="save-status" data-id="' + safe(item.id) + '">Update status</button>' +
        '<button class="button button-primary" type="button" data-action="detail-reading" data-id="' + safe(item.id) + '">Add reading</button></div>' +
        '<p class="method-note">Assessment method: ' + safe(risk.method || "CROP-RISK-HEURISTIC-v1") + '. Operational prioritisation only, not a food-safety determination.</p>';
      showDialog("detail-dialog");
    } catch (error) {
      notify(error.message);
    }
  }

  function openTelemetry(shipmentId = "") {
    if (!state.shipments.length) {
      notify("Create a shipment before recording telemetry.");
      return;
    }
    $("#telemetry-form").reset();
    if (shipmentId) $("#telemetry-shipment").value = shipmentId;
    $("#telemetry-form-message").textContent = "";
    showDialog("telemetry-dialog");
  }

  $("#shipment-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form).entries());
    data.target_min_c = Number(data.target_min_c);
    data.target_max_c = Number(data.target_max_c);
    if (data.eta_utc) data.eta_utc = new Date(data.eta_utc).toISOString();
    else delete data.eta_utc;
    if (data.target_min_c >= data.target_max_c) {
      $("#shipment-form-message").textContent = "Maximum temperature must be higher than minimum temperature.";
      return;
    }
    try {
      await api("/api/v1/shipments", {method:"POST",body:JSON.stringify(data)});
      closeDialog("shipment-dialog");
      form.reset();
      notify("Shipment created.");
      await refresh();
    } catch (error) {
      $("#shipment-form-message").textContent = error.message;
    }
  });

  $("#telemetry-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const shipmentId = values.get("shipment_id");
    const humidity = values.get("humidity_percent");
    const data = {temperature_c:Number(values.get("temperature_c")),humidity_percent:humidity === "" ? null : Number(humidity),door_open:values.get("door_open") === "on",source:"dashboard"};
    try {
      await api("/api/v1/shipments/" + encodeURIComponent(shipmentId) + "/telemetry", {method:"POST",body:JSON.stringify(data)});
      closeDialog("telemetry-dialog");
      form.reset();
      notify("Temperature reading saved.");
      await refresh();
      if (state.selectedShipment?.id === shipmentId) await openDetails(shipmentId);
    } catch (error) {
      $("#telemetry-form-message").textContent = error.message;
    }
  });

  $("#settings-form").addEventListener("submit", (event) => {
    event.preventDefault();
    state.apiKey = new FormData(event.currentTarget).get("api_key").trim();
    if (state.apiKey) sessionStorage.setItem("crop_api_key", state.apiKey);
    else sessionStorage.removeItem("crop_api_key");
    closeDialog("settings-dialog");
    notify("API key updated for this browser session.");
    refresh();
  });

  document.addEventListener("click", async (event) => {
    const close = event.target.closest("[data-close]");
    if (close) return closeDialog(close.dataset.close);
    const action = event.target.closest("[data-action]");
    if (!action) return;
    const id = action.dataset.id;
    if (action.dataset.action === "view") await openDetails(id);
    if (action.dataset.action === "detail-reading") {
      closeDialog("detail-dialog");
      openTelemetry(id);
    }
    if (action.dataset.action === "save-status") {
      try {
        await api("/api/v1/shipments/" + encodeURIComponent(id), {method:"PATCH",body:JSON.stringify({status:$("#detail-status").value})});
        notify("Shipment status updated.");
        await refresh();
        await openDetails(id);
      } catch (error) {
        notify(error.message);
      }
    }
  });

  $("#new-shipment").addEventListener("click", () => {
    $("#shipment-form").reset();
    $("#shipment-form-message").textContent = "";
    showDialog("shipment-dialog");
  });
  $("#refresh-button").addEventListener("click", refresh);
  $("#open-settings").addEventListener("click", () => {
    $("#settings-form").elements.namedItem("api_key").value = state.apiKey;
    showDialog("settings-dialog");
  });
  $("#status-filter").addEventListener("change", refresh);
  $("#search-input").addEventListener("input", () => {
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(refresh, 250);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !["INPUT","TEXTAREA","SELECT"].includes(document.activeElement.tagName)) {
      event.preventDefault();
      $("#search-input").focus();
    }
  });
  refresh();
  window.setInterval(refresh, 60000);
})();

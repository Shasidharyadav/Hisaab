// First-run stock setup: the shopkeeper enters the starting catalogue in one table.
// Rows are saved through the existing POST /api/products, so server validation,
// owner-only rules and both stores (SQLite, Firestore) apply unchanged.
// See docs/superpowers/specs/2026-12-05-stock-setup-design.md.

const UNITS = {
  kg: { unit: "g", factor: 1000, decimals: 3, label: "kg" },
  litre: { unit: "ml", factor: 1000, decimals: 3, label: "litre" },
  piece: { unit: "unit", factor: 1, decimals: 0, label: "piece" },
};
const START_ROWS = 3;

function number(value, decimals, label, optional = false) {
  const text = String(value ?? "").trim();
  if (!text) {
    if (optional) return 0;
    throw Error(`${label} is required`);
  }
  if (!/^\d+(\.\d+)?$/.test(text)) throw Error(`${label} must be a positive number`);
  const fraction = text.split(".")[1] || "";
  if (fraction.length > decimals)
    throw Error(decimals ? `${label}: at most ${decimals} decimals` : `${label} must be a whole number`);
  return Number(text);
}

// Converts one table row to the API's units, null for an untouched row; throws on bad input.
export function setupRow(row) {
  const name = String(row.name ?? "").trim();
  const touched = [row.price, row.stock, row.threshold].some((v) => String(v ?? "").trim());
  if (!name && !touched) return null;
  if (!name) throw Error("Product name is required");
  const u = UNITS[row.unit];
  if (!u) throw Error("Choose a unit");
  const price = Math.round(number(row.price, 2, "Price") * 100);
  if (price <= 0) throw Error("Price must be more than ₹0");
  return {
    name,
    unit: u.unit,
    price,
    stock: Math.round(number(row.stock, u.decimals, "Stock") * u.factor),
    threshold: Math.round(number(row.threshold, u.decimals, "Low-stock alert", true) * u.factor),
  };
}

function field(label, input) {
  const wrap = document.createElement("label");
  const caption = document.createElement("span");
  caption.textContent = label;
  wrap.append(caption, input);
  return wrap;
}

function input(name, attrs) {
  const el = document.createElement("input");
  el.name = name;
  Object.assign(el, attrs);
  return el;
}

function createRow() {
  const row = document.createElement("div");
  row.className = "setup-row";
  const unit = document.createElement("select");
  unit.name = "unit";
  for (const [value, u] of Object.entries(UNITS)) unit.append(new Option(u.label, value));
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "icon-btn setup-remove";
  remove.setAttribute("aria-label", "Remove row");
  remove.textContent = "×";
  remove.onclick = () => row.remove();
  const error = document.createElement("p");
  error.className = "setup-row-error";
  error.setAttribute("role", "alert");
  row.append(
    field("Product", input("name", { maxLength: 120, placeholder: "e.g. Rice", autocomplete: "off" })),
    field("Unit", unit),
    field("Price ₹", input("price", { type: "number", min: "0.01", step: "0.01", inputMode: "decimal", placeholder: "per unit" })),
    field("Stock", input("stock", { type: "number", min: "0", step: "any", inputMode: "decimal", placeholder: "0" })),
    field("Low-stock alert", input("threshold", { type: "number", min: "0", step: "any", inputMode: "decimal", placeholder: "0" })),
    remove,
    error,
  );
  return row;
}

function readRow(row) {
  const value = (name) => row.querySelector(`[name=${name}]`).value;
  return { name: value("name"), unit: value("unit"), price: value("price"), stock: value("stock"), threshold: value("threshold") };
}

export function initSetup({ api, onDone, onSkip }) {
  const rows = document.getElementById("setupRows");
  const submit = document.getElementById("setupSubmit");
  const formError = document.getElementById("setupError");
  let busy = false;

  const reset = () => {
    rows.replaceChildren(...Array.from({ length: START_ROWS }, createRow));
    formError.textContent = "";
  };

  document.getElementById("setupAddRow").onclick = () => {
    const row = createRow();
    rows.append(row);
    row.querySelector("[name=name]").focus();
  };
  document.getElementById("setupSkip").onclick = () => onSkip();

  document.getElementById("setupForm").onsubmit = async (event) => {
    event.preventDefault();
    if (busy) return;
    formError.textContent = "";
    const valid = [];
    let invalid = 0;
    for (const row of rows.querySelectorAll(".setup-row")) {
      const error = row.querySelector(".setup-row-error");
      error.textContent = "";
      try {
        const payload = setupRow(readRow(row));
        if (payload) valid.push([row, payload]);
      } catch (e) {
        error.textContent = e.message;
        invalid++;
      }
    }
    if (invalid) return;
    if (!valid.length) {
      formError.textContent = "Add at least one product, or skip for now.";
      return;
    }
    busy = true;
    submit.disabled = true;
    let saved = 0;
    try {
      for (const [row, payload] of valid) {
        try {
          await api("products", payload);
          row.remove();
          saved++;
        } catch (e) {
          row.querySelector(".setup-row-error").textContent = e.message;
        }
      }
    } finally {
      busy = false;
      submit.disabled = false;
    }
    // Drop untouched rows; what remains are rows the server rejected.
    for (const row of rows.querySelectorAll(".setup-row"))
      if (!row.querySelector(".setup-row-error").textContent) row.remove();
    if (!rows.querySelector(".setup-row")) {
      reset();
      await onDone(saved);
    } else if (saved) {
      formError.textContent = `${saved} saved. Fix the rows below and save again.`;
    }
  };

  reset();
  return { reset };
}

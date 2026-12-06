// Stock experience: product display units and pack sizes, the catalogue rows on the Stock page,
// the owner's "Edit product" sheet and low-stock alerts (toast after a sale, Stock tab badge,
// Home card). app.js owns state and passes its helpers to initStock(); see
// docs/superpowers/specs/2026-12-06-team-feedback-design.md (decisions 1-3).
//
// The unit table mirrors app/units.py: stock is stored in integer g / ml / unit; the display
// unit only decides labels and how the owner types quantities (kg and L accept decimals).

export const UNITS = {
  kg: {base: 'g', label: 'Kilogram (kg)', suffix: 'per kg', factor: 1000, decimals: 3, short: 'kg'},
  g: {base: 'g', label: 'Gram (g)', suffix: 'per kg', factor: 1, decimals: 0, short: 'g'},
  l: {base: 'ml', label: 'Litre (L)', suffix: 'per litre', factor: 1000, decimals: 3, short: 'L'},
  ml: {base: 'ml', label: 'Millilitre (ml)', suffix: 'per litre', factor: 1, decimals: 0, short: 'ml'},
  pcs: {base: 'unit', label: 'Piece (pcs)', suffix: 'per piece', factor: 1, decimals: 0, short: 'pcs'},
  packet: {base: 'unit', label: 'Packet', suffix: 'per packet', factor: 1, decimals: 0, short: 'packets'},
  box: {base: 'unit', label: 'Box', suffix: 'per box', factor: 1, decimals: 0, short: 'boxes'},
};
const DEFAULT = {g: 'kg', ml: 'l', unit: 'pcs'};
const COUNTED = {pcs: ['pc', 'pcs'], packet: ['packet', 'packets'], box: ['box', 'boxes']};
const HINTS = {
  kg: 'Price per kg. Enter stock in kg, for example 1.5.',
  g: 'Price per kg. Enter stock in grams.',
  l: 'Price per litre. Enter stock in litres, for example 0.5.',
  ml: 'Price per litre. Enter stock in millilitres.',
  pcs: 'Enter stock in pieces.',
  packet: 'Price per packet. Enter stock as a number of packets and add the pack size, for example 100 g.',
  box: 'Price per box. Enter stock as a number of boxes.',
};

const fits = (display, base) => !!UNITS[display] && UNITS[display].base === base;
export const displayOf = product => fits(product?.display_unit, product?.unit) ? product.display_unit : DEFAULT[product?.unit] || 'pcs';
export const priceSuffix = display => (UNITS[display] || UNITS.pcs).suffix;
export const familyOf = base => Object.keys(UNITS).filter(display => UNITS[display].base === base);

function thousandths(quantity) {
  const whole = Math.floor(quantity / 1000), rest = String(quantity % 1000).padStart(3, '0').replace(/0+$/, '');
  return rest ? whole + '.' + rest : String(whole);
}

// Same output as app/units.py quantity_label: "20 packets", "1 box", "1.5 kg", "500 g", "250 ml".
export function quantityLabel(quantity, base, display) {
  const unit = fits(display, base) ? display : DEFAULT[base];
  if (!unit || !Number.isSafeInteger(quantity)) return quantity + (base ? ' ' + base : '');
  if (COUNTED[unit]) return quantity + ' ' + COUNTED[unit][quantity === 1 ? 0 : 1];
  if (unit === 'g' || unit === 'ml') return quantity + ' ' + unit;
  const [small, large] = base === 'g' ? ['g', 'kg'] : ['ml', 'L'];
  if (Math.abs(quantity) < 1000) return quantity + ' ' + small;
  return (quantity < 0 ? '-' + thousandths(-quantity) : thousandths(quantity)) + ' ' + large;
}

export const stockLabel = product => quantityLabel(product.stock, product.unit, displayOf(product));
export const productTitle = product => product.pack_size ? product.name + ' · ' + product.pack_size : product.name;

// "1.5" kg -> 1500 g; whole numbers only for g, ml and counted goods. Throws a readable error.
export function toBase(value, display, label, optional = false) {
  const unit = UNITS[display] || UNITS.pcs, text = String(value ?? '').trim();
  if (!text) {
    if (optional) return 0;
    throw Error(label + ' is required');
  }
  if (!/^\d+(\.\d+)?$/.test(text)) throw Error(label + ' must be 0 or more');
  const [whole, fraction = ''] = text.split('.');
  if (fraction.length > unit.decimals)
    throw Error(unit.decimals ? `${label}: at most ${unit.decimals} decimals` : `${label} must be a whole number`);
  const scaled = Number(whole) * unit.factor + Number((fraction + '000').slice(0, 3)) * (unit.factor / 1000);
  if (!Number.isSafeInteger(scaled)) throw Error(label + ' is too large');
  return scaled;
}

// 1500 g in kg -> "1.5"; used to fill the edit sheet in the unit the owner reads.
export function fromBase(quantity, display) {
  const unit = UNITS[display] || UNITS.pcs;
  return unit.factor === 1000 ? thousandths(quantity) : String(quantity);
}

export function rupeesToPaise(value, label = 'Price') {
  const text = String(value ?? '').trim();
  if (!/^\d+(\.\d{1,2})?$/.test(text)) throw Error(label + ': enter rupees, for example 40 or 40.50');
  const [whole, fraction = ''] = text.split('.');
  const paise = Number(whole) * 100 + Number((fraction + '00').slice(0, 2));
  if (!Number.isSafeInteger(paise) || paise <= 0) throw Error(label + ' must be more than ₹0');
  return paise;
}

// Body for POST /api/products from the Add product sheet.
export function productPayload(form) {
  const display = UNITS[form.get('unit')] ? form.get('unit') : 'pcs';
  return {
    name: String(form.get('name') || '').trim(),
    unit: UNITS[display].base,
    display_unit: display,
    pack_size: String(form.get('pack_size') || '').trim(),
    price: rupeesToPaise(form.get('price')),
    stock: toBase(form.get('stock'), display, 'Opening stock'),
    threshold: toBase(form.get('threshold'), display, 'Low-stock threshold', true),
  };
}

let ctx = null;
const $ = id => document.getElementById(id);
const t = text => (ctx?.tr ? ctx.tr(text) : text);
const products = () => ctx?.getState().products || [];
const isOwner = () => !ctx?.isOwner || ctx.isOwner();
const isLow = product => product.stock <= product.threshold;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function productFor(line) {
  const all = products();
  return all.find(p => p.id === line.product_id) || all.find(p => p.name === line.name && p.unit === line.unit);
}

// A sale line ({name, quantity, unit, product_id?}) in the product's display unit: "2 packets".
export function itemQuantity(line) {
  const product = productFor(line);
  return quantityLabel(line.quantity, line.unit, product ? displayOf(product) : undefined);
}

// A stock quantity for a product ID (reorder events, stock receipts); falls back to the old text.
export function productQuantity(quantity, productId, unit) {
  const product = products().find(p => p.id === productId);
  if (product) return quantityLabel(quantity, product.unit, displayOf(product));
  return unit && unit !== 'paise' ? quantityLabel(quantity, unit) : String(quantity);
}

// Suffix next to the sale / restock quantity box. Entry stays in base units (g, ml, count).
export function entryUnit(product) {
  if (!product) return '';
  if (product.unit !== 'unit') return product.unit;
  return t({pcs: 'Piece', packet: 'Packet', box: 'Box'}[displayOf(product)]);
}

/* ---------- Stock page rows ---------- */

export function productRow(host, product, {onRestock}) {
  const low = isLow(product), display = displayOf(product);
  const item = el('div', 'product-item' + (low ? ' low' : ''));
  const row = el('button', 'record-row product-row');
  row.type = 'button';
  row.setAttribute('aria-label', t('Receive stock for') + ' ' + product.name);
  const avatar = el('span', 'record-avatar' + (low ? ' warning' : ''), product.name.trim().slice(0, 1).toUpperCase());
  const main = el('span', 'record-main');
  const title = el('strong', 'product-name', product.name);
  if (product.pack_size) title.append(el('span', 'pack-size', ' · ' + product.pack_size));
  if (low) title.append(' ', el('span', 'badge badge-low', t('Low')));
  const detail = el('small', 'product-detail');
  detail.append(el('span', 'product-price', ctx.money(product.price) + ' ' + t(priceSuffix(display))),
    el('span', 'product-threshold', t('Alert at') + ' ' + quantityLabel(product.threshold, product.unit, display)));
  main.append(title, detail);
  const end = el('span', 'record-end');
  const hint = el('small', low ? 'warning-text' : '', t(low ? 'Low stock' : 'Receive stock'));
  const arrow = el('span', 'inline-arrow');
  arrow.setAttribute('aria-hidden', 'true');
  hint.append(arrow);
  end.append(el('strong', 'product-stock', stockLabel(product)), hint);
  row.append(avatar, main, end);
  row.onclick = onRestock;
  item.append(row);
  if (isOwner()) {
    const edit = el('button', 'text-btn product-edit', t('Edit'));
    edit.type = 'button';
    edit.setAttribute('aria-label', t('Edit') + ' ' + product.name);
    edit.onclick = () => openEdit(product.id);
    item.append(edit);
  }
  host.append(item);
}

/* ---------- Add product sheet ---------- */

function syncProductSheet() {
  const form = $('product');
  if (!form) return;
  const display = UNITS[form.elements.unit.value] ? form.elements.unit.value : 'pcs', unit = UNITS[display];
  $('productPriceLabel').textContent = t('Price ₹') + ' ' + t(unit.suffix);
  $('productStockLabel').textContent = t('Opening stock') + ' (' + unit.short + ')';
  $('productThresholdLabel').textContent = t('Low-stock threshold') + ' (' + unit.short + ')';
  for (const name of ['stock', 'threshold']) {
    form.elements[name].step = unit.decimals ? 'any' : '1';
    form.elements[name].inputMode = unit.decimals ? 'decimal' : 'numeric';
  }
  $('unitHint').textContent = t(HINTS[display]);
}

/* ---------- Edit product sheet (owner only) ---------- */

let editing = null, editBusy = false;

function editDisplay() {
  const value = $('editProduct').elements.display_unit.value;
  return UNITS[value] ? value : displayOf(editing);
}

function syncEditLabels() {
  const display = editDisplay(), unit = UNITS[display];
  $('editPriceLabel').textContent = t('Price ₹') + ' ' + t(unit.suffix);
  $('editThresholdLabel').textContent = t('Low-stock alert') + ' (' + unit.short + ')';
  $('editProduct').elements.threshold.step = unit.decimals ? 'any' : '1';
  $('editProductStock').textContent = t('In stock') + ': ' + quantityLabel(editing.stock, editing.unit, display) +
    ' · ' + t('change stock with Receive stock');
}

export function openEdit(productId) {
  const product = products().find(p => p.id === productId);
  if (!product || !isOwner() || editBusy) return;
  editing = product;
  const form = $('editProduct'), display = displayOf(product);
  form.elements.display_unit.replaceChildren(...familyOf(product.unit).map(d => new Option(t(UNITS[d].label), d)));
  form.elements.display_unit.value = display;
  form.elements.display_unit.dataset.previous = display;
  form.elements.name.value = product.name;
  form.elements.pack_size.value = product.pack_size || '';
  form.elements.price.value = (product.price / 100).toFixed(2);
  form.elements.threshold.value = fromBase(product.threshold, display);
  $('editProductError').textContent = '';
  $('title-editProduct').textContent = t('Edit') + ' ' + product.name;
  syncEditLabels();
  ctx.openSheet('editProduct');
  form.elements.threshold.focus();
}

function changeEditUnit() {
  const form = $('editProduct'), select = form.elements.display_unit, previous = select.dataset.previous;
  // Keep the same alert level when switching kg <-> g: re-express the typed value in the new unit.
  try {
    form.elements.threshold.value = fromBase(toBase(form.elements.threshold.value, previous, 'Alert', true), select.value);
  } catch { /* leave what the owner typed; saving reports the problem */ }
  select.dataset.previous = select.value;
  syncEditLabels();
}

async function saveEdit(event) {
  event.preventDefault();
  if (!editing || editBusy || !isOwner()) return;
  const form = $('editProduct'), error = $('editProductError'), button = form.querySelector('button[type=submit]');
  const display = editDisplay();
  let changes;
  error.textContent = '';
  try {
    const name = form.elements.name.value.trim();
    if (!name) throw Error(t('Product name is required'));
    changes = {name, price: rupeesToPaise(form.elements.price.value), display_unit: display,
      pack_size: form.elements.pack_size.value.trim(),
      threshold: toBase(form.elements.threshold.value, display, t('Low-stock alert'))};
  } catch (err) {
    error.textContent = err.message;
    return;
  }
  editBusy = true; button.disabled = true; button.setAttribute('aria-busy', 'true');
  const id = editing.id;
  try {
    await ctx.patch('products/' + encodeURIComponent(id), changes);
    editing = null;
    ctx.closeSheet('editProduct');
    ctx.note(t('Product updated.'));
    await ctx.refresh().catch(() => ctx.note(t('Product updated. Refresh to see the change.')));
  } catch (err) {
    error.textContent = err.message;
  } finally {
    editBusy = false; button.disabled = false; button.removeAttribute('aria-busy');
  }
}

/* ---------- Low-stock alerts ---------- */

function lowText(name, remaining, threshold, base, display) {
  return name + ': ' + quantityLabel(remaining, base, display) + ' ' + t('left') + ' — ' + t('alert at') + ' ' +
    quantityLabel(threshold, base, display);
}

let toastHost = null;

// A modal sheet (the receipt opens right after a sale) makes the rest of the page inert, so the
// toasts live inside the topmost open sheet while one is open, and in <body> otherwise. As a
// popover they render above that sheet.
function placeToasts() {
  if (!toastHost) return;
  const open = toastHost.showPopover && toastHost.matches(':popover-open');
  if (!toastHost.children.length) {
    if (open) toastHost.hidePopover();
    return;
  }
  const parent = [...document.querySelectorAll('dialog[open]')].pop() || document.body;
  if (toastHost.parentElement !== parent) parent.append(toastHost);
  if (!toastHost.showPopover) return;
  try {
    if (toastHost.matches(':popover-open')) toastHost.hidePopover();
    toastHost.showPopover();
  } catch { /* popover unsupported: the toasts stay as a fixed block */ }
}

function dropToast(toast) {
  toast.remove();
  placeToasts();
}

// After a recorded sale: one toast per sold product now at or below its low-stock alert.
export function lowStockToasts(sale) {
  if (!toastHost || !sale?.items) return;
  const seen = new Set();
  for (const line of sale.items) {
    if (seen.has(line.product_id) || !(line.remaining <= line.threshold)) continue;
    seen.add(line.product_id);
    const product = productFor(line), display = product ? displayOf(product) : undefined;
    const toast = el('button', 'stock-toast', lowText(product ? productTitle(product) : line.name, line.remaining,
      line.threshold, line.unit, display));
    toast.type = 'button';
    toast.title = t('Dismiss');
    toast.onclick = () => dropToast(toast);
    toastHost.append(toast);
    setTimeout(() => dropToast(toast), 9000);
  }
  placeToasts();
}

function navBadge() {
  const button = document.querySelector('button[data-nav=stock]');
  if (!button) return null;
  let badge = button.querySelector('.nav-badge');
  if (!badge) {
    badge = el('b', 'nav-badge');
    badge.setAttribute('aria-hidden', 'true');
    badge.hidden = true;
    (button.querySelector('span') || button).append(badge);
  }
  return badge;
}

// Stock tab badge and the Home low-stock card; called from app.js render() on every refresh.
export function renderStockAlerts() {
  if (!ctx) return;
  const loaded = ctx.isLoaded(), low = loaded ? products().filter(isLow) : [];
  const badge = navBadge(), button = document.querySelector('button[data-nav=stock]');
  if (badge) {
    badge.textContent = low.length > 99 ? '99+' : String(low.length);
    badge.hidden = !low.length;
    button.setAttribute('aria-label', low.length ? t('Stock') + ', ' + low.length + ' ' + t('low') : t('Stock'));
  }
  const card = $('homeLowStock'), list = $('homeLowStockList');
  if (!card || !list) return;
  card.hidden = !low.length;
  list.replaceChildren();
  const sorted = [...low].sort((a, b) => a.stock / Math.max(a.threshold, 1) - b.stock / Math.max(b.threshold, 1));
  for (const product of sorted.slice(0, 5)) {
    const display = displayOf(product), row = el('div', 'row');
    row.append(el('span', 'row-title', productTitle(product)),
      el('strong', 'row-value', quantityLabel(product.stock, product.unit, display) + ' · ' + t('alert at') + ' ' +
        quantityLabel(product.threshold, product.unit, display)));
    list.append(row);
  }
  if (sorted.length > 5) list.append(el('p', 'muted home-low-more', '+' + (sorted.length - 5) + ' ' + t('more')));
  $('homeLowStockCount').textContent = String(low.length);
}

export function initStock(options) {
  ctx = options;
  const form = $('product');
  form.elements.unit.addEventListener('change', syncProductSheet);
  form.addEventListener('reset', () => setTimeout(syncProductSheet));
  syncProductSheet();
  const edit = $('editProduct');
  edit.elements.display_unit.addEventListener('change', changeEditUnit);
  edit.addEventListener('submit', saveEdit);
  $('sheet-editProduct').addEventListener('cancel', event => { if (editBusy) event.preventDefault(); });
  // "Open Stock" on the Home card also shows only the low products.
  $('homeLowStockLink')?.addEventListener('click', () => document.querySelector('[data-stock-filter=low]')?.click());
  toastHost = el('div', 'stock-toasts');
  toastHost.id = 'stockToasts';
  toastHost.setAttribute('popover', 'manual');
  toastHost.setAttribute('role', 'status');
  toastHost.setAttribute('aria-live', 'polite');
  document.body.append(toastHost);
  // When a sheet closes (the toasts may be inside it), move them back to the page.
  document.addEventListener('close', event => { if (event.target instanceof HTMLDialogElement) setTimeout(placeToasts); }, true);
  window.addEventListener('hisaab-language-change', syncProductSheet);
}

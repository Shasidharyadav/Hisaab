// Credit (udhaar) experience: the customer list, the customer sheet (balance, credit limit,
// ledger, quick actions), "Undo sale" (from Activity and the ledger) and the header sign-out.
// app.js owns state and passes its helpers to initCredit(); its renderCustomers() and
// renderHistory() delegate to renderCreditCustomers() / renderCreditHistory() below.

let ctx = null;
const $ = id => document.getElementById(id);
const PAGE = 100;
let listLimit = PAGE, listKey = '';
let detail = null;      // {customer, token} while the customer sheet shows a customer
let undo = null;        // {saleId, requestId, returnTo} while the undo dialog is open
let undoBusy = false, editBusy = false, deleteBusy = false;
let removal = null;     // {id, name} while the delete-customer dialog is open
let similarConfirmed = null; // folded name the owner chose to add despite a similar existing name

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
}
const t = text => ctx.tr(text);
const money = paise => ctx.money(paise);
const customers = () => ctx.getState().customers || [];
const overLimit = c => c.credit_limit > 0 && c.balance > c.credit_limit;
const limitText = c => c.credit_limit > 0 ? money(c.credit_limit) : t('No limit');
const initials = name => name.trim().split(/\s+/).slice(0, 2).map(n => n[0] || '').join('').toUpperCase() || '?';
const plural = (n, one, many) => n + ' ' + t(n === 1 ? one : many);
// Undo sale and customer edit/delete are owner-only on the server; staff (operators) do not see them.
const isOwner = () => !ctx.isOwner || ctx.isOwner();
const PHONE = /^[0-9+\- ]{0,20}$/;
const squash = text => String(text ?? '').trim().replace(/\s+/g, ' ');

// app.js's api() only POSTs and drops extra error fields; customer edit/delete need PATCH/DELETE
// and the 409 "similar" list. A 401 is handed back to api() so it locks the app as usual.
async function request(method, path, body) {
    const options = {method, headers: {}};
    if (body !== undefined) { options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
    const r = await fetch('/api/' + path, options);
    let data = {};
    try { data = await r.json(); } catch {}
    if (r.status === 401) {
        await ctx.api('session').catch(() => {});
        throw Error(t('Session expired. Sign in again.'));
    }
    if (!r.ok) {
        const error = Error(typeof data.detail === 'string' ? data.detail : t('Request failed.'));
        error.status = r.status; error.data = data;
        throw error;
    }
    return data;
}

function emptyState(host, title, hint) {
    const box = el('div', 'empty');
    box.append(el('span', 'empty-icon', '✦'), el('strong', '', t(title)));
    if (hint) box.append(el('small', '', t(hint)));
    host.append(box);
}

function requestId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    // Plain-HTTP LAN access has no randomUUID; build an RFC 4122 v4 id by hand.
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    const h = [...b].map(x => x.toString(16).padStart(2, '0')).join('');
    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

function when(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return new Intl.DateTimeFormat('en-IN', {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'}).format(d);
}

/* ---------- Credit page: customer list ---------- */

export function renderCreditCustomers() {
    if (!ctx) return;
    const host = $('customers'), all = customers(), loaded = ctx.isLoaded();
    const due = all.filter(c => c.balance > 0);
    $('creditDueCount').textContent = loaded ? plural(due.length, 'customer with dues', 'customers with dues') : '—';
    const query = $('customerSearch').value.toLowerCase().trim();
    const onlyDue = document.querySelector('[data-credit-filter].active')?.dataset.creditFilter === 'due';
    if (listKey !== query + '|' + onlyDue) { listKey = query + '|' + onlyDue; listLimit = PAGE; }
    const rows = all.filter(c => c.name.toLowerCase().includes(query) && (!onlyDue || c.balance > 0))
        .sort((a, b) => b.balance - a.balance || a.name.localeCompare(b.name));
    host.replaceChildren();
    if (!rows.length) {
        if (!loaded) emptyState(host, 'Connect to load customers.');
        else if (!all.length) emptyState(host, 'No customers yet', 'Add a customer to start their credit book.');
        else emptyState(host, 'No customers found', 'Try another name or show all customers.');
    }
    for (const c of rows.slice(0, listLimit)) host.append(customerRow(c));
    const remaining = rows.length - listLimit;
    if (remaining > 0) {
        const more = el('button', 'secondary full', t('Show more') + ' (' + remaining + ')');
        more.type = 'button';
        more.onclick = () => { listLimit += PAGE; renderCreditCustomers(); };
        host.append(more);
    }
    if (detail && $('sheet-customerDetail').open) {
        const fresh = all.find(c => c.id === detail.customer.id);
        if (fresh) { detail.customer = fresh; renderDetailHead(); }
    }
}

function customerRow(c) {
    const over = overLimit(c);
    const row = el('button', 'record-row credit-row' + (over ? ' over' : '') + (c.balance > 0 ? '' : ' settled'));
    row.type = 'button';
    row.setAttribute('aria-label', [t('Open') + ' ' + c.name, c.balance > 0 ? t('owes') + ' ' + money(c.balance) : t('Settled'),
        c.credit_limit > 0 ? t('Limit') + ' ' + money(c.credit_limit) : t('No limit'), over ? t('Over limit') : ''].filter(Boolean).join(', '));
    const avatar = el('span', 'record-avatar' + (over ? ' warning' : ''), initials(c.name));
    const main = el('span', 'record-main');
    const meta = el('small', 'credit-meta');
    meta.append(el('span', '', c.credit_limit > 0 ? t('Limit') + ' ' + money(c.credit_limit) : t('No limit')));
    if (over) meta.append(el('span', 'badge badge-over', t('Over limit')));
    main.append(el('strong', 'credit-name', c.name), meta);
    if (c.credit_limit > 0) {
        const meter = el('span', 'record-meter' + (over ? ' over' : ''));
        const used = Math.min(1, c.balance / c.credit_limit);
        meter.setAttribute('aria-hidden', 'true');
        const bar = el('i'); bar.style.width = (used * 100) + '%';
        meter.append(bar); main.append(meter);
    }
    const end = el('span', 'record-end');
    const hint = el('small', c.balance > 0 ? 'warning-text' : '', t(c.balance > 0 ? 'Due' : 'Settled'));
    const arrow = el('span', 'inline-arrow'); arrow.setAttribute('aria-hidden', 'true'); hint.append(arrow);
    end.append(el('strong', 'credit-balance', money(c.balance)), hint);
    row.append(avatar, main, end);
    row.onclick = () => openCustomer(c.id);
    return row;
}

/* ---------- Customer sheet ---------- */

export function openCustomer(id) {
    const customer = customers().find(c => c.id === id);
    if (!customer) return;
    detail = {customer, token: 0};
    hideEditForm();
    renderDetailHead();
    ctx.openSheet('customerDetail');
    loadLedger();
}

function renderDetailHead() {
    const c = detail.customer, over = overLimit(c);
    $('title-customerDetail').textContent = c.name;
    $('detailBalance').textContent = money(c.balance);
    $('detailBalance').classList.toggle('over', over);
    $('detailLimit').textContent = limitText(c);
    $('detailOver').hidden = !over;
    const phone = $('detailPhone');
    phone.hidden = !c.phone;
    phone.textContent = c.phone || '';
    phone.href = c.phone ? 'tel:' + c.phone.replace(/[\s-]/g, '') : '#';
    if (c.phone) phone.setAttribute('aria-label', t('Call') + ' ' + c.name + ' ' + c.phone);
    $('detailManage').hidden = !isOwner();
    if (!isOwner()) hideEditForm();
    // Only a customer who owes nothing can be deleted (the server enforces the same rule).
    const owes = c.balance !== 0;
    $('deleteCustomer').disabled = owes;
    $('deleteCustomer').setAttribute('aria-label', t('Delete') + ' ' + c.name);
    $('deleteHint').hidden = !owes;
    $('deleteHint').textContent = owes ? t('Collect') + ' ' + money(c.balance) + ' ' + t('before deleting.') : '';
    $('detailStatus').textContent = c.balance > 0 ? (over ? t('Over the credit limit') : t('Owes you')) : t('No dues');
    $('detailRepay').setAttribute('aria-label', t('Record payment from') + ' ' + c.name);
    $('detailSale').setAttribute('aria-label', t('New credit sale for') + ' ' + c.name);
}

async function loadLedger() {
    const host = $('customerLedger'), token = ++detail.token, id = detail.customer.id;
    host.replaceChildren(el('p', 'muted ledger-loading', t('Loading credit history…')));
    host.setAttribute('aria-busy', 'true');
    try {
        const result = await ctx.api('customers/' + encodeURIComponent(id) + '/ledger');
        if (!detail || detail.token !== token || detail.customer.id !== id) return;
        if (result.customer) { detail.customer = {...detail.customer, ...result.customer}; renderDetailHead(); }
        renderLedger(result.entries || []);
    } catch (error) {
        if (!detail || detail.token !== token) return;
        host.replaceChildren();
        const box = el('div', 'draft-error');
        box.setAttribute('role', 'alert');
        box.append(el('span', '', t('Could not load credit history.') + ' ' + error.message + ' '));
        const retry = el('button', 'text-btn', t('Try again'));
        retry.type = 'button'; retry.onclick = loadLedger;
        box.append(retry); host.append(box);
    } finally {
        if (detail?.token === token) host.setAttribute('aria-busy', 'false');
    }
}

const KIND = {
    sale: {icon: '↑', label: e => e.credit > 0 ? 'Credit sale' : 'Cash sale'},
    repayment: {icon: '↓', label: () => 'Payment'},
    void: {icon: '↺', label: () => 'Sale undone'},
};

function renderLedger(entries) {
    const host = $('customerLedger');
    host.replaceChildren();
    $('ledgerCaption').textContent = entries.length ? plural(entries.length, 'entry', 'entries') : '';
    if (!entries.length) { emptyState(host, 'No credit history yet', 'Credit sales and payments for this customer will appear here.'); return; }
    const list = el('ul', 'ledger-entries');
    for (const e of entries) list.append(ledgerEntry(e));
    host.append(list);
}

function ledgerEntry(e) {
    const kind = KIND[e.kind] || KIND.sale;
    const item = el('li', 'ledger-entry kind-' + (KIND[e.kind] ? e.kind : 'sale') + (e.voided ? ' voided' : ''));
    const icon = el('span', 'ledger-icon', kind.icon); icon.setAttribute('aria-hidden', 'true');
    const main = el('div', 'ledger-main');
    const title = el('strong', 'ledger-label', t(kind.label(e)));
    if (e.voided) title.append(' ', el('span', 'badge badge-undone', t('Undone')));
    main.append(title);
    if (e.summary) main.append(el('span', 'ledger-summary', e.summary));
    const stamp = when(e.at);
    if (stamp) { const time = el('time', 'ledger-time', stamp); time.dateTime = e.at; main.append(time); }
    const end = el('div', 'ledger-end');
    const amount = Math.abs(e.kind === 'sale' ? e.total : (e.total || e.credit));
    end.append(el('strong', 'ledger-amount', money(amount)));
    let portion = '';
    if (e.kind === 'sale') portion = e.credit > 0 ? t('On credit') + ' ' + money(e.credit) : t('Paid in cash');
    else if (e.kind === 'repayment') portion = t('Dues') + ' −' + money(Math.abs(e.credit || e.total));
    else if (e.kind === 'void' && e.credit) portion = t('Credit reversed') + ' ' + money(Math.abs(e.credit));
    if (portion) end.append(el('small', 'ledger-credit', portion));
    if (e.kind === 'sale' && e.sale_id && !e.voided && isOwner()) {
        const button = el('button', 'text-btn undo-btn', t('Undo sale'));
        button.type = 'button';
        button.setAttribute('aria-label', t('Undo sale') + ' ' + money(e.total) + (stamp ? ' · ' + stamp : ''));
        button.onclick = () => openUndo({saleId: e.sale_id, customer: detail.customer.name, total: e.total, credit: e.credit,
            detail: [e.summary, stamp].filter(Boolean).join(' · ')}, {returnTo: detail.customer.id});
        end.append(button);
    }
    item.append(icon, main, end);
    return item;
}

/* ---------- Customer sheet: edit details (name, phone, credit limit) ---------- */

function showEditForm() {
    const c = detail.customer;
    $('customerEditForm').hidden = false;
    $('editCustomer').setAttribute('aria-expanded', 'true');
    $('editName').value = c.name;
    $('editPhone').value = c.phone || '';
    $('limitInput').value = c.credit_limit > 0 ? String(c.credit_limit / 100) : '';
    $('editError').textContent = '';
    $('editName').focus();
}

function hideEditForm() {
    $('customerEditForm').hidden = true;
    $('editCustomer').setAttribute('aria-expanded', 'false');
    $('editError').textContent = '';
}

function parseRupees(input) {
    if (input.validity.badInput) return null;
    const raw = input.value.trim();
    if (raw === '') return 0;
    const rupees = Number(raw);
    if (!Number.isFinite(rupees) || rupees < 0) return null;
    const paise = Math.round(rupees * 100);
    return Number.isSafeInteger(paise) ? paise : null;
}

function invalid(message, field) {
    $('editError').textContent = t(message);
    field.focus();
}

async function saveEdit(event) {
    event.preventDefault();
    if (editBusy || !detail || !isOwner()) return;
    const c = detail.customer, button = $('customerEditForm').querySelector('button[type=submit]');
    const nameValue = squash($('editName').value), phone = squash($('editPhone').value), paise = parseRupees($('limitInput'));
    $('editError').textContent = '';
    if (!nameValue || nameValue.length > 120) return invalid('Enter a name (up to 120 characters).', $('editName'));
    if (!PHONE.test(phone) || (phone && !/\d/.test(phone))) return invalid('Phone may use digits, +, spaces and - (up to 20).', $('editPhone'));
    if (paise === null) return invalid('Enter a valid amount in rupees (0 or more), or leave it blank for no limit.', $('limitInput'));
    // Send only what changed, so a limit edit cannot race a rename made elsewhere.
    const changes = {};
    if (nameValue !== c.name) changes.name = nameValue;
    if (phone !== (c.phone || '')) changes.phone = phone;
    if (paise !== c.credit_limit) changes.credit_limit = paise;
    if (!Object.keys(changes).length) { hideEditForm(); $('editCustomer').focus(); return; }
    editBusy = true; button.disabled = true; button.setAttribute('aria-busy', 'true');
    const id = c.id;
    try {
        const updated = await request('PATCH', 'customers/' + encodeURIComponent(id), changes);
        if (detail?.customer.id === id) {
            // The server omits an empty phone; keep the sheet in step with what was saved.
            detail.customer = {...detail.customer, ...updated, phone: updated?.phone || ''};
            renderDetailHead(); hideEditForm(); $('editCustomer').focus();
        }
        const limitOnly = Object.keys(changes).length === 1 && 'credit_limit' in changes;
        ctx.note(!limitOnly ? t('Customer details saved.')
            : paise ? t('Credit limit updated.') : t('Credit limit removed. No limit for this customer.'));
        await ctx.refresh().catch(() => ctx.note(t('Saved. Refresh to see the updated list.')));
    } catch (err) {
        $('editError').textContent = err.message;
    } finally {
        editBusy = false; button.disabled = false; button.removeAttribute('aria-busy');
    }
}

/* ---------- Delete customer (only at ₹0 balance) ---------- */

function openDelete() {
    if (!detail || !isOwner() || detail.customer.balance !== 0 || deleteBusy) return;
    removal = {id: detail.customer.id, name: detail.customer.name};
    $('deleteCustomerName').textContent = removal.name;
    $('deleteCustomerError').textContent = '';
    $('deleteCustomerConfirm').disabled = false;
    ctx.openSheet('deleteCustomer');
    $('deleteCustomerConfirm').focus();
}

async function confirmDelete() {
    if (deleteBusy || !removal) return;
    const current = removal, button = $('deleteCustomerConfirm');
    deleteBusy = true; button.disabled = true; button.setAttribute('aria-busy', 'true');
    $('deleteCustomerError').textContent = '';
    try {
        await request('DELETE', 'customers/' + encodeURIComponent(current.id));
        removal = null;
        if (detail?.customer.id === current.id) detail = null;
        ctx.closeSheet('deleteCustomer');
        ctx.note(current.name + ' ' + t('deleted. Past sales stay in Activity.'));
        await ctx.refresh().catch(() => ctx.note(t('Customer deleted. Refresh to see the updated list.')));
    } catch (err) {
        $('deleteCustomerError').textContent = err.message;
    } finally {
        deleteBusy = false; button.disabled = false; button.removeAttribute('aria-busy');
    }
}

/* ---------- Add customer: "Similar: Ravi Kumar. Add anyway?" ---------- */

const folded = text => squash(text).toLocaleLowerCase();

function hideSimilar() {
    $('similarPrompt').hidden = true;
    $('similarText').textContent = '';
}

// Called by app.js's form('customer', ...) wrapper; returning false keeps the sheet open.
export async function addCustomer(f, form) {
    const body = {name: f.get('name'), credit_limit: Math.round(Number(f.get('limit')) * 100)};
    if (similarConfirmed !== null && similarConfirmed === folded(body.name)) body.confirm_similar = true;
    try {
        await request('POST', 'customers', body);
    } catch (err) {
        const similar = err.data?.similar;
        if (err.status === 409 && Array.isArray(similar) && similar.length) {
            $('similarText').textContent = t('Similar') + ': ' + similar.join(', ') + '. ' + t('Add anyway?');
            $('similarPrompt').hidden = false;
            $('similarAdd').focus();
            return false;
        }
        throw err;
    }
    similarConfirmed = null;
    hideSimilar();
    form.reset();
    ctx.note(t('Customer saved.'));
}

function startPayment() {
    const id = detail.customer.id;
    ctx.openSheet('repay');
    $('repayCustomer').value = id;
    $('repay').elements.amount.focus();
}

function startSale() {
    const id = detail.customer.id;
    ctx.openSheet('sale');
    $('saleCustomer').value = id;
    $('saleCustomer').dispatchEvent(new Event('change', {bubbles: true}));
    $('items').querySelector('select')?.focus();
}

/* ---------- Activity: transactions with "Undo sale" ---------- */

// The backend marks an undone sale with voided_at (plus void_reason/voided_by) on the sale record.
const isVoided = record => !!(record.voided_at || record.voided || record.status === 'voided' || record.sale?.voided);

export function renderCreditHistory() {
    if (!ctx) return;
    const state = ctx.getState(), host = $('history'), query = $('historySearch').value.toLowerCase().trim();
    const names = new Map([...state.products, ...state.customers].map(x => [x.id, x.name]));
    const rows = [
        ...state.sales.map(record => ({sale: record, title: record.sale.customer + ' · ' + record.sale.items.map(i => i.name).join(', ') + ' · Sale', value: money(record.sale.total)})),
        // A deleted customer's movements fall back to the name stored on the record (undo has one).
        ...state.movements.map(x => ({title: (names.get(x.entity_id) || x.customer || 'Record') +' · ' + (x.kind === 'void' ? t('Sale undone') : x.kind),
            value: x.kind === 'repayment' ? money(x.amount) : x.kind === 'void' ? '−' + money(x.amount) : '+' + x.amount})),
    ].filter(r => (r.title + ' ' + r.value + (r.sale && isVoided(r.sale) ? ' undone' : '')).toLowerCase().includes(query));
    host.replaceChildren();
    if (!rows.length) { emptyState(host, ctx.isLoaded() ? 'No matching transactions' : 'Connect to view history.'); return; }
    for (const r of rows) {
        const row = el('div', 'row' + (r.sale ? ' history-sale' : ''));
        const title = el('span', 'row-title', r.title);
        const value = el('strong', 'row-value', r.value);
        if (!r.sale) { row.append(title, value); host.append(row); continue; }
        const voided = isVoided(r.sale);
        row.classList.toggle('voided', voided);
        const end = el('span', 'history-end');
        end.append(value);
        if (voided) end.append(el('span', 'badge badge-undone', t('Undone')));
        else if (r.sale.transaction_id && isOwner()) {
            const s = r.sale.sale, button = el('button', 'text-btn undo-btn', t('Undo sale'));
            button.type = 'button';
            button.setAttribute('aria-label', t('Undo sale') + ' ' + money(s.total) + ' · ' + s.customer);
            button.onclick = () => openUndo({saleId: r.sale.transaction_id, customer: s.customer, total: s.total, credit: s.credit,
                detail: s.items.map(i => i.name + ' · ' + i.quantity + ' ' + i.unit).join(', ')});
            end.append(button);
        }
        row.append(title, end);
        host.append(row);
    }
}

/* ---------- Undo sale dialog ---------- */

function openUndo(sale, {returnTo = null} = {}) {
    if (undoBusy) return;
    undo = {saleId: sale.saleId, requestId: requestId(), returnTo};
    const box = $('undoSaleSummary');
    box.replaceChildren();
    const head = el('div', 'undo-head');
    head.append(el('strong', '', sale.customer || t('Walk-in')), el('strong', 'undo-total', money(sale.total)));
    box.append(head);
    if (sale.detail) box.append(el('p', 'muted', sale.detail));
    if (sale.credit > 0) box.append(el('p', 'undo-credit', money(sale.credit) + ' ' + t('will be removed from their dues.')));
    $('undoReason').value = '';
    $('undoSaleError').textContent = '';
    $('undoSaleConfirm').disabled = false;
    ctx.openSheet('undoSale');
    $('undoReason').focus();
}

// The assistant found a sale to undo (typed or voice request). It never voids anything itself:
// this opens the same dialog, and the owner confirms with a reason. candidate = {sale_id, customer,
// summary, total, credit} with money in paise.
export function openUndoForSale(candidate) {
    if (!ctx || !candidate || typeof candidate.sale_id !== 'string' || !candidate.sale_id || !isOwner()) return false;
    openUndo({saleId: candidate.sale_id, customer: candidate.customer, total: candidate.total,
        credit: candidate.credit || 0, detail: candidate.summary});
    return true;
}

function voidMessage(result) {
    const parts = [t('Sale undone.')];
    if (result.credit_reversed > 0) parts.push(money(result.credit_reversed) + ' ' + t('removed from dues.'));
    const restored = result.restored || [];
    if (restored.length) parts.push(t('Stock returned') + ': ' + restored.map(r => r.name + ' ' + r.quantity + ' ' + r.unit).join(', ') + '.');
    return parts.join(' ');
}

async function confirmUndo(event) {
    event.preventDefault();
    if (undoBusy || !undo) return;
    const reason = $('undoReason').value.trim(), error = $('undoSaleError'), button = $('undoSaleConfirm');
    error.textContent = '';
    if (!reason) { error.textContent = t('Enter a short reason, for example “Wrong customer”.'); $('undoReason').focus(); return; }
    undoBusy = true; button.disabled = true; button.setAttribute('aria-busy', 'true');
    const current = undo;
    try {
        // The same request_id is reused if this dialog retries, so a retry cannot undo twice.
        const result = await ctx.api('sales/' + encodeURIComponent(current.saleId) + '/void', {reason: reason.slice(0, 200), request_id: current.requestId});
        undo = null;
        ctx.closeSheet('undoSale');
        ctx.note(voidMessage(result));
        await ctx.refresh().catch(() => ctx.note(t('Sale undone. Refresh to see updated totals.')));
        if (current.returnTo) openCustomer(current.returnTo);
    } catch (err) {
        error.textContent = err.message;
    } finally {
        undoBusy = false; button.disabled = false; button.removeAttribute('aria-busy');
    }
}

/* ---------- Header sign-out ---------- */

// Mirror the settings sheet's #logout: app.js decides when sign-in is required and shows or
// hides #logout, and owns the sign-out behaviour, so the header button follows it exactly.
function wireHeaderSignOut() {
    const source = $('logout'), button = $('headerLogout'), header = document.querySelector('.app-header');
    const sync = () => { button.hidden = source.hidden; header.classList.toggle('has-signout', !source.hidden); };
    new MutationObserver(sync).observe(source, {attributes: true, attributeFilter: ['hidden']});
    sync();
    button.addEventListener('click', () => source.click());
}

export function initCredit(options) {
    ctx = options;
    $('editCustomer').onclick = () => $('customerEditForm').hidden ? showEditForm() : hideEditForm();
    $('cancelEdit').onclick = () => { hideEditForm(); $('editCustomer').focus(); };
    $('customerEditForm').addEventListener('submit', saveEdit);
    $('deleteCustomer').onclick = openDelete;
    $('deleteCustomerConfirm').onclick = confirmDelete;
    $('sheet-deleteCustomer').addEventListener('cancel', event => { if (deleteBusy) event.preventDefault(); });
    // "Keep customer" / close goes back to that customer; a successful delete clears `removal` first.
    $('sheet-deleteCustomer').addEventListener('close', () => {
        if (!removal || deleteBusy) return;
        const back = removal.id; removal = null;
        openCustomer(back);
    });
    const nameField = $('customer').elements.name;
    nameField.addEventListener('input', () => { similarConfirmed = null; hideSimilar(); });
    $('similarAdd').onclick = () => { similarConfirmed = folded(nameField.value); $('customer').requestSubmit(); };
    $('sheet-customer').addEventListener('close', () => { similarConfirmed = null; hideSimilar(); });
    $('detailRepay').onclick = startPayment;
    $('detailSale').onclick = startSale;
    $('undoSaleForm').addEventListener('submit', confirmUndo);
    $('sheet-undoSale').addEventListener('cancel', event => { if (undoBusy) event.preventDefault(); });
    // "Keep sale" / close from a ledger entry goes back to that customer (success reopens it itself).
    $('sheet-undoSale').addEventListener('close', () => {
        if (!undo || undoBusy) return;
        const back = undo.returnTo; undo = null;
        if (back) openCustomer(back);
    });
    wireHeaderSignOut();
}

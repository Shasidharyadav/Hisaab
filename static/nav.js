// Phone Back button support for the single-page app.
//
// Each tab is a history entry (#home, #stock, ...). The app's first entry is marked as the "root";
// one guard entry is kept above it, so Back on the first page reaches our popstate handler instead
// of closing the tab: Back returns to Home first, then on Home the first Back shows "Press back
// again to exit" and a second Back within EXIT_MS leaves. Back with a sheet or dialog open closes
// it and keeps the current page.
//
// Chrome skips history entries that a page adds before the user has interacted with it, so the
// guard is added at the first tap or key press (or at once if the page already had one).
//
// app.js's navigate(name) calls syncHistory(name) where it used to call history.replaceState, and
// initNav() replaces its hashchange listener, so deep links and typed hashes keep working.

const EXIT_MS = 2000;
let navigate = null, note = null;
let current = null;       // page currently shown
let started = false;      // the first page has been recorded
let traversing = false;   // navigate() runs because of Back/Forward or a typed hash
let guardPending = false; // still on the root entry with no guard above it
let exitArmedAt = 0;

const tag = page => ({hisaab: 1, page});
const entry = page => '#' + page;
const pageOfHash = () => decodeURIComponent(location.hash.slice(1));
const atRoot = () => history.state?.hisaab === 1 && history.state.root === true;

function addGuard() {
    if (!guardPending) return;
    guardPending = false;
    if (atRoot()) history.pushState(tag(current), '', entry(current));
}

// Called by navigate(name) after it has shown `name`.
export function syncHistory(name) {
    const url = entry(name);
    const previous = current;
    current = name;
    if (!started) {
        started = true;
        const state = history.state;
        if (state?.hisaab === 1 && !state.root) {
            history.replaceState({...state, page: name}, '', url); // reload above the root: keep the stack
            return;
        }
        history.replaceState({...tag(name), root: true}, '', url); // first load: this entry is the root
        guardPending = true;
        if (navigator.userActivation?.hasBeenActive) addGuard();
        return;
    }
    if (traversing) {
        // The browser already moved to this entry (Back/Forward or a typed hash): adopt it.
        if (!(history.state?.page === name && location.hash === url)) {
            history.replaceState({...(history.state || {}), ...tag(name)}, '', url);
        }
        return;
    }
    if (previous === name && history.state?.page === name && location.hash === url) return; // same tab again
    guardPending = false; // the new entry sits above the root, so it is the guard
    history.pushState(tag(name), '', url);
}

function openDialog() {
    const open = [...document.querySelectorAll('dialog[open]')];
    return open[open.length - 1] || null;
}

function closeDialog(dialog) {
    // Respect dialogs that refuse to close while busy (their 'cancel' listener prevents it).
    if (dialog.dispatchEvent(new Event('cancel', {cancelable: true})) && dialog.open) dialog.close();
}

function show(name) {
    traversing = true;
    try { navigate(name); } finally { traversing = false; }
}

function stayOn(page) {
    history.pushState(tag(page), '', entry(page));
}

function onPopState(event) {
    const state = event.state;
    const dialog = openDialog();
    if (dialog) {
        // Back closes the sheet; restore an entry for the page we are on so the page stays.
        exitArmedAt = 0;
        closeDialog(dialog);
        stayOn(current);
        return;
    }
    if (state?.hisaab === 1 && state.root) {
        guardPending = false;
        if (current !== state.page) { exitArmedAt = 0; show(state.page); stayOn(current); return; }
        if (current !== 'home') { exitArmedAt = 0; show('home'); stayOn('home'); return; }
        if (exitArmedAt && Date.now() - exitArmedAt < EXIT_MS) {
            exitArmedAt = 0;
            history.back(); // leave the app (nothing happens if the app is the tab's first page)
            return;
        }
        exitArmedAt = Date.now();
        note('Press back again to exit');
        stayOn('home');
        return;
    }
    exitArmedAt = 0;
    show(state?.page || pageOfHash());
}

function onHashChange() {
    // Typed or linked hashes (and the hashchange that follows popstate). Skip when the page shown
    // already matches: popstate handled it, or a sheet was closed and the entry restored.
    const name = pageOfHash();
    if (name !== current) show(name);
}

export function initNav(options) {
    navigate = options.navigate;
    note = options.note;
    window.addEventListener('popstate', onPopState);
    window.addEventListener('hashchange', onHashChange);
    for (const type of ['click', 'keydown']) document.addEventListener(type, addGuard, {capture: true});
}

// Platform admin (production only): the Shop/Admin switch on the sign-in screen and
// the full-screen #page-admin panel. Talks only to /api/admin/* with its own fetch,
// so an admin 401 never locks or changes the shop session handled in app.js.
// All server data is written with textContent (never innerHTML).

const $ = (id) => document.getElementById(id);
const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
export const formatPaise = (paise) => inr.format((Number(paise) || 0) / 100);

export function matchesShop(shop, query) {
  const q = String(query ?? "").trim().toLowerCase();
  if (!q) return true;
  return [shop.name, ...(shop.members || []).map((m) => m.email)].some((v) =>
    String(v ?? "").toLowerCase().includes(q),
  );
}

const STYLE = `
.auth-mode{display:grid;grid-template-columns:1fr 1fr;gap:4px;margin-top:22px;padding:4px;border:1px solid var(--line);border-radius:14px;background:var(--soft)}
.auth-mode button{border-radius:10px;background:transparent;color:var(--ink);font-weight:680}
.auth-mode button[aria-pressed="true"]{background:var(--forest);color:#fff}
body.admin-mode>:not(#page-admin):not(#notice){display:none!important}
.admin-panel{max-width:1040px;margin:0 auto;padding:calc(18px + env(safe-area-inset-top)) 16px calc(36px + env(safe-area-inset-bottom));display:grid;gap:16px;min-width:0}
.admin-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.admin-head>div{min-width:0}
.admin-head h1{font-size:clamp(30px,8vw,44px);outline:none}
.admin-head button,.admin-row button{flex-shrink:0}
.admin-who{margin-top:6px;overflow-wrap:anywhere}
.admin-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,140px),1fr));gap:10px}
.admin-stats article,.admin-card{background:var(--white);border:1px solid var(--line);border-radius:var(--radius);padding:14px;min-width:0}
.admin-stats span{display:block;color:var(--muted);font-size:13px}
.admin-stats strong{display:block;font-size:24px;margin-top:4px;overflow-wrap:anywhere}
.admin-row{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:10px}
.admin-card>h2{margin-bottom:10px}
.admin-card label,.admin-search{display:grid;gap:5px;font-weight:620;min-width:0}
.admin-card form{display:grid;gap:12px}
.admin-password{display:flex;gap:8px;min-width:0;margin-top:-7px}
.admin-password input{flex:1}
.admin-status{margin-top:10px;overflow-wrap:anywhere}
.admin-status.error{color:var(--danger)}
.admin-status.ok{color:var(--forest);font-weight:600}
.admin-shops{list-style:none;margin:6px 0 0;padding:0;display:grid;gap:10px}
.admin-shop{border:1px solid var(--line);border-radius:14px;padding:12px;min-width:0}
.admin-shop h3{font-size:17px;overflow-wrap:anywhere}
.admin-meta{font-size:13px;margin-top:4px}
.admin-members{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:8px}
.admin-members li{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;border-top:1px solid var(--line);padding-top:8px}
.admin-member{flex:1 1 170px;min-width:0}
.admin-member span{display:block;overflow-wrap:anywhere}
.admin-badge{display:inline-block!important;margin-top:3px;font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--soft);color:var(--forest)}
.admin-badge.off{background:#f6e3df;color:var(--danger)}
.admin-member-actions{display:flex;flex-wrap:wrap;gap:8px}
.admin-dialog{width:min(440px,calc(100vw - 24px));max-width:none;box-sizing:border-box;border:1px solid var(--line);border-radius:var(--radius);padding:18px;background:var(--white);color:var(--ink)}
.admin-dialog::backdrop{background:rgba(0,0,0,.35)}
.admin-dialog form{display:grid;gap:12px;margin-top:12px}
.admin-dialog label{font-weight:620}
.admin-actions{display:flex;flex-wrap:wrap;gap:8px}
`;

async function request(path, body) {
  const options =
    body === undefined
      ? { credentials: "same-origin" }
      : { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch("/api/admin/" + path, options);
  let data = {};
  try {
    data = await r.json();
  } catch {}
  if (!r.ok) {
    const message =
      typeof data.detail === "string" ? data.detail : r.status === 422 ? "Check the details and try again." : "Request failed.";
    const error = Error(message);
    error.status = r.status;
    throw error;
  }
  return data;
}

// Show/Hide button for a password input; returns show(bool). Starts hidden.
function passwordToggle(input, toggle) {
  const show = (visible) => {
    input.type = visible ? "text" : "password";
    toggle.textContent = visible ? "Hide" : "Show";
    toggle.setAttribute("aria-pressed", String(visible));
    toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  };
  toggle.onclick = () => show(input.type === "password");
  show(false);
  return show;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function initAdmin({ note }) {
  let enabled = false;
  let mode = "shop";
  let me = null;
  let overview = null;
  let loading = null;

  const subtitle = { shop: "Sign in to your shop.", admin: "Sign in to the admin panel." };
  const submitLabel = { shop: "Sign in", admin: "Sign in as admin" };

  function setMode(next) {
    mode = next;
    for (const b of document.querySelectorAll("[data-auth-mode]"))
      b.setAttribute("aria-pressed", String(b.dataset.authMode === mode));
    $("authSubtitle").textContent = subtitle[mode];
    $("loginForm").querySelector("button").textContent = submitLabel[mode];
    $("authError").textContent = "";
  }
  for (const b of document.querySelectorAll("[data-auth-mode]")) b.onclick = () => setMode(b.dataset.authMode);

  function ended() {
    // Session expired or revoked: return to the sign-in screen in admin mode.
    me = overview = null;
    if ($("adminResetDialog").open) $("adminResetDialog").close();
    document.body.classList.remove("admin-mode");
    $("page-admin").hidden = true;
    $("authGate").hidden = false;
    setMode("admin");
    $("authError").textContent = "Admin session ended. Sign in again.";
  }

  async function call(path, body) {
    try {
      return await request(path, body);
    } catch (e) {
      if (e.status === 401) ended();
      throw e;
    }
  }

  function renderStats() {
    const t = overview?.totals;
    $("adminShopCount").textContent = t ? String(t.shops) : "—";
    $("adminUserCount").textContent = t ? String(t.users) : "—";
    $("adminSalesTotal").textContent = t ? formatPaise(t.sales_total) : "—";
  }

  async function toggleMember(member, disable) {
    const action = disable ? "Disable" : "Enable";
    const consequence = disable
      ? "They will be signed out and cannot sign in until enabled again."
      : "They will be able to sign in to their shop again.";
    if (!confirm(`${action} ${member.email}? ${consequence}`)) return;
    try {
      await call(`users/${encodeURIComponent(member.uid)}/${disable ? "disable" : "enable"}`, {});
      note(`${member.email} ${disable ? "disabled" : "enabled"}.`);
      await load();
    } catch (e) {
      if (e.status !== 401) note(e.message, true);
    }
  }

  function memberRow(member) {
    const li = el("li");
    const off = member.disabled || !member.active;
    const info = el("div", "admin-member");
    info.append(el("span", "", member.email || member.uid));
    info.append(el("span", "admin-badge" + (off ? " off" : ""), `${member.role === "operator" ? "Operator" : "Owner"} · ${off ? "Disabled" : "Active"}`));
    li.append(info);
    if (!me || member.email !== me.email) {
      const actions = el("div", "admin-member-actions");
      const reset = el("button", "secondary", "Reset password");
      reset.type = "button";
      reset.setAttribute("aria-label", `Reset password for ${member.email || member.uid}`);
      reset.onclick = () => openReset(member);
      const button = el("button", "secondary", off ? "Enable" : "Disable");
      button.type = "button";
      button.setAttribute("aria-label", `${off ? "Enable" : "Disable"} ${member.email || member.uid}`);
      button.onclick = async () => {
        button.disabled = true;
        try {
          await toggleMember(member, !off);
        } finally {
          button.disabled = false;
        }
      };
      actions.append(reset, button);
      li.append(actions);
    }
    return li;
  }

  // -- Reset password dialog (the password is only sent to the server, never kept or shown) --
  const resetDialog = $("adminResetDialog");
  const resetField = $("adminResetPassword");
  const resetResult = $("adminResetResult");
  const showResetPassword = passwordToggle(resetField, $("adminResetToggle"));
  let resetTarget = null;
  let resetBusy = false;

  function resetStatus(text, kind = "") {
    resetResult.textContent = text;
    resetResult.className = "admin-status" + (kind ? " " + kind : "");
  }

  function openReset(member) {
    resetTarget = member;
    $("adminResetWho").textContent = `For ${member.email || member.uid}`;
    resetField.value = "";
    showResetPassword(false);
    resetStatus("");
    if (!resetDialog.open) resetDialog.showModal();
    resetField.focus();
  }

  resetDialog.addEventListener("close", () => {
    resetField.value = "";
    showResetPassword(false);
    resetTarget = null;
  });
  $("adminResetCancel").onclick = () => resetDialog.close();
  $("adminResetForm").onsubmit = async (event) => {
    event.preventDefault();
    if (resetBusy || !resetTarget) return;
    const target = resetTarget;
    const password = resetField.value;
    if (password.length < 8 || password.length > 128) {
      resetStatus("Use 8 to 128 characters.", "error");
      resetField.focus();
      return;
    }
    const submit = event.target.querySelector("button[type=submit]");
    resetBusy = submit.disabled = true;
    resetStatus("");
    try {
      await call(`users/${encodeURIComponent(target.uid)}/password`, { password });
      resetField.value = "";
      showResetPassword(false);
      resetStatus(
        `Password reset for ${target.email || target.uid}. They were signed out everywhere; share the new password with them privately.`,
        "ok",
      );
    } catch (e) {
      if (e.status !== 401) resetStatus(e.message, "error");
    } finally {
      resetBusy = submit.disabled = false;
    }
  };

  function shopItem(shop) {
    const li = el("li", "admin-shop");
    li.append(el("h3", "", shop.name));
    const created = shop.created ? new Date(shop.created) : null;
    const since = created && !isNaN(created) ? ` · since ${created.toLocaleDateString("en-IN", { dateStyle: "medium" })}` : "";
    li.append(
      el("p", "admin-meta", `${shop.products} products · ${shop.customers} customers · ${formatPaise(shop.sales_total)} sales${since}`),
    );
    if (shop.members.length) {
      const list = el("ul", "admin-members");
      list.setAttribute("aria-label", `Members of ${shop.name}`);
      list.append(...shop.members.map(memberRow));
      li.append(list);
    } else li.append(el("p", "admin-meta", "No members."));
    return li;
  }

  function renderShops() {
    const all = overview?.shops || [];
    const shops = all.filter((s) => matchesShop(s, $("adminSearch").value));
    $("adminShops").replaceChildren(...shops.map(shopItem));
    $("adminListStatus").textContent = !overview
      ? ""
      : !all.length
        ? "No shops yet. Create the first shop owner below."
        : !shops.length
          ? "No shops match your search."
          : shops.length === all.length
            ? `${all.length} ${all.length === 1 ? "shop" : "shops"}`
            : `${shops.length} of ${all.length} shops`;
    $("adminListStatus").className = "admin-status";
  }

  function load() {
    if (loading) return loading;
    $("adminRefresh").disabled = true;
    loading = (async () => {
      try {
        overview = await call("overview");
        renderStats();
        renderShops();
      } catch (e) {
        if (e.status !== 401) {
          $("adminListStatus").textContent = e.message;
          $("adminListStatus").className = "admin-status error";
        }
      } finally {
        loading = null;
        $("adminRefresh").disabled = false;
      }
    })();
    return loading;
  }

  function open(session) {
    me = session;
    $("authGate").hidden = true;
    $("main").hidden = true;
    document.querySelector(".bottom-nav").hidden = true;
    document.body.classList.add("admin-mode");
    $("page-admin").hidden = false;
    $("adminWho").textContent = `Signed in as ${session.email}`;
    $("adminTitle").focus({ preventScroll: true });
    renderStats();
    return load();
  }

  $("adminSearch").addEventListener("input", renderShops);
  $("adminRefresh").onclick = () => load();
  $("adminSignOut").onclick = async () => {
    try {
      await request("logout", {});
    } catch (e) {
      note(e.message, true);
      return;
    }
    location.reload();
  };

  const showPassword = passwordToggle($("adminOwnerPassword"), $("adminPasswordToggle"));

  $("adminCreateForm").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.target;
    const submit = form.querySelector("button[type=submit]");
    const result = $("adminCreateResult");
    if (submit.disabled) return;
    const f = new FormData(form);
    const email = String(f.get("owner_email")).trim();
    submit.disabled = true;
    result.textContent = "";
    result.className = "admin-status";
    try {
      const shop = await call("shops", {
        shop_name: String(f.get("shop_name")).trim(),
        owner_email: email,
        owner_password: String(f.get("owner_password")),
      });
      form.reset();
      showPassword(false);
      result.textContent = shop.account_created
        ? `Created "${shop.name}" for ${email}. Share the temporary password privately; the owner can sign in now and set up their stock.`
        : `Created "${shop.name}" and attached the existing account ${email}. The owner keeps their current password.`;
      result.className = "admin-status ok";
      await load();
    } catch (e) {
      if (e.status !== 401) {
        result.textContent = e.message;
        result.className = "admin-status error";
      }
    } finally {
      submit.disabled = false;
    }
  };

  return {
    // Production only: shows the Shop/Admin switch on the sign-in screen.
    available(on) {
      enabled = !!on;
      $("authMode").hidden = !enabled;
      if (enabled && !document.getElementById("adminStyle")) {
        const style = el("style");
        style.id = "adminStyle";
        style.textContent = STYLE;
        document.head.append(style);
      }
      if (!enabled) setMode("shop");
    },
    active: () => enabled && mode === "admin",
    async login(email, pass) {
      const session = await request("login", { email, password: pass });
      await open(session);
    },
    // Opens the panel directly when a valid admin session already exists.
    async resume() {
      if (!enabled) return false;
      try {
        await open(await request("session"));
        return true;
      } catch {
        return false;
      }
    },
  };
}

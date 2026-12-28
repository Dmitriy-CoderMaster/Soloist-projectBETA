const csrfValue = document.querySelector('input[name="csrf_token"]')?.value;
if (csrfValue) {
  document.querySelectorAll('form[method="post"]').forEach((form) => {
    if (!form.querySelector('input[name="csrf_token"]')) {
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = "csrf_token";
      input.value = csrfValue;
      form.appendChild(input);
    }
  });
}

document.addEventListener("keydown", (event) => {
  const tag = document.activeElement?.tagName;
  const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.activeElement?.isContentEditable;
  const dialog = document.getElementById("shortcuts-dialog");
  if (event.key === "F1" || (!typing && event.key === "?")) {
    event.preventDefault();
    dialog?.showModal();
    return;
  }
  if (event.key === "Escape" && dialog?.open) { dialog.close(); return; }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    const search = document.querySelector('.searchbar input, input[type="search"], input[name="q"]');
    if (search) { search.focus(); search.select?.(); }
    return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "n" && !typing) {
    event.preventDefault(); window.location.href = "/documents/new/sale"; return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    const form = document.getElementById("doc-form");
    if (form) { event.preventDefault(); form.querySelector('button[value="save"]')?.click(); }
    return;
  }
  if (event.altKey && !event.ctrlKey && !event.metaKey && !typing) {
    const routes = {"1": "/", "2": "/documents", "3": "/goods", "4": "/counterparties"};
    if (routes[event.key]) { event.preventDefault(); window.location.href = routes[event.key]; return; }
  }
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    const form = document.getElementById("doc-form");
    if (!form) return;
    event.preventDefault();
    const post = form.querySelector('button[value="post"]');
    if (post) post.click();
  }
});

document.getElementById("shortcut-help")?.addEventListener("click", () => document.getElementById("shortcuts-dialog")?.showModal());
document.getElementById("shortcut-close")?.addEventListener("click", () => document.getElementById("shortcuts-dialog")?.close());

const addLine = document.getElementById("add-line");
const tpl = document.getElementById("line-tpl");
const tbody = document.querySelector("#lines tbody");

function bindRow(row) {
  const select = row.querySelector('select[name="item_id"]');
    if (select) {
      select.addEventListener("change", () => row.querySelector('input[name="qty"]')?.focus());
    }
}

if (addLine && tpl && tbody) {
  addLine.addEventListener("click", () => {
    const row = tpl.content.firstElementChild.cloneNode(true);
    tbody.appendChild(row);
    bindRow(row);
    row.querySelector("select, input")?.focus();
  });
  tbody.querySelectorAll("tr").forEach(bindRow);
  if (!tbody.querySelector("tr")) addLine.click();
}

function postQuickForm(url, fields) {
  const body = new URLSearchParams();
  const csrf = document.querySelector('input[name="csrf_token"]')?.value;
  if (csrf) body.set("csrf_token", csrf);
  Object.entries(fields).forEach(([key, value]) => body.set(key, value || ""));
  return fetch(url, {method: "POST", headers: {"Content-Type": "application/x-www-form-urlencoded"}, body}).then(async (response) => {
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "error");
    return data;
  });
}

const quickItem = document.getElementById("quick-item");
if (quickItem) {
  quickItem.addEventListener("click", async () => {
    const message = document.getElementById("quick-item-message");
    try {
      const data = await postQuickForm("/api/nomenclature", {
        name_ru: document.querySelector('[name="quick_item_name_ru"]').value,
        sku: document.querySelector('[name="quick_item_sku"]').value,
        unit: document.querySelector('[name="quick_item_unit"]').value,
        price: "0",
      });
      document.querySelectorAll('select[name="item_id"]').forEach((select) => {
        const option = new Option(`${data.name} · ${data.unit}`, data.id, false, false);
        option.dataset.price = data.price;
        select.appendChild(option);
      });
      const last = document.querySelector('#lines tbody tr:last-child select[name="item_id"]');
      if (last) { last.value = String(data.id); last.dispatchEvent(new Event("change")); }
      message.textContent = `✓ ${data.name}`;
    } catch (error) { message.textContent = "Не удалось добавить товар"; }
  });
}

const quickArticle = document.getElementById("quick-article");
if (quickArticle) {
  quickArticle.addEventListener("click", async () => {
    const message = document.getElementById("quick-article-message");
    try {
      const data = await postQuickForm("/api/cash-flow-articles", {
        name_ru: document.querySelector('[name="quick_article_name_ru"]').value,
        name_uz: document.querySelector('[name="quick_article_name_uz"]').value,
        name_uz_cyrl: document.querySelector('[name="quick_article_name_uz_cyrl"]').value,
        code: document.querySelector('[name="quick_article_code"]').value,
        account_code: document.querySelector('[name="quick_article_account"]').value,
      });
      const select = document.querySelector('select[name="article_id"]');
      const option = new Option(`${data.code} · ${data.name}`, data.id, true, true);
      select.appendChild(option);
      message.textContent = `✓ ${data.name}`;
    } catch (error) { message.textContent = "Не удалось добавить статью"; }
  });
}

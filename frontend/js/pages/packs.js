/* 咖啡烘焙曲线台 · 出厂封袋 */
(function () {
  const api = "/api/packs";
  const title = "出厂封袋";
  function esc(v) { return String(v == null ? "" : v); }
  function renderRows(el, rows) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const head = ["id", "pack_no", "batch_no", "status", "revert_blocked", "revert_reason", "note", "操作"];
    el.innerHTML = "<table><thead><tr>" + head.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" +
        head.slice(0, -1).map(k => `<td>${esc(r[k])}</td>`).join("") +
        `<td><button type="button" data-issue="${esc(r.id)}">签发详情</button> ` +
        `<button type="button" data-revert="${esc(r.id)}" ${r.revert_blocked ? "disabled" : ""}>回改草稿</button></td>` +
      "</tr>").join("") + "</tbody></table>";
    el.querySelectorAll("[data-issue]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const d = await CF.get(api + "/" + btn.dataset.issue + "/issue");
          document.getElementById("issue-box").textContent = JSON.stringify(d, null, 2);
        } catch (e) { CF.flash(e, true); }
      };
    });
    el.querySelectorAll("[data-revert]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await CF.post(api + "/" + btn.dataset.revert + "/status", { status: "草稿" });
          CF.flash("已回改草稿", false);
          await refresh();
        } catch (e) { CF.flash(e, true); }
      };
    });
  }
  async function refresh() {
    const rows = await CF.get(api);
    renderRows(document.getElementById("data-table"), rows.items || []);
    const sum = await CF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  function bind() {
    CF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => CF.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CF.post(api, body);
        CF.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CF.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await CF.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        CF.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { CF.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await CF.boot(title); await refresh(); }
      catch (e) { CF.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

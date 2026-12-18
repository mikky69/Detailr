import { $, $$, state, api, setCode, saveProject, closeModals, openModal, buildForm, toast } from "./common.js";
import { mountLogo, setupMobile } from "./common.js";
import * as detailing from "./detailing.js";
import * as analysis from "./analysis.js";
import * as design from "./design.js";
import * as beme from "./beme.js";

const PROJECT_FIELDS = [
  { k: "firm", label: "Firm name", type: "text" }, { k: "firm_address", label: "Firm address / phone", type: "text" },
  { k: "project", label: "Project", type: "text" }, { k: "client", label: "Client", type: "text" },
  { k: "job_no", label: "Job No.", type: "text" }, { k: "drawn_by", label: "Drawn / designed by", type: "text" },
  { k: "checked_by", label: "Checked by", type: "text" }, { k: "approved_by", label: "Approved by", type: "text" },
  { k: "date", label: "Date", type: "text" }, { k: "accent", label: "Title block colour", type: "text" },
];

async function boot() {
  try {
    state.meta = await api("/api/meta");
  } catch (e) {
    toast("Cannot reach the Detailr server: " + e.message, true);
    return;
  }
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => {
    $$("#tabs button").forEach((x) => x.classList.toggle("active", x === b));
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + b.dataset.view));
    window.dispatchEvent(new Event("resize"));
    location.hash = b.dataset.view;
  }));
  $$("#codeswitch button").forEach((b) => {
    b.classList.toggle("active", b.dataset.code === state.code);
    b.addEventListener("click", () => {
      $$("#codeswitch button").forEach((x) => x.classList.toggle("active", x === b));
      setCode(b.dataset.code);
      toast(b.dataset.code === "BS" ? "Using British Standards (BS 8110 / 5950 / 5268 / 8666)" : "Using Eurocodes + UK National Annex");
    });
  });
  $("#btn-project").addEventListener("click", () => {
    buildForm($("#project-form"), PROJECT_FIELDS, state.project, (v) => { Object.assign(state.project, v); saveProject(); });
    renderLogo();
    openModal("#modal-project");
  });
  $$("[data-close]").forEach((b) => b.addEventListener("click", closeModals));
  $$(".modal-bg").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m) closeModals(); }));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModals(); });
  setupMobile();
  detailing.init(); analysis.init(); design.init(); beme.init();
  const h = location.hash.slice(1);
  if (h) { const b = $(`#tabs button[data-view="${h}"]`); if (b) b.click(); }
}
boot();


// ---------------------------------------------------------------- company logo (shared widget in common.js)
function renderLogo() { mountLogo($("#project-logo")); }

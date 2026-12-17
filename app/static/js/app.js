import { $, $$, state, api, setCode, saveProject, closeModals, openModal, buildForm, toast } from "./common.js";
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
  detailing.init(); analysis.init(); design.init(); beme.init();
  const h = location.hash.slice(1);
  if (h) { const b = $(`#tabs button[data-view="${h}"]`); if (b) b.click(); }
}
boot();


// ---------------------------------------------------------------- company logo (title blocks + reports)
function renderLogo() {
  const host = $("#project-logo");
  const L = state.project.logo;
  host.innerHTML = `<div class="section-title">Company logo <span class="small muted">PNG or JPG – shown in every title block and report header</span></div>
    <div style="display:flex;gap:10px;align-items:center">
      <div class="logo-box">${L ? `<img src="${L}" alt="logo">` : '<span class="muted small">No logo</span>'}</div>
      <label class="btn small">Upload logo<input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" id="logo-file" hidden></label>
      ${L ? '<button class="btn small" id="logo-del">Remove</button>' : ""}
    </div>`;
  $("#logo-file").addEventListener("change", async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try { state.project.logo = await shrinkImage(f); saveProject(); renderLogo(); toast("Logo added – it will appear in your title blocks"); }
    catch (err) { toast("Could not read that image: " + err.message, true); }
  });
  const del = $("#logo-del");
  if (del) del.addEventListener("click", () => { state.project.logo = ""; saveProject(); renderLogo(); });
}

// keep uploads small: max 800×300 px, PNG (keeps transparency)
function shrinkImage(file) {
  return new Promise((res, rej) => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 800 / img.width, 300 / img.height);
      const cv = document.createElement("canvas");
      cv.width = Math.max(1, Math.round(img.width * k)); cv.height = Math.max(1, Math.round(img.height * k));
      cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
      URL.revokeObjectURL(img.src);
      res(cv.toDataURL("image/png"));
    };
    img.onerror = () => rej(new Error("unsupported image"));
    img.src = URL.createObjectURL(file);
  });
}

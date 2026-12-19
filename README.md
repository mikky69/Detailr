# Detailr

Structural detailing, analysis, member design and BEME in one web app – British Standards **and** Eurocodes.

| Module | What it does |
|---|---|
| **Detailing** | Reads any DXF (ProtaStructure, AutoCAD, Revit exports), restyles it to the chosen standard (line weights by layer role, ISO 3098 text heights, monochrome print), **redraws bars with BS 8666 / EN 1992 Tab. 8.1N bend radii**, auto-scales onto A0–A4 with a BS EN ISO 5457/7200 frame, title block, revision table, general notes, scale bar and overall dimensions. Reads bar marks (`4Y16-01-200`), flags conflicts, infers shape codes and builds an editable **BS 8666 bar bending schedule** (PDF + Excel). |
| **Analysis** | Linear-elastic 2D and 3D frame / truss analysis (direct stiffness, 6 DOF, end releases). Draw members with the mouse, edit tables, use templates (portal frame, Pratt/Howe/Warren/Fink trusses, multi-storey frames, continuous beams, 3D buildings) or **import line work from a DXF** (2D elevation or 3D wireframe). BS or EC load combinations, BMD/SFD/AFD, deflected shape, reactions, 3D view – then **every member is code-checked automatically** (steel, RC, timber) and coloured by utilisation. PDF report. |
| **Member design** | Steel UB/UC/PFC/SHS/CHS/angles (BS 5950-1 / EN 1993-1-1 incl. LTB & interaction), purlins (cold-formed Z/C and BS empirical), truss members, bolted connections, fin plates, fillet welds, base plates, roofing sheets; RC beams, slabs, columns (biaxial, slender), pad & strip footings, foundation-type advisor (BS 8110 / EN 1992); timber joists & posts (BS 5268 / EN 1995); composite & non-composite floor beams (BS 5950-3.1 / EN 1994). Section sketches, step-by-step calcs, **calculation sheet PDF**. |
| **BEME** | Upload the architectural floor plan DXF: walls (ext/int + thickness), doors, windows, rooms and columns are measured automatically (or enter dimensions). Produces bills (Preliminaries, Substructure, Frame, Upper floors, Roof, Blockwork, Doors & windows, Finishes, Services), general summary with contingency & VAT, and a **schedule of materials** (cement bags, sand/granite & trips, blocks, rebar tonnage & lengths, sheets, timber, paint…). Rate build-up from an editable price list. PDF + Excel with live formulas. |

## File formats
* **DXF** – read directly.
* **DWG** – converted to DXF *in the user's browser* with LibreDWG compiled to WebAssembly (`app/static/vendor/libredwg`, GPL-3.0). Works for most AutoCAD versions; if a file fails, save it as DXF or an older DWG version.
* **PDF** – vector PDFs (plotted from CAD) are rebuilt as true-size line work using the drawing scale, read automatically from "1:50"-style text or entered by the user; choose the page for multi-page sets. Scanned PDFs (images) can't be measured. PDFs carry no blocks, so door/window counts in BEME are entered in the Take-off panel.

## Drawing sets (multi-page PDFs)
**BEME** reads the whole set at once. Every page is classified (cover, notes, floor plan, roof plan, elevation, foundation / column / beam / slab / stair details, bar-bending schedule). Covers and notes are skipped. Walls, roof and finishes are measured from the floor plan only (the sheet border and title block are ignored). Reinforcement comes from bar-bending-schedule tables first, then from bar labels on the detail sheets, multiplied by "(8 NO.)" and "B.W.". A bar that is already in a schedule, or the same bar shown on two sheets, is counted once, and each merge is listed. Member schedules such as `PAD FOOTING F1 1200 x 1200 x 450 (8 NO.)` and `COLUMN C1 230 x 230 (8 NO.)` give concrete, formwork and excavation. Everything stays editable: tick pages in or out, change a page type, fix a length or count, and the BEME updates.

**Detailing** runs an engineering review on every sheet.
* **Auto-fixes:** removes duplicate and zero-length line work, separates overlapping labels and redraws bars with the code bend radii.
* **Checks:** bar sizes, a mark used for two diameters or spacings, link spacing (beams 0.75d; columns 12Ø for BS or 20Ø/400 for EC), link Ø ≥ main Ø/4, tight spacing, bars over 12 m stock length, cover notes, hand-overwritten dimension text, unlabelled bars and gaps in the mark numbering.
* **On the PDF:** problems get numbered revision clouds, and a comments sheet lists each one with its clause. Tick "Export every page" to clean up a whole PDF set in one go, with one combined bar schedule.

## Editing
Analysis canvas: **Undo / Redo / Delete** buttons, `Ctrl+Z`, `Ctrl+Y` (or `Ctrl+Shift+Z`), `Delete`/`Backspace` removes the selected node or member, `Esc` clears the selection. BBS rows have a ✕ delete button.

## Run

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
# open http://127.0.0.1:8000
```
### Deploy on Vercel
The repo is ready for Vercel's zero-configuration FastAPI support (entrypoint `app/main.py`, Python 3.12 from `.python-version`, 300 s function timeout in `vercel.json` (the Hobby maximum)).

1. Push this folder to GitHub (e.g. `mikky69/Detailr`).
2. On vercel.com → **Add New… → Project** → import the repo → **Deploy** (no build command or settings needed).
   Or from a terminal: `npm i -g vercel && vercel` (then `vercel --prod`).

The server is stateless: the browser gzips each DXF and sends it with every request, so it works across serverless instances. Limits on Vercel: about **4 MB per compressed drawing** (a 20–40 MB DXF usually fits) and 300 s per request (a 12-page structural set takes about 20 s). Purge big drawings or run locally for anything larger.

Docker: `docker build -t detailr . && docker run -p 8000:8000 detailr`. Works fully offline (three.js is vendored).

Samples: `python samples/make_samples.py` regenerates `samples/*.dxf` (beam detail, bungalow plan, 3D frame). Tests: `pytest tests` (includes closed-form checks of the FEM and Blue-Book section properties).

## Layout
```
detailr/            core library (usable without the web app)
  standards.py      code families, partial factors, grades, drawing standards
  dxf_engine.py     DXF → primitives, bar marks, shape codes, bend-radius fillets
  sheet.py, titleblock.py   PDF sheet composer
  sections/steel.py UB/UC/PFC/EA/SHS/CHS/purlins – properties computed from geometry
  analysis/         frame.py (FEM), templates, dxf_import, design_link
  design/           steel, rc, timber, composite
  beme/             takeoff (DXF plan measurement), bills (BEME + materials)
  reports/          calc sheets, analysis report, BEME PDF, Excel
app/                FastAPI server + static web UI
```

## Licences
Detailr bundles LibreDWG-web (GPL-3.0) for DWG conversion, three.js (MIT), Liberation Sans (SIL OFL) and uses pdfminer.six (MIT). Because the GPL-3.0 component is distributed with the web app, publishing Detailr's source under a GPL-3.0-compatible licence is the safe choice.

## Important
* Default BEME prices are indicative for Nigeria (Dec 2026). Cement, 12 mm rebar and 0.55 mm long-span sheets follow published market guides; **all other prices are placeholders – enter your own quotations**.
* Design checks implement the main clauses of each code with stated simplifications (see the clause references on every check). Results must be reviewed by a competent, registered engineer before issue.
* Section properties are computed from nominal dimensions (agree with the Blue Book to ~1–2 %).


## Re-laying out exported detail drawings (ProtaStructure, Orion, Tekla…)

Exported DWG/DXF detail drawings usually hold every view in one model space: the beam elevation at true
size, the cross-sections drawn *enlarged* beside it, and the program's own frame and title block, all plotted
at one scale, so the sections come out tiny. With **Re-lay out at standard scales** ticked (Detailing tab, on by
default for DWG/DXF), Detailr:

1. removes the exported frame(s) and title block (the project and drawing title are carried into ours),
2. splits the drawing into views (elevations, sections, details, notes, schedules),
3. finds each view's true size from its own dimension figures (an enlarged section is recognised),
4. re-plots each view at a standard scale (sections 1:10/1:20, elevations 1:25/1:50, plans 1:100…),
5. sets text to ISO 3098 heights (2.5 mm text, 5 mm titles), and puts a title and "SCALE 1:x" under every view,
6. packs the views onto the smallest sheet that fits (or the sheet you choose).

PDF exports are left as they are (with review clouds stamped on). ProtaStructure PDFs draw dimension text
as lines, so true sizes can't be read from them; export DWG from Prota for re-layout.

## Company logo
Project & title block → **Upload logo** (PNG/JPG). It appears in every drawing title block, calculation sheet and BEME header.

## Member design: type what you want
Type a request such as *"230x450 cantilever beam, 3 m projection, 12 kN/m dead, 5 kN/m imposed, C20/25, Y16 top"* and press
**Design it**. Detailr fills in the form, designs the member and lists what it understood and what it assumed.
The parser is rule-based and works offline. RC beams, columns, slabs and footings show a **3D reinforcement view**:
drag to rotate, scroll to zoom, a section-cut slider and a concrete on/off toggle.

## Phones and tablets
On a screen under ~820 px wide each tab shows one panel at a time (e.g. Setup · Drawing · Review), the main
tabs move to a bottom bar, drawings pan with one finger and zoom with two, and inputs are touch-sized.
Generated PDFs are always saved to the device; on phones an **Open PDF** button opens them in the phone's viewer.

## DXF output (for AutoCAD, BricsCAD, ProtaStructure)
* **Detailing → Download DXF for CAD**: the approval sheet as DXF – every view at its standard scale, section
  marks, link hooks, title block, review clouds and the bar bending schedule – on standard layers
  (S-CONC, S-REBR, S-REBR-LINK, S-DIMS, S-TEXT, S-GRID, S-ANNO-SECT, S-ANNO-TTLV, S-ANNO-SCHD, S-SHEET-TTLB).
  1 drawing unit = 1 mm on the sheet; several sheets sit side by side. Use *Save As DWG* in CAD if you need a .dwg.
* **Member design → Detail drawing (PDF) / DXF for CAD** (RC beams incl. cantilevers, columns, slabs, pad and strip
  footings): elevation or plan, sections, BS 8666 call-ups with bar marks, dimensions, notes and the schedule.

## If the Vercel link won't open in Nigeria – host a second copy on Render
Several Nigerian ISPs (MTN, Airtel, Glo at different times) intermittently block or mis-route traffic to
`*.vercel.app`. The app is fine – it is the route. Render serves through Cloudflare, which those networks reach.

1. Upload this repository to GitHub as usual (it contains `render.yaml` and a `Dockerfile`).
2. Go to https://render.com → sign in with GitHub → **New → Blueprint** → choose the `Detailr` repo → **Apply**.
3. Wait for the first build (5–10 min). Your site is at `https://detailr.onrender.com` (or a similar name Render shows).
4. Every later GitHub upload redeploys it automatically – Vercel and Render both stay up to date.

Free Render services sleep after 15 minutes without visitors; the first visit after that takes ~1 minute to wake.
On Render there is no 4.5 MB upload limit (Detailr allows 60 MB there).

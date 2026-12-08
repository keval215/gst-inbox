---
version: 1
slug: "app-templates-base-html"
primary_target: "app/templates/base.html"
related_targets: ["app/templates/inbox.html","app/templates/invoice.html"]
---

# Surface: inbox and invoice screens (app/templates)

Mode: operate. Audience: CA firm accounts staff on office desktops and laptops, clearing many invoices per client; partner approves.
Task: pick a client, upload invoices, scan the inbox, open an invoice and compare the document with its fields.
Constraints: Jinja server-rendered, plain CSS, no JavaScript required, Indian number grouping, IST times.

## Direction contract

THESIS: Status is a dated rubber-stamp impression, the way a CA office's inward register marks paper. Refuses the category default of coloured SaaS pills on a white dashboard.
OWN-WORLD: Ink-blue (#1c2333) client rail; cool office-paper ground (#f3f4f1) with white sheets ruled by hairlines; stamp inks: violet received, red query, green approved, each used only for its status. Workhorse system sans, tabular numerals, Consolas for GSTINs and invoice numbers; four type sizes, rank by weight, case and rule.
STORY: Staff see at once which client they are in and which invoices need a human; open one, see the document beside its fields, and know what to check.
FIRST VIEWPORT: Left rail lists clients with invoice counts and the current one marked; work area shows client name and GSTIN, status counts as tabs, an upload strip, then the inbox table with a stamp column first and amounts right-aligned. The primary action is "Upload and extract" in the upload strip.
FORM: candidate 5 of 7 (inward-register rubber stamps), seed:cda5eba2fb0ad0a1. Signature move: dated stamp impressions in the status column and on the invoice header. Raises: four-size scale (timetable), one ink per status (transit), fixed registration of document and fields (botanical), tabular numerals at density (datamatics).
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

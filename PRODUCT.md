# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Accounts staff at Indian CA firms (article assistants and accountants) who clear hundreds of
purchase invoices per client each month; a CA partner checks and approves. They work at office
desktops and laptops (1366px and wider), often for hours at a stretch, and switch between clients.

## Product Purpose
A multi-client inbox for purchase invoices: staff upload PDFs, scans and phone photos, the app
extracts GST fields, checks them against GST rules, routes doubtful invoices to a review queue,
and exports approved ones to CSV and Tally XML. Success is invoices moving from upload to an
approved ledger export with every error caught before return filing, and far less retyping.

## Positioning
Asks a human only about the doubtful invoices: each failed GST rule is explained in plain words
next to the document, so staff fix the exception instead of re-checking every field.

## Operating Context
Small CA office, server-rendered web app run locally (Docker or Python). Inputs are text PDFs,
scans and phone photos. Outputs go into Tally and the monthly purchase register. Data from many
clients sits in one install, so client separation must always be visible.

## Capabilities and Constraints
- Server-rendered Jinja templates with plain CSS; must work without JavaScript.
- Money shown in Indian grouping (12,34,567.80); dates in Indian formats; times in IST.
- Out of scope: GST portal filing, sales invoices, e-invoicing IRN.
- Planned (not yet built): validation rules, review queue with editing, exports, logins, dashboard.

## Brand Commitments
Name: "GST Invoice Inbox". No logo or brand colours exist.

## Evidence on Hand
150 synthetic invoices in `samples/` (invented companies and GSTINs). No real client data,
testimonials or customer names exist and none may be invented.

## Product Principles
- Exceptions first: show what needs a human, not everything.
- Every flag says which rule failed, the numbers involved, and what to check.
- The document is always beside the fields it was read from.
- Clients never blur: the current client is always unmistakable.

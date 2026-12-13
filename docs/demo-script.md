# Demo video script (about 7 minutes)

The video must be 5 to 8 minutes. This script is timed for about 7 and uses only the demo data.

## Before recording

Start from a clean copy so the screens match the script. In a terminal, in the project folder:

```
python install.py --no-demo
.venv\Scripts\python -m app.cli seed-demo --count 140
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

The last ten samples (S141 to S150) are left out on purpose, so they can be uploaded live. Use a browser
window about 1440 wide, zoom 100%, and close other tabs. Record with Windows Game Bar (Win+G) or OBS;
speak slowly and say what you click.

Have these files ready to pick from `samples\invoices\kaveri-hardware-mart-pvt-ltd\`:
`S141.pdf` (clean), `S146.jpg` (a photo with a wrong grand total), `S150.pdf` (wrong tax type).

## Script

| Time | Screen | Say and do |
|---|---|---|
| 0:00 | Login page | "This is GST Invoice Inbox for CA firms: staff upload purchase invoices, it reads them, checks GST rules, and sends doubtful ones to a person before export to Tally." |
| 0:30 | Sign in as `asha` / `Asha@demo1` | "Asha works on two clients, and sees only those two." Point at the left column. Sign out. Sign in as `admin` / `Admin@demo1`: "The administrator sees all three." |
| 1:00 | Kaveri Hardware inbox | "Each invoice has a status stamp. Query means a check failed; Checked means every check passed." Click the Query tab, then point at the short reason under a supplier. |
| 1:30 | Upload | Choose `S141.pdf`, `S146.jpg`, `S150.pdf` together, click Upload. "A text PDF is read directly; the photo goes through OCR on the CPU. No LLM, no cost. A paid reader, Sarvam, is only a fallback for documents the local reader doubts." |
| 2:15 | Open the S146 invoice | "Original on the left, fields on the right." Read the failed check: the message says taxable value plus taxes should be ₹77,777.00 but the invoice shows another total, with a plain explanation under it. |
| 2:45 | Fix it | Type 77777.00 in Grand total, click Save and check again. "Every change re-runs all 25 checks." Show it moves to Checked. Scroll to History: "Old value, new value, who, when." |
| 3:30 | Approve | Click Approve. Then open the S150 invoice (wrong tax type: the supplier is in Tamil Nadu, the place of supply is Karnataka, but CGST and SGST were charged). Click Reject and type "wrong tax type, ask supplier to reissue". "Rejected invoices drop out of duplicate checks and exports." |
| 4:00 | Duplicates | In the Query tab open the Brahmaputra Tea Exports invoice BTE/26-27/0284, marked Duplicate invoice. "Same supplier and invoice number in the same financial year; rejected ones are ignored." |
| 4:20 | Exports | Click Purchase register: "Approved invoices by month with GST totals." Click Invoices CSV, then Tally XML, open the XML in the browser or Notepad: "One purchase voucher per invoice, ledgers included, each voucher balances." Say plainly: "I could not test the import in real Tally." |
| 5:10 | Dashboard | "Counts by status for every client, unreadable documents, the checks that fail most, and how many invoices the free local reader handled." |
| 5:35 | Users and Audit log (admin) | "The administrator adds people and chooses their clients. The audit log records uploads, edits with old and new values, approvals, exports and logins." |
| 6:00 | `docs/accuracy-report.md` | "On 150 synthetic invoices: 2085 of 2086 fields read correctly, 63 of 63 planted errors found, no clean invoice flagged. These are synthetic, so real invoices will need more review." |
| 6:30 | Terminal: `pytest` | Show "205 passed". "Every GST rule has a test, and so do logins and per-client isolation." |
| 6:50 | README top | "One command installs it: `python install.py`. Known limits are listed in the README: Docker is untested, Tally import is untested, data is synthetic." End. |

## If something goes wrong

- A page shows "Sign in" again: the session expired (12 hours); sign in again.
- Upload says "already uploaded": that file was loaded by `seed-demo`; use S141, S146 and S150.
- OCR is slow on the first photo: the model loads once; cut the pause when editing.

# S4b owner-review drafts (2026-12-23)

**Status: DRAFTS FOR OWNER REVIEW ONLY — NOT LEGAL-TEXT APPROVAL.**

- No file was written to `docs/legal/`; no content record exists; all five pages remain **404/unlinked** and the publication hold is unchanged.
- This note is prepared under the owner direction of 2026-12-23 ("prepare owner-review drafts … This instruction is not legal-text approval"). It invents no legal term: every `[OWNER INPUT REQUIRED: …]` slot must be filled and dated-approved by the owner before a page can publish.
- Facts used are only D02 / CL-01 closed terms already accepted for S4b (spec §5.2): Free/self-host $0, MIT; Starter $5/month flat; top-up credit never expires; inference at cost with zero token markup; no percentage-of-inference fee; processor fees disclosed and passed through separately; Paystack at checkout for Nigeria, converting at checkout. No margin figure, no Team/Enterprise price, no included-credit number (residual R-02 unset).
- Wording to avoid (the S4b copy test rejects it): `%` in a fee context, "expiring", "expires in", "monthly credit", "markup"/"margin", any currency other than USD in Pricing, any number in a template, any unapproved subprocessor name.

When the owner approves, the record format is `docs/legal/<page>.txt` with header `page`, `version`, `status: approved`, `approved_by: owner`, `approved_on`, `approvals_ref`, blank line, body.

---

## 1. Terms of service — draft v0

> **Service.** SabiRoute provides an AI routing and governance gateway: it authenticates requests, applies policy and budgets, chooses among configured AI model providers, and returns responses. The gateway is software you run or that is operated for your organisation on the terms below.
>
> **Prices.** Prices are listed in US dollars. The Free / self-host tier is $0 under the MIT licence. The Starter plan is $5 per month, flat. Credit top-ups never expire. Inference is passed through at cost with zero token markup; there is no percentage-of-inference fee. Payment processor fees are disclosed separately from the amounts above and are passed through separately.
>
> **Payment.** Checkout in Nigeria is handled by Paystack, converting at checkout. [OWNER INPUT REQUIRED: confirm provider wording for any other payment processor and for any other region before publication.]
>
> **Account and acceptable use.** [OWNER INPUT REQUIRED: account responsibilities, acceptable-use terms, suspension/termination wording.]
>
> **Refunds and chargebacks.** See the Refund and chargeback policy. Refunds and chargebacks are handled as manual audited adjustments only.
>
> **Liability and warranty.** [OWNER INPUT REQUIRED: warranty disclaimer and limitation of liability wording.]
>
> **Changes.** [OWNER INPUT REQUIRED: how terms are updated and how notice is given.]
>
> **Governing law.** [OWNER INPUT REQUIRED: governing law and jurisdiction — not stated anywhere in accepted sources.]
>
> **Contact.** [OWNER INPUT REQUIRED: legal contact name, role, email and postal address.]

## 2. Refund and chargeback policy — draft v0

> **Policy.** Refunds and chargebacks are not automatic. They are applied only as manual audited adjustments to your wallet ledger.
>
> **How to request a refund.** [OWNER INPUT REQUIRED: request channel, who may request, information required, response time.]
>
> **What happens to your ledger.** A refund or chargeback is recorded as a new adjustment entry that supersedes the original credit. Existing ledger entries are never edited or deleted.
>
> **Chargebacks.** When a payment processor reports a chargeback, the related credit is reversed by a superseding adjustment and the processor's case reference is recorded. [OWNER INPUT REQUIRED: chargeback procedure and any evidence the customer must provide.]
>
> **Processor fees.** Payment processor fees are separate and are not refunded by the gateway. [OWNER INPUT REQUIRED: confirm fee treatment wording.]
>
> **Contact.** [OWNER INPUT REQUIRED: refund and billing contact.]

## 3. Privacy disclosure — draft v0

> **What we store.** Account data, routing telemetry (which route was chosen and why), and cost provenance for each request. Prompt content is not stored by default; storing prompt content is opt-in only.
>
> **Where data is held.** The default region only. [OWNER INPUT REQUIRED: region wording and data-residency statement, if any.]
>
> **Service providers.** See the Subprocessor list.
>
> **Your choices.** [OWNER INPUT REQUIRED: how a workspace owner requests access, correction or deletion, and the contact channel.]
>
> **Terms.** See the Terms of service.
>
> No certification, regional hosting claim, or unapproved vendor name appears in this draft.

## 4. Subprocessor list — draft v0 (pending owner approval of rows)

| Subprocessor | Purpose | Data category | Status |
|---|---|---|---|
| Paystack | Payment processing | Billing contact and transaction reference; never card data | **owner confirmation needed** |
| [reserved — email provider] | Email delivery (WP-08/S6, not built) | [OWNER INPUT REQUIRED] | **reserved, unnamed until owner approves or states "none at launch"** |

> This page is not published until the owner approves the rows above (P-S4B-01, P-S4B-08).

## 5. Pricing — draft v0

> **Prices are in US dollars.**
>
> **Free / self-host:** $0, MIT licence, unlimited.
> **Starter:** $5 per month, flat.
>
> **Top-ups.** Credit top-ups never expire. There are no expiring credits.
> **Inference.** Inference is passed through at cost with zero token markup. There is no percentage-of-inference fee.
> **Processor fees.** Payment processor fees are disclosed separately and passed through separately.
> **Checkout.** Paystack at checkout (Nigeria, converting at checkout).
>
> [OWNER INPUT REQUIRED: Starter included-credit wording — residual R-02 is unset; do not quote a number until the owner supplies it. No Team or Enterprise rows until priced.]

## 6. Receipt / invoice wording — draft v0 (record only; rendered later by C-WP-06)

> Fields (in order): top-up reference; amount in USD; date; payment status; processor fee as a separate line.
> Wording: "SabiRoute top-up — reference {top_up_reference} — {amount_usd} — {date} — {status}. Processor fee (separate): {processor_fee}."
> No card number, no expiry, no CVV, no email address appears on a receipt.

## 7. Owner-input value register (all unresolved)

| Value | Used by | Status |
|---|---|---|
| Governing law and jurisdiction | Terms | **OPEN — not in any accepted source** |
| Legal contact (name, role, email, postal address) | Terms | **OPEN** |
| Refund / billing contact | Refunds | **OPEN** |
| Refund request procedure and response time | Refunds | **OPEN** |
| Chargeback procedure / evidence | Refunds | **OPEN** |
| Processor-fee treatment wording | Terms, Refunds, Pricing | **OPEN** |
| Provider responsibilities wording (beyond D02 facts) | Terms | **OPEN** |
| Account / acceptable-use / liability / changes wording | Terms | **OPEN** |
| Privacy data-residency statement and rights procedure | Privacy | **OPEN** |
| Email subprocessor name or "none at launch" | Subprocessors | **OPEN** |
| Paystack row approval | Subprocessors | **OPEN** |
| Starter included-credit amount or wording (R-02) | Pricing | **OPEN — unset** |
| Dated approval of each page text + `approvals_ref` | all five pages | **OPEN — publication hold** |

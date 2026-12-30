# Payment Card Review Prompts (PCI DSS: not a requirements reference)

Use when building or reviewing any feature that handles payment card data, processes payments,
or integrates with payment processors (Stripe, PayPal, Square).

## Required before implementing or approving payment work

**Consult the applicable official PCI SSC standard and Self-Assessment Questionnaire** ([PCI SSC document library](https://www.pcisecuritystandards.org/document_library/)), and confirm scope and SAQ eligibility with the acquirer or a Qualified Security Assessor. If the standard was not consulted, report PCI status as **NOT VERIFIED**.

**This file is not a summary of PCI DSS.** It deliberately carries no requirement list, compliance levels or SAQ eligibility table: the official documents could not be retrieved to verify them. Everything under "Review prompts" is unverified as PCI content and non-normative. Never cite it as a PCI requirement, and never report a design as PCI compliant from it.

One published change, from the [PCI SSC blog (30 January 2025)](https://blog.pcisecuritystandards.org/important-updates-announced-for-merchants-validating-to-self-assessment-questionnaire-a): SAQ A dropped Requirements 6.4.3 and 11.6.1 (payment page security) and 12.3.1 in support of 11.6.1, without removing or diminishing the underlying requirements in PCI DSS. Check the current SAQ A for later changes.

---

## Review prompts (house practice, non-normative)

### Card data

- Prefer a hosted payment page or the processor's payment sheet, so card data never reaches your systems.
- Store only processor references (for example `stripe_customer_id`, `stripe_payment_method_id`).
- Never persist or log full card numbers, card verification codes, PINs or track data, not even temporarily. Check request-body logging, error responses and traces on payment endpoints.
- Keep real card numbers out of development and test data.
- Isolate any system that does touch card data, with its own credentials and least-privilege access.

### Webhooks

| Prompt | Why it matters |
|--------|----------------|
| Is the signature verified before processing? | Unverified webhooks can trigger fraudulent payment state changes |
| Is the raw body used for verification? | JSON middleware modifies the body and breaks signature validation |
| Is the handler idempotent? | Providers retry on failure: processing twice can double-charge or double-fulfill |
| Does it acknowledge quickly and process durably? | Slow responses trigger retries |
| Is payment state confirmed with the provider API? | Do not trust the payload alone |

### Audit trail

Does each payment operation (initiated, succeeded, failed, refund, subscription change, payment method added or removed, admin access) record who, what, when (UTC), which resource, outcome and source IP? Mandatory events: `security-review-checklist.md`. Take retention and review periods from the standard.

### Red flags in code review

| Red flag | House severity | What to look for |
|----------|----------------|------------------|
| Logging card numbers | CRITICAL | `log.info(cardNumber)`, `console.log(req.body)` on payment endpoints |
| Storing a card verification code | CRITICAL | Any `cvv`, `cvc`, `security_code` column in payment-related tables |
| Unverified webhooks | CRITICAL | Missing signature verification before processing payment events |
| Non-TLS path for payment data | CRITICAL | Any `http://` transmission path |
| Hardcoded API keys | HIGH | `stripe.api_key = "sk_live_..."` in source code |
| No access control on payment endpoints | HIGH | Missing auth guard on payment routes |
| Test cards accepted in production | HIGH | Live site configured with test keys |
| Card number in error messages | HIGH | Stack traces or error responses containing card numbers |

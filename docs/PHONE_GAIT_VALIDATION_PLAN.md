# Experimental phone-gait capture validation plan

## Current status and boundary

The opt-in web capture is disabled by default (`NEXT_PUBLIC_PHONE_GAIT_CAPTURE=false`). When enabled, it samples iOS/Safari `devicemotion` events after user consent and a permission gesture, builds a CSV locally, and submits only after a separate upload action. `POST /api/gait/phone` requires authentication and explicit consent; it validates and summarizes CSV data without retaining it as an application upload or assessment. It does not invoke the gait classifier or return a probability. Multipart request buffering may be handled by the hosting framework or platform, so deployment operators must check temporary storage and ensure request bodies are not logged. The feature remains experimental and unscored.

The values are descriptive engineering summaries only. They are not validated clinical measures, diagnostic evidence, or suitable for individual health decisions.

## Before any participant use

1. Obtain supervisor and institutional ethics / review approval. Replace the contact placeholders in `PHONE_GAIT_CONSENT_TEMPLATE.md` with approved text.
2. Verify secure-origin deployment, authentication, CORS, API limits, access logging, error monitoring, and retention behavior. Ensure request logging does not record CSV bodies.
3. Check iOS/Safari permission prompts, permission-denied and revoked cases, backgrounding, screen locking, low-power mode, device orientation, and unsupported browsers.
4. Have participants walk only in a safe, supervised environment. Define the phone position and walking protocol in advance; do not make health claims from outputs.
5. Test end-to-end that default builds render no capture control and that enabling the flag requires separate explicit consent and upload action.

## Technical validation

- **Input contract:** UTF-8 CSV with the exact documented timestamp and three-axis headers; finite numeric values, strictly increasing timestamps, 3–120 seconds, at least 50 samples, and bounded size and row count.
- **Synthetic tests:** verify sample count, elapsed time, sample rate, descriptive axis/magnitude/jerk values and rejection of malformed headers, nonnumeric/non-finite data, duplicate or reversed timestamps, too-short captures, and size limits.
- **API tests:** verify authentication, consent, CSV-only uploads, response labels (`experimental=true`, `scored=false`, `probability=null`), and absence of persisted files or model calls.
- **Browser tests:** verify feature-flag default-off behavior and consent gating. On physical supported devices, manually test permission flow and sample acquisition because jsdom cannot emulate device sensors.
- **Data quality pilot:** only after approval, collect a small non-clinical engineering pilot to estimate missing-event rate, sampling jitter, saturation, and between-device variability. Keep pilot data de-identified, access-controlled, and covered by approved retention and deletion procedures.

## Any future research study

Do not connect these summaries to a screening model unless a separately approved protocol defines a representative cohort, sample-size rationale, preregistered outcomes, safe walking protocol, phone-placement controls, device/platform stratification, independent reference labels, and subject-level train/validation/test splits. Evaluate sensor quality and reproducibility first. Report confidence intervals, missingness, subgroup and device performance, and limitations. Any future model requires external validation and ethics review before participant-facing interpretation; this prototype does not provide screening probabilities.

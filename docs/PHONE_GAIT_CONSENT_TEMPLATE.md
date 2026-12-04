# Experimental phone-motion capture consent template

> **Use only after review by the project supervisor and the relevant ethics / institutional review process.**
> This template is not legal advice, ethics approval, or a clinical consent form.

## What this activity is

This optional activity tests a prototype that reads motion sensors in a phone while you walk. It is experimental research software, not a medical device. It does not diagnose Parkinson's disease, assess your health, or produce a screening probability or clinical score. Taking part or declining will not affect access to other portal features or care.

## What happens to the data

If you agree, your browser will ask permission to sample the phone's three-axis acceleration including gravity. The phone keeps those samples in the page temporarily. Nothing is captured until you accept this consent and grant browser permission. After you stop, the page creates a CSV. The CSV is sent to the project API only if you separately choose **Upload CSV for descriptive summary**. The current API returns basic descriptive measurements and does not retain the CSV as an application upload or create an assessment record. The hosting platform may transiently buffer multipart requests while processing; deployment operators must review their temporary-storage and request-logging behavior. The summary is not a clinical interpretation.

Do not include your name or other identifying information in the CSV or filename. Device and browser behavior may affect measurements. Avoid walking in unsafe conditions; stop if uncomfortable.

## Your choice

Participation is voluntary. You can decline, stop recording at any time, or leave without uploading the captured CSV. The prototype currently does not retain a submitted CSV, but the project team should explain any future retention or reuse before enabling it.

## Questions and agreement

Project contact: **[supervisor / researcher name and institutional contact]**

By checking the consent box, I confirm that I have read this information, understand that the feature is experimental and unscored, and agree to capture and submit phone-motion data for the described descriptive analysis.

**Consent version:** phone-gait-v1  
**Date:** [date, if collected separately]  
**Participant signature / confirmation:** [institution-approved process]

Do not deploy this activity with placeholder contact details or without the required institutional review and approved consent wording.

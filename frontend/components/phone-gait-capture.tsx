"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { PhoneGaitResponse } from "@/lib/types";

const CAPTURE_LIMIT_MS = 60_000;
const SAMPLE_INTERVAL_MS = 15;

type CapturedSample = [number, number, number, number];
type PermissionedMotionEvent = typeof DeviceMotionEvent & {
  requestPermission?: () => Promise<PermissionState>;
};

function csvFile(samples: CapturedSample[]) {
  const header = [
    "timestamp_ms",
    "acceleration_including_gravity_x_m_s2",
    "acceleration_including_gravity_y_m_s2",
    "acceleration_including_gravity_z_m_s2",
  ];
  const rows = samples.map((sample) => sample.map((value) => value.toFixed(5)).join(","));
  return new File([[header.join(","), ...rows].join("\n")], "phone-motion.csv", {
    type: "text/csv",
  });
}

export function PhoneGaitCapture() {
  const [consent, setConsent] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [sampleCount, setSampleCount] = useState(0);
  const [capture, setCapture] = useState<File | null>(null);
  const [response, setResponse] = useState<PhoneGaitResponse | null>(null);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const samplesRef = useRef<CapturedSample[]>([]);
  const lastSampleAtRef = useRef(-Infinity);
  const captureStartedAtRef = useRef(0);
  const listenerRef = useRef<((event: DeviceMotionEvent) => void) | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (listenerRef.current) window.removeEventListener("devicemotion", listenerRef.current);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
  }, []);

  function stopCapture() {
    if (listenerRef.current) {
      window.removeEventListener("devicemotion", listenerRef.current);
      listenerRef.current = null;
    }
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setCapturing(false);
    setSampleCount(samplesRef.current.length);
    if (samplesRef.current.length) {
      const duration = (samplesRef.current.at(-1)![0] - samplesRef.current[0][0]) / 1000;
      if (samplesRef.current.length < 50 || duration < 3) {
        setError("Capture at least 3 seconds and 50 sensor samples before uploading. You can try again.");
      } else {
        setCapture(csvFile(samplesRef.current));
      }
    } else {
      setError("No motion samples were received. Check Safari motion settings and try again.");
    }
  }

  async function startCapture() {
    setError("");
    setCapture(null);
    setResponse(null);
    setSampleCount(0);
    samplesRef.current = [];
    lastSampleAtRef.current = -Infinity;
    if (!window.isSecureContext) {
      setError("Phone motion access requires HTTPS (or localhost).");
      return;
    }
    if (!("DeviceMotionEvent" in window)) {
      setError("This browser does not provide phone motion sensors.");
      return;
    }
    try {
      const eventConstructor = window.DeviceMotionEvent as PermissionedMotionEvent;
      if (eventConstructor.requestPermission) {
        const permission = await eventConstructor.requestPermission();
        if (permission !== "granted") {
          setError("Motion permission was not granted. You can still use the standard gait-file upload.");
          return;
        }
      }
      const handler = (event: DeviceMotionEvent) => {
        const now = performance.now();
        if (now - lastSampleAtRef.current < SAMPLE_INTERVAL_MS) return;
        const acceleration = event.accelerationIncludingGravity;
        if (!acceleration || acceleration.x === null || acceleration.y === null || acceleration.z === null) return;
        lastSampleAtRef.current = now;
        samplesRef.current.push([
          now - captureStartedAtRef.current,
          acceleration.x,
          acceleration.y,
          acceleration.z,
        ]);
      };
      captureStartedAtRef.current = performance.now();
      listenerRef.current = handler;
      window.addEventListener("devicemotion", handler);
      setCapturing(true);
      timerRef.current = window.setTimeout(stopCapture, CAPTURE_LIMIT_MS);
    } catch {
      setError("The browser could not request motion permission. Check Safari settings and try again.");
    }
  }

  async function uploadCapture() {
    if (!capture || !consent) return;
    setUploading(true);
    setError("");
    const form = new FormData();
    form.append("consent", "true");
    form.append("file", capture, capture.name);
    try {
      setResponse(await api.uploadPhoneGait(form));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The experimental upload failed.");
    } finally {
      setUploading(false);
    }
  }

  if (process.env.NEXT_PUBLIC_PHONE_GAIT_CAPTURE !== "true") return null;

  return <section className="phone-gait-card" aria-labelledby="phone-gait-title">
    <div className="phone-gait-heading">
      <span className="experimental-tag">Experimental · unscored</span>
      <h2 id="phone-gait-title">Optional phone motion capture</h2>
      <p>For research prototyping only. This records phone acceleration while you hold the phone and walk safely for a short period. It does not assess Parkinson’s or produce a screening score.</p>
    </div>
    <label className="check-row phone-gait-consent">
      <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
      <span>I agree to capture and submit this phone-motion CSV for experimental descriptive analysis. I understand the CSV is processed in memory and not saved.</span>
    </label>
    <div className="button-row">
      <button className="button button-outline" type="button" onClick={() => void startCapture()} disabled={!consent || capturing || uploading}>
        {capturing ? "Capturing…" : "Request permission & start"}
      </button>
      {capturing && <button className="button" type="button" onClick={stopCapture}>Stop capture</button>}
      {capture && <button className="button" type="button" onClick={() => void uploadCapture()} disabled={!consent || uploading}>
        {uploading ? "Processing…" : "Upload CSV for descriptive summary"}
      </button>}
    </div>
    <p className="phone-gait-help">
      Use Safari on HTTPS, keep the phone in the same hand/pocket position throughout, and stop if walking is uncomfortable. iOS asks for motion access after you tap start. A capture must last at least 3 seconds and contain enough samples; no motion data is collected before consent and permission.
    </p>
    {capturing && <p role="status">Sensor capture is active. Samples are held locally until you stop and choose upload.</p>}
    {capture && <p role="status">{sampleCount} samples captured. Uploading is a separate, optional action.</p>}
    {error && <p className="field-error" role="alert">{error}</p>}
    {response && <div className="phone-gait-result" aria-live="polite">
      <strong>Experimental descriptive summary — not scored</strong>
      <p>{response.notice}</p>
      <dl>
        <div><dt>Duration</dt><dd>{response.features.duration_seconds.toFixed(1)} s</dd></div>
        <div><dt>Samples</dt><dd>{response.features.sample_count}</dd></div>
        <div><dt>Median sample rate</dt><dd>{response.features.median_sample_rate_hz.toFixed(1)} Hz</dd></div>
        <div><dt>Acceleration magnitude variability</dt><dd>{response.features.magnitude_std_m_s2.toFixed(3)} m/s²</dd></div>
      </dl>
      <p>No probability or clinical interpretation is available.</p>
    </div>}
  </section>;
}

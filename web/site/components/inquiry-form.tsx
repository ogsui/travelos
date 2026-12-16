"use client";

import { useState, type FormEvent } from "react";

import { track } from "@/lib/analytics";
import { readAttribution } from "@/lib/attribution";

type InquiryFormProps = {
  /** Server-supplied API origin. Null disables the form rather than inventing one. */
  apiBaseUrl: string | null;
};

/**
 * Visitor-initiated public enquiry. Submitting this form does not grant marketing
 * consent and does not send any message by itself: it records an inquiry for a
 * human to review through the existing public endpoint.
 */
export function InquiryForm({ apiBaseUrl }: InquiryFormProps) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [message, setMessage] = useState("");
  const [website, setWebsite] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  if (apiBaseUrl === null) {
    return (
      <p className="config-note">
        The enquiry form is not configured yet. An owner-approved API base URL is required before it
        can accept submissions.
      </p>
    );
  }
  const base = apiBaseUrl;

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (status === "sending") {
      return;
    }
    if (!name.trim() || !message.trim() || (!email.trim() && !phone.trim())) {
      setError("Provide a name, a message and an email or phone number.");
      return;
    }
    setError(null);
    setStatus("sending");

    const payload: Record<string, unknown> = {
      submission_id: crypto.randomUUID(),
      name: name.trim(),
      email: email.trim() || null,
      phone: phone.trim() || null,
      message: message.trim(),
      website,
      ...(readAttribution(window.sessionStorage) ?? {}),
    };

    try {
      const response = await fetch(`${base.replace(/\/+$/, "")}/channels/web-form`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(`submit_failed:${response.status}`);
      }
      setStatus("sent");
      // `track` drops the event unless the visitor accepted analytics.
      track({ name: "inquiry_form_submitted" });
    } catch {
      setStatus("error");
      setError("Enquiry could not be recorded. Please try again or use WhatsApp.");
    }
  }

  if (status === "sent") {
    return (
      <div className="card" role="status">
        <h2>Enquiry received</h2>
        <p>Our team will review it and get back to you. This does not grant marketing consent.</p>
      </div>
    );
  }

  return (
    <form className="inquiry-form" onSubmit={submit}>
      {error !== null && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="field">
        <label htmlFor="inquiry-name">Name</label>
        <input
          autoComplete="name"
          id="inquiry-name"
          maxLength={200}
          onChange={(event) => setName(event.target.value)}
          required
          value={name}
        />
      </div>
      <div className="field">
        <label htmlFor="inquiry-email">Email</label>
        <input
          autoComplete="email"
          id="inquiry-email"
          maxLength={320}
          onChange={(event) => setEmail(event.target.value)}
          type="email"
          value={email}
        />
      </div>
      <div className="field">
        <label htmlFor="inquiry-phone">Phone</label>
        <input
          autoComplete="tel"
          id="inquiry-phone"
          maxLength={40}
          onChange={(event) => setPhone(event.target.value)}
          type="tel"
          value={phone}
        />
      </div>
      <div className="field">
        <label htmlFor="inquiry-message">Message</label>
        <textarea
          id="inquiry-message"
          maxLength={5000}
          onChange={(event) => setMessage(event.target.value)}
          required
          rows={5}
          value={message}
        />
      </div>
      <div hidden>
        <label htmlFor="inquiry-website">Website</label>
        <input
          autoComplete="off"
          id="inquiry-website"
          onChange={(event) => setWebsite(event.target.value)}
          tabIndex={-1}
          value={website}
        />
      </div>
      <p className="muted">
        Submitting an enquiry does not sign you up for marketing. See the{" "}
        <a href="/privacy">privacy notice</a>.
      </p>
      <button className="button" disabled={status === "sending"} type="submit">
        {status === "sending" ? "Sending…" : "Send enquiry"}
      </button>
    </form>
  );
}

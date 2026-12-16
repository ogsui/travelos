import type { Metadata } from "next";

import { InquiryForm } from "@/components/inquiry-form";
import { PLACEHOLDER_NOTE, apiBaseUrl } from "@/lib/site";

export const metadata: Metadata = {
  title: "Enquiry",
  description: "Placeholder public enquiry form for the travel agency site.",
  alternates: { canonical: "/inquiry" },
};

export default function InquiryPage() {
  return (
    <div className="page stack-lg">
      <header className="page-header">
        <p className="eyebrow">Enquiry</p>
        <h1>Tell us about your trip</h1>
        <p className="lede">
          This placeholder form records an enquiry for a human to review. No price is quoted here
          and submitting it does not grant marketing consent.
        </p>
      </header>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <InquiryForm apiBaseUrl={apiBaseUrl()} />
    </div>
  );
}

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Privacy notice",
  description: "Placeholder privacy notice for the travel agency public site.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <div className="page stack-lg">
      <header className="page-header">
        <p className="eyebrow">Privacy</p>
        <h1>Placeholder privacy notice</h1>
        <p className="lede">
          This is placeholder text for the public site. It must be reviewed and replaced by the
          owner and a qualified adviser before launch.
        </p>
      </header>

      <section aria-labelledby="consent-title">
        <h2 id="consent-title">Analytics and consent</h2>
        <p>
          Optional analytics run only after you choose “Accept analytics”. Nothing is tracked before
          that choice, and you can reject analytics and still use the site. Your choice is stored in
          your browser, not on our servers.
        </p>
      </section>

      <section aria-labelledby="form-title">
        <h2 id="form-title">Enquiry form</h2>
        <p>
          When the enquiry form is enabled, it will collect only the details needed to respond to
          your request. Form submission does not by itself grant marketing consent.
        </p>
      </section>

      <section aria-labelledby="contact-title">
        <h2 id="contact-title">Contact</h2>
        <p>
          A real contact address and data-protection details are pending. The owner must supply them
          before launch.
        </p>
      </section>

      <p className="note" role="note">
        Placeholder notice only — not legal advice. The owner must provide approved privacy wording
        and data-retention details.
      </p>
    </div>
  );
}

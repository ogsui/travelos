import type { Metadata } from "next";
import Link from "next/link";

import { PACKAGES, PLACEHOLDER_NOTE } from "@/lib/content";

export const metadata: Metadata = {
  title: "Packages",
  description: "Synthetic placeholder travel packages for the agency public site.",
  alternates: { canonical: "/packages" },
};

export default function PackagesPage() {
  return (
    <div className="page stack-lg">
      <header className="page-header">
        <p className="eyebrow">Packages</p>
        <h1>Placeholder holiday packages</h1>
        <p className="lede">
          Itineraries, inclusions and dates are synthetic placeholders pending owner-approved
          content. No price is shown because a public price must come from a verified quote.
        </p>
      </header>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <ul className="card-grid">
        {PACKAGES.map((item) => (
          <li className="card" key={item.slug}>
            <h2>
              <Link href={`/packages/${item.slug}`}>{item.title}</Link>
            </h2>
            <p className="muted">{item.nights} nights</p>
            <p>{item.summary}</p>
            <p className="muted">{item.priceNote}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

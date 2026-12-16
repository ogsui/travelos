import type { Metadata } from "next";
import Link from "next/link";

import { DESTINATIONS, PLACEHOLDER_NOTE } from "@/lib/content";

export const metadata: Metadata = {
  title: "Destinations",
  description: "Synthetic placeholder destination guides for the travel agency public site.",
  alternates: { canonical: "/destinations" },
};

export default function DestinationsPage() {
  return (
    <div className="page stack-lg">
      <header className="page-header">
        <p className="eyebrow">Destinations</p>
        <h1>Placeholder destination guides</h1>
        <p className="lede">
          Each guide below is synthetic placeholder content pending owner-approved copy.
        </p>
      </header>

      <p className="note" role="note">
        {PLACEHOLDER_NOTE}
      </p>

      <ul className="card-grid">
        {DESTINATIONS.map((destination) => (
          <li className="card" key={destination.slug}>
            <h2>
              <Link href={`/destinations/${destination.slug}`}>{destination.name}</Link>
            </h2>
            <p className="muted">{destination.region}</p>
            <p>{destination.summary}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

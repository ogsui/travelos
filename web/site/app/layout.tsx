import type { Metadata } from "next";
import Link from "next/link";

import "./globals.css";
import { AttributionCapture } from "@/components/attribution-capture";
import { ConsentBanner } from "@/components/consent-banner";
import { SITE_DESCRIPTION, SITE_NAME, siteUrl } from "@/lib/site";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: { default: SITE_NAME, template: `%s | ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  alternates: { canonical: "/" },
  openGraph: {
    title: SITE_NAME,
    description: SITE_DESCRIPTION,
    type: "website",
    url: "/",
  },
  robots: { index: true, follow: true },
};

const NAV = [
  { href: "/", label: "Home" },
  { href: "/destinations", label: "Destinations" },
  { href: "/packages", label: "Packages" },
  { href: "/inquiry", label: "Enquiry" },
  { href: "/privacy", label: "Privacy" },
];

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  // Extensions may inject attributes on <html> before hydration.
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <header className="site-header">
          <div className="site-header-inner">
            <Link className="site-brand" href="/">
              {SITE_NAME}
            </Link>
            <nav aria-label="Main" className="site-nav">
              <ul>
                {NAV.map((item) => (
                  <li key={item.href}>
                    <Link href={item.href}>{item.label}</Link>
                  </li>
                ))}
              </ul>
            </nav>
          </div>
        </header>
        <main id="main">{children}</main>
        <footer className="site-footer">
          <p>
            {SITE_NAME} — placeholder site. Copy, imagery and contact details await owner approval.
          </p>
        </footer>
        <ConsentBanner />
        <AttributionCapture />
      </body>
    </html>
  );
}

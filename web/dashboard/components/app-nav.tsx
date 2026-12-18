"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/approvals", label: "Approvals" },
  { href: "/inbox", label: "Inbox" },
  { href: "/ads", label: "Ads" },
  { href: "/analytics", label: "Analytics" },
];

const CONTROL_ROLES = new Set(["owner", "admin"]);

export function AppNav({ role }: { role: string }) {
  const pathname = usePathname();
  const items = CONTROL_ROLES.has(role)
    ? [...ITEMS, { href: "/controls", label: "Controls" }]
    : ITEMS;

  return (
    <nav aria-label="Main" className="app-nav">
      <ul>
        {items.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <li key={item.href}>
              <Link aria-current={active ? "page" : undefined} href={item.href}>
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

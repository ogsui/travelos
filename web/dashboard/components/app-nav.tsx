"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/approvals", label: "Approvals" },
  { href: "/inbox", label: "Inbox" },
  { href: "/ads", label: "Ads" },
  { href: "/analytics", label: "Analytics" },
  { href: "/shadow", label: "Shadow run" },
  { href: "/pilot", label: "Pilot" },
  { href: "/operations", label: "Operations" },
];

const CONTROL_ROLES = new Set(["owner", "admin"]);
const OPERATOR_ROLES = new Set(["owner", "admin", "agent"]);

export function AppNav({ role }: { role: string }) {
  const pathname = usePathname();
  const visible = ITEMS.filter(
    (item) =>
      (item.href !== "/shadow" && item.href !== "/pilot") || OPERATOR_ROLES.has(role),
  );
  const items = CONTROL_ROLES.has(role)
    ? [...visible, { href: "/controls", label: "Controls" }]
    : visible;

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

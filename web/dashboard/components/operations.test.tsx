import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OperationsScreen } from "@/components/operations";
import type { OperationsData } from "@/lib/operations-state";

function data(overrides: Partial<OperationsData> = {}): OperationsData {
  return {
    bookings: [
      {
        id: "b1",
        quote_id: "q1",
        state: "HELD",
        supplier: "MockAir",
        offer_id: "offer-1",
        traveller_count: 2,
        total_paise: 1_084_000,
        currency: "INR",
        hold_ref: "synthetic-hold-1",
        booking_ref: null,
        ticket_ref: null,
        voucher_ref: null,
        confirmed_by: null,
        confirmed_at: null,
      },
    ],
    invoices: [
      {
        id: "i1",
        booking_id: "b1",
        series: "INV",
        financial_year: "2026-27",
        number: 1,
        kind: "proforma",
        status: "issued",
        total_paise: 1_084_000,
        currency: "INR",
        pdf_ref: null,
        issued_at: "2026-12-20T09:00:00.000Z",
        accountant_id: "a1",
        void_reason: null,
      },
    ],
    bookingsDenied: false,
    invoicesDenied: false,
    ...overrides,
  };
}

describe("OperationsScreen", () => {
  it("shows stored bookings and invoices read-only", () => {
    render(<OperationsScreen data={data()} />);

    expect(screen.getByRole("heading", { name: "Bookings & invoices", level: 1 })).toBeInTheDocument();
    expect(screen.getAllByText("INR 10,840.00").length).toBe(2);
    expect(screen.getByText("MockAir")).toBeInTheDocument();
    expect(screen.getByText("synthetic-hold-1")).toBeInTheDocument();
    expect(screen.getByText("INV/2026-27/1")).toBeInTheDocument();
    expect(screen.getByText(/cannot book, ticket, pay/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows honest empty and role-denied states", () => {
    render(
      <OperationsScreen
        data={data({ bookings: [], invoices: [], bookingsDenied: true, invoicesDenied: false })}
      />,
    );

    expect(screen.getByText("Your role cannot view bookings.")).toBeInTheDocument();
    expect(screen.getByText("No invoice records exist yet.")).toBeInTheDocument();
  });
});

/** Shared read-only operations view types (client-safe). */

export type OperationBooking = {
  id: string;
  quote_id: string;
  state: string;
  supplier: string;
  offer_id: string;
  traveller_count: number;
  total_paise: number;
  currency: string;
  hold_ref: string | null;
  booking_ref: string | null;
  ticket_ref: string | null;
  voucher_ref: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
};

export type OperationInvoice = {
  id: string;
  booking_id: string;
  series: string;
  financial_year: string;
  number: number;
  kind: string;
  status: string;
  total_paise: number;
  currency: string;
  pdf_ref: string | null;
  issued_at: string | null;
  accountant_id: string | null;
  void_reason: string | null;
};

export type OperationsData = {
  bookings: OperationBooking[];
  invoices: OperationInvoice[];
  bookingsDenied: boolean;
  invoicesDenied: boolean;
};

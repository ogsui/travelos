/** Server-side read-only loaders for the operations dashboard. */

import { apiRequest, ApiError } from "@/lib/api";
import type {
  OperationBooking,
  OperationInvoice,
  OperationsData,
} from "@/lib/operations-state";

export async function loadOperations(token: string): Promise<OperationsData> {
  const [bookings, invoices] = await Promise.all([
    apiRequest<OperationBooking[]>("/bookings", { token }).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 403) {
        return null;
      }
      throw error;
    }),
    apiRequest<OperationInvoice[]>("/billing/invoices", { token }).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 403) {
        return null;
      }
      throw error;
    }),
  ]);

  if (bookings === null && invoices === null) {
    throw new ApiError(403, "permission_denied");
  }
  return {
    bookings: bookings ?? [],
    invoices: invoices ?? [],
    bookingsDenied: bookings === null,
    invoicesDenied: invoices === null,
  };
}

export function formatPaise(paise: number, currency: string): string {
  const whole = Math.trunc(paise / 100);
  const fraction = Math.abs(paise % 100);
  const grouped = String(whole).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${currency} ${grouped}.${String(fraction).padStart(2, "0")}`;
}

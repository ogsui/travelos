import { redirect } from "next/navigation";

import { OperationsScreen } from "@/components/operations";
import { ApiError } from "@/lib/api";
import { loadOperations } from "@/lib/operations";
import { getSessionToken } from "@/lib/session";

export const metadata = {
  title: "Operations - TravelOS",
};

export default async function OperationsPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }

  let data;
  try {
    data = await loadOperations(token);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    const denied = error instanceof ApiError && error.status === 403;
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Operations</p>
          <h1>{denied ? "Operations unavailable" : "Operations data unavailable"}</h1>
        </header>
        <section aria-labelledby="operations-error" className="card">
          <h2 id="operations-error">Nothing is shown</h2>
          <p>
            {denied
              ? "Your role cannot view bookings or invoices."
              : "Bookings and invoices could not be loaded. This is not an empty record list."}
          </p>
        </section>
      </div>
    );
  }

  return <OperationsScreen data={data} />;
}

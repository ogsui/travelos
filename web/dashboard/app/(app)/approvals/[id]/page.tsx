import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { decideApprovalAction } from "@/app/actions";
import { ReviewScreen } from "@/components/review";
import { ApiError } from "@/lib/api";
import { loadReview } from "@/lib/review";
import { getSessionToken } from "@/lib/session";

export const metadata = {
  title: "Review · TravelOS",
};

const ID_PATTERN = /^[0-9a-f-]{36}$/i;

export default async function ReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!ID_PATTERN.test(id)) {
    notFound();
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }

  let review;
  try {
    review = await loadReview(token, id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Review</p>
          <h1>Approval unavailable</h1>
        </header>
        <section aria-labelledby="review-error" className="card">
          <h2 id="review-error">Nothing is shown</h2>
          <p>
            The approval could not be loaded, so no decision is offered. This is not an empty
            approval: the API could not be reached or refused the request.
          </p>
          <Link className="button" href="/approvals">
            Back to queue
          </Link>
        </section>
      </div>
    );
  }

  return <ReviewScreen action={decideApprovalAction.bind(null, id)} review={review} />;
}

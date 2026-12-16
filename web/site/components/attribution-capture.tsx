"use client";

import { useEffect } from "react";

import { captureAttribution } from "@/lib/attribution";

/** Captures landing attribution once per session, without rendering anything. */
export function AttributionCapture() {
  useEffect(() => {
    captureAttribution(window.sessionStorage, window.location.search, document.referrer);
  }, []);
  return null;
}

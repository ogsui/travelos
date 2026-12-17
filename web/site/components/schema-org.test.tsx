import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SchemaOrg } from "@/components/schema-org";

describe("SchemaOrg", () => {
  it("emits valid JSON and escapes script-breaking characters", () => {
    const { container } = render(
      <SchemaOrg data={{ "@context": "https://schema.org", headline: "</script><script>" }} />,
    );
    const script = container.querySelector("script");
    expect(script).not.toBeNull();
    expect(script?.textContent).not.toContain("</script>");
    expect(JSON.parse(script?.textContent ?? "{}")).toMatchObject({
      "@context": "https://schema.org",
    });
  });
});

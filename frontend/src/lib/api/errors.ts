/** Turns gateway error bodies (ErrorDetail, HTTPValidationError, ConstraintViolationResponse) into text. */
export function errorDetail(
  body: unknown,
  fallback = "Request failed.",
): string {
  if (typeof body !== "object" || body === null) return fallback;
  const record = body as Record<string, unknown>;
  if (Array.isArray(record.violations) && record.violations.length) {
    return record.violations
      .map((v) => (v as { message?: string }).message ?? "")
      .filter(Boolean)
      .join(" ");
  }
  if (typeof record.detail === "string") return record.detail;
  if (Array.isArray(record.detail)) {
    return record.detail
      .map((d) => {
        const item = d as { loc?: unknown[]; msg?: string };
        const field = item.loc?.slice(1).join(".");
        return field ? `${field}: ${item.msg}` : (item.msg ?? "");
      })
      .join("; ");
  }
  return fallback;
}

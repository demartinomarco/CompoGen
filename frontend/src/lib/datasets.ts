/** Display names of the dataset ids returned by `GET /v1/datasets`. */
const TITLES: Record<string, string> = {
  se2_exams: "SE II exams",
  lissa: "LiSSA",
};

export function datasetTitle(name: string): string {
  return TITLES[name] ?? name;
}

/**
 * Next selection after toggling a single dataset. `null` means "all datasets"
 * (the backend default); an explicit `[]` means "none". Selecting every
 * dataset normalizes back to `null`.
 */
export function toggleDataset(
  value: string[] | null | undefined,
  allNames: string[],
  name: string,
  checked: boolean,
): string[] | null {
  const current = value ?? allNames;
  const next = checked
    ? [...new Set([...current, name])]
    : current.filter((d) => d !== name);
  return next.length === allNames.length ? null : next;
}

/** Display names of the dataset ids returned by `GET /v1/datasets`. */
const TITLES: Record<string, string> = {
  se2_exams: "SE II exams",
  lissa: "LiSSA",
};

export function datasetTitle(name: string): string {
  return TITLES[name] ?? name;
}

// The detailed profile, in cv-gen's JSON shapes. The server checks every change with cv-gen.

export type Item = { id: string; subtitle?: string; text: string; tags?: string[] };

export type CvJob = {
  position: string;
  company: string;
  location: string;
  duration: { start: string; end: string };
  note?: string;
  technologies: string[];
  highlights: Item[];
  bullet_points: Item[];
  [key: string]: unknown;
};

export type SkillGroup = { area: string; items: string[] };

export type Candidate = {
  headline?: string;
  summary?: string;
  availability?: string;
  skills?: SkillGroup[];
  highlights?: Item[];
  headline_variants?: Record<string, string>;
  summary_variants?: Record<string, string>;
  skills_variants?: Record<string, SkillGroup[]>;
  [key: string]: unknown;
};

export type Contact = {
  name?: string;
  email?: string;
  phone?: string;
  address?: string | Record<string, string>;
  links?: { label: string; url: string }[];
};

export type PickedHighlight = { source: "candidate" | "job"; id: string; job_id?: string };
export type PickedJob = {
  id: string;
  bullet_points: string[];
  highlight_bullet_positions?: Record<string, number>;
};
export type Page = {
  number: number;
  section_title?: string;
  highlights?: PickedHighlight[];
  jobs?: PickedJob[];
  education_sections?: string[];
};
export type Selection = { role: string; variant?: string; pages: Page[] };

export type Template = {
  name: string;
  style: string | null;
  compact: boolean;
  selection: Selection;
};

export type CvProfile = {
  exists: boolean;
  contact: Contact;
  candidate: Candidate;
  jobs: { slug: string; hidden: boolean; content: CvJob }[];
  templates: Template[];
  styles: string[];
};

export type TailoredCv = {
  id: number;
  job_id: number;
  run_id: number | null;
  template: string;
  style: string | null;
  compact: boolean;
  selection: Selection;
  ai_note: string | null;
  warnings: string[];
  pdf_made_at: string | null;
  created_at: string;
  status: "queued" | "running" | "succeeded" | "failed";
};

export const EDUCATION_SECTIONS = ["degrees", "certifications", "languages"];

// cv-gen's IDs: lowercase letters, digits, ".", "_" and "-", starting with a letter or digit.
export const slugify = (text: string) =>
  text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .split("-")
    .slice(0, 5)
    .join("-") || "item";

export const uniqueId = (text: string, taken: Iterable<string>) => {
  const used = new Set(taken);
  const base = slugify(text);
  let id = base;
  for (let n = 2; used.has(id); n++) id = `${base}-${n}`;
  return id;
};

export function moved<T>(list: T[], index: number, by: -1 | 1): T[] {
  const target = index + by;
  if (target < 0 || target >= list.length) return list;
  const copy = [...list];
  [copy[index], copy[target]] = [copy[target] as T, copy[index] as T];
  return copy;
}

export const variantNames = (candidate: Candidate) => [
  ...new Set(
    ["headline_variants", "summary_variants", "skills_variants"].flatMap((key) =>
      Object.keys((candidate[key] as Record<string, unknown> | undefined) ?? {}),
    ),
  ),
];

export const commaList = (text: string) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

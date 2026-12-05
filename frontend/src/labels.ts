export const STATUSES: Record<string, string> = {
  new: "New",
  interested: "Interested",
  applied: "Applied",
  screening: "Screening",
  interviewing: "Interviewing",
  offer: "Offer",
  rejected: "Rejected",
  ghosted: "Ghosted",
  withdrawn: "Withdrawn",
  not_proceeding: "Not proceeding",
};

export const EVENTS: Record<string, string> = {
  ...STATUSES,
  found: "Found",
  note: "Note",
  posting_removed: "Posting removed",
  posting_reopened: "Posting reopened",
};

export const PROVIDERS = { claude: "Claude", codex: "ChatGPT (Codex)" };

const LIMITS: Record<number, string> = { 10080: "weekly limit", 43200: "monthly limit" };
export const limitName = (minutes: number | null) => LIMITS[minutes ?? 0] ?? "plan limit";

export const statusOptions = Object.entries(STATUSES).map(([value, label]) => ({ value, label }));

export const formatDate = (value: string | null) =>
  value ? new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" }) : "";

export const formatTime = (value: string | null) =>
  value
    ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
    : "";

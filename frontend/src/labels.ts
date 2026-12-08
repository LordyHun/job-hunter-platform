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
  cv_made: "CV made",
  details_updated: "Details updated",
};

export const NOTIFICATION_KINDS = {
  run_failed: { label: "Run failed", color: "red" },
  plan_limit: { label: "Plan limit", color: "orange" },
  new_jobs: { label: "New jobs", color: "green" },
  follow_up: { label: "Follow-up", color: "blue" },
  cv_picked: { label: "CV picked", color: "teal" },
  job_read: { label: "Job read", color: "green" },
};

export const PROVIDERS = { claude: "Claude", codex: "ChatGPT (Codex)" };

const LIMITS: Record<number, string> = { 10080: "weekly limit", 43200: "monthly limit" };
export const limitName = (minutes: number | null) => LIMITS[minutes ?? 0] ?? "plan limit";

export const statusOptions = Object.entries(STATUSES).map(([value, label]) => ({ value, label }));

// A day without a time, such as a posting's 2026-12-05, is read as midnight UTC. Shown in local
// time, that would be the day before for anyone west of UTC.
const DAY = /^\d{4}-\d{2}-\d{2}$/;

export const formatDate = (value: string | null) =>
  value
    ? new Date(value).toLocaleDateString(undefined, {
        dateStyle: "medium",
        timeZone: DAY.test(value) ? "UTC" : undefined,
      })
    : "";

export const formatTime = (value: string | null) =>
  value
    ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
    : "";

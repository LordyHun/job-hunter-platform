import type { Account, Job } from "./api";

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

const LIMITS: Record<number, string> = {
  300: "5-hour limit",
  10080: "weekly limit",
  43200: "monthly limit",
};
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

const amounts = (low: number, high: number) => {
  const format = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 0 });
  return low === high ? format(low) : `${format(low)}–${format(high)}`;
};

// The middle of the range in euros per year, which pay fit is judged by.
export const payMidpoint = (job: Job) =>
  job.pay_minimum_eur === null || job.pay_maximum_eur === null
    ? null
    : (job.pay_minimum_eur + job.pay_maximum_eur) / 2;

// Such as "52,000–65,000 EUR/year (60,000–75,000 USD/year)".
export function formatPay(job: Job) {
  const { pay_minimum: low, pay_maximum: high, pay_currency: currency, pay_period: period } = job;
  if (low === null || high === null || !currency || !period) return "";
  const published = `${amounts(low, high)} ${currency}/${period}`;
  if (job.pay_minimum_eur === null || job.pay_maximum_eur === null) return published;
  const euros = `${amounts(job.pay_minimum_eur, job.pay_maximum_eur)} EUR/year`;
  return euros === published ? euros : `${euros} (${published})`;
}

// Why the pay fit is what it is, such as "Midpoint 55,000 EUR/year, 8% below your target".
export function explainPayFit(job: Job, account: Account) {
  const middle = payMidpoint(job);
  if (middle === null) return job.pay_minimum === null ? "No published pay" : "";
  const target = account.pay_target ?? account.pay_minimum;
  const minimum = account.pay_minimum ?? account.pay_target;
  const said = `Midpoint ${amounts(middle, middle)} EUR/year`;
  if (target === null || minimum === null)
    return `${said}. Set your pay expectations on the Profile page.`;
  if (middle >= target) return `${said}, at or above your target`;
  const gap = Math.round((100 * (target - middle)) / target);
  return `${said}, ${gap}% below your target${middle < minimum ? " and below your minimum" : ""}`;
}

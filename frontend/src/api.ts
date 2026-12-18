import { notifications } from "@mantine/notifications";
import { MutationCache, QueryClient, useMutation, useQuery } from "@tanstack/react-query";

export type Account = {
  username: string;
  timezone: string;
  preferences: string;
  pay_minimum: number | null; // gross euros per year
  pay_target: number | null;
};

export type Job = {
  id: number;
  company: string;
  company_key: string; // its page is /companies/<company_key>
  title: string;
  url: string | null;
  source: string;
  source_url: string | null;
  remote_rules: string | null;
  // The advertised range as published, and in euros per year.
  pay_minimum: number | null;
  pay_maximum: number | null;
  pay_currency: string | null;
  pay_period: "year" | "month" | "week" | "day" | "hour" | null;
  pay_minimum_eur: number | null;
  pay_maximum_eur: number | null;
  pay_notes: string | null;
  profile_fit: number | null;
  pay_fit: number | null; // from your pay expectations
  posting_status: "open" | "unverified" | "removed";
  failed_checks: number;
  removed_by_user: boolean;
  application_status: string;
  follow_up_on: string | null;
  created_at: string;
  updated_at: string; // when anything about it last changed, by anyone
  company_excluded: boolean;
};

export type JobEvent = {
  id: number;
  type: string;
  actor: string;
  occurred_at: string;
  note: string | null;
  run_id: number | null; // the run that made it
};

// One profile fit given to a job, by an AI or the old tracker.
export type Score = {
  id: number;
  scored_at: string;
  profile_fit: number;
  rationale: string | null;
  source: "scout" | "read" | "import" | "earlier";
  provider: "claude" | "codex" | null;
  model: string | null; // null is the provider's default
  prompt_name: string | null;
  run_id: number | null;
  details: Record<string, string>;
};

export type JobDetail = Job & {
  contract_type: string | null;
  posted_on: string | null;
  profile_fit_rationale: string | null;
  last_checked_at: string | null;
  details: Record<string, string>;
  notes: string;
  events: JobEvent[];
  scores: Score[]; // oldest first
  reading: boolean; // a read run for it is queued or running
  // Links to the careers board the posting is on, and the one its company is watched on.
  posting_board: string | null;
  company_board: string | null;
  posting_text: string | null; // from its feed, board or page, or pasted by you
  posting_pasted_at: string | null; // when you pasted posting_text
};

export type Prompt = {
  id: number;
  name: string;
  body: string;
  feed_keywords: string;
  remote_from: string;
};

export type Schedule = {
  id: number;
  prompt_id: number;
  provider: "claude" | "codex";
  model: string | null;
  cron: string;
  enabled: boolean;
  next_run_at: string | null;
};

export type PlanLimit = {
  used_percent: number;
  window_minutes: number | null;
  resets_at: string | null;
};

// The plan's longest limit, and Claude's five-hour one next to it.
export type PlanUsage = PlanLimit & { short_limit?: PlanLimit };

export type Run = {
  id: number;
  prompt_id: number | null;
  provider: string;
  trigger: string;
  status: "queued" | "running" | "succeeded" | "failed";
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  summary: string | null;
  error: string | null;
  jobs_new: number;
  jobs_updated: number;
  jobs_removed: number;
  usage_before: PlanUsage | null;
  usage_after: PlanUsage | null;
  job_id: number | null; // a read run's job
  company_id: number | null; // a website run's company
};

// A job a run found, removed, reopened or updated.
export type RunChange = {
  job_id: number;
  company: string;
  title: string;
  type: string;
  note: string | null;
};

export type RunDetail = Run & {
  prompt_text: string | null;
  raw_output: string | null;
  changes: RunChange[];
};

// Saved companies, and companies that so far only appear on jobs (saved false, id null).
export type Company = {
  key: string; // as in /companies/<key>, the name without legal forms or spelling
  id: number | null;
  name: string;
  saved: boolean;
  board_kind: string | null;
  board_slug: string | null;
  board_url: string | null;
  excluded: boolean;
  excluded_reason: string | null;
  website: string | null;
  has_logo: boolean;
  rating: number | null; // out of 5, entered by hand
  rating_checked_on: string | null;
  jobs: number;
  open_postings: number;
  applications: number;
};

// The Statistics page: how each watched careers board does, and where jobs come from.
export type Saved = {
  jobs: number;
  open: number; // postings not removed
  applied: number; // any status past New and Interested
  best_fit: number | null;
  median_fit: number | null;
  last_found_at: string | null;
};

export type BoardState = "ok" | "not read yet" | "can't read" | "no roles" | "nothing for you";

export type BoardStats = {
  key: string; // the company's page is /companies/<key>
  company: string;
  board_kind: string;
  board_url: string;
  state: BoardState;
  read_at: string | null; // the last read, by a scout run
  roles: number | null; // listed at the last read
  for_you: number | null; // of those, naming a feed keyword and open to where you live
  error: string | null;
  failed_reads: number; // in a row, up to the last read
  first_read_at: string | null;
  sent: number; // postings sent to the AI
  saved: Saved;
};

export type SourceStats = {
  name: string;
  kind: "boards" | "feed" | "ai" | "you" | "import";
  sent: number | null; // null where nothing is sent to the AI
  sent_since: string | null;
  saved_from_sent: number;
  saved: Saved;
};

export type Statistics = {
  totals: {
    boards: number;
    states: Partial<Record<BoardState, number>>;
    roles: number;
    for_you: number;
    sent: number;
    jobs: number;
    applied: number;
    best_fit: number | null;
    last_read_at: string | null;
  };
  boards: BoardStats[];
  sources: SourceStats[];
};

export type CompanyStats = {
  jobs: number;
  open_postings: number;
  removed_postings: number;
  days_live_median: number | null;
  days_live_known: number;
  open_days_median: number | null;
  applications: number;
  replies: number;
  reply_days_median: number | null;
  waiting: number;
  ghosted: number;
};

export type CompanyJob = {
  id: number;
  company: string;
  title: string;
  posting_status: Job["posting_status"];
  application_status: string;
  profile_fit: number | null;
  created_at: string;
};

export type CompanyDetail = Company & {
  summary: string | null;
  headquarters: string | null;
  size: string | null;
  notes: string;
  review_count: number | null;
  rating_note: string | null;
  website_read_at: string | null;
  reading_website: boolean;
  created_at: string | null;
  stats: CompanyStats;
  job_list: CompanyJob[];
};

export type AppNotification = {
  id: number;
  kind: "run_failed" | "plan_limit" | "new_jobs" | "follow_up" | "cv_picked" | "job_read";
  title: string;
  body: string;
  run_id: number | null;
  job_id: number | null;
  created_at: string;
  read_at: string | null;
};

export type NotificationList = { unread: number; items: AppNotification[] };

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail ?? "Something went wrong";
    // Invalid input comes back as a list, with messages like "Value error, Use five cron fields".
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : detail.map((d: { msg: string }) => d.msg.replace("Value error, ", "")).join(". "),
      response.status,
    );
  }
  return data;
}

// Any successful change refreshes the page's data, and any failed one shows its message.
export const queryClient: QueryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
  mutationCache: new MutationCache({
    onSuccess: () => queryClient.invalidateQueries(),
    onError: (error) => notifications.show({ color: "red", message: error.message }),
  }),
});

export function useApi<T>(path: string, refreshEvery?: (data: T | undefined) => number | false) {
  return useQuery({
    queryKey: [path],
    queryFn: () => request<T>(path),
    refetchInterval: (query) => refreshEvery?.(query.state.data as T | undefined) ?? false,
  });
}

export const isActive = (run: Run) => run.status === "queued" || run.status === "running";
// Runs for one job, which never search.
export const isForOneJob = (run: Run) => run.trigger === "tailor" || run.trigger === "read";

export const useRuns = () =>
  useApi<Run[]>("/runs", (runs) => (runs?.some(isActive) ? 5000 : false));

// Checked every minute, for the unread count on every page.
export const useNotifications = () => useApi<NotificationList>("/notifications", () => 60_000);

export function useSend<T = unknown>() {
  return useMutation({
    mutationFn: ({
      path,
      method = "POST",
      body,
    }: {
      path: string;
      method?: string;
      body?: unknown;
    }) => request<T>(path, method, body),
  });
}

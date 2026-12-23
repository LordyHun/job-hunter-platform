import {
  Anchor,
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from "@mantine/core";
import { useDisclosure, useLocalStorage } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";

import {
  type Account,
  isActive,
  type Job,
  type JobDetail,
  type Run,
  useApi,
  useSend,
} from "../api";
import { formatDate, formatPay, formatTime, payMidpoint, STATUSES, statusOptions } from "../labels";
import { useReadOptions } from "../ReadWithAi";
import { RunScout } from "../RunScout";

const IN_PROGRESS = ["applied", "screening", "interviewing", "offer"];
const toReview = (j: Job) =>
  ["new", "interested"].includes(j.application_status) &&
  j.posting_status !== "removed" &&
  !j.company_excluded;
const inProgress = (j: Job) => IN_PROGRESS.includes(j.application_status);
const VIEWS = {
  "To review": toReview,
  "In progress": inProgress,
  Closed: (j: Job) => !toReview(j) && !inProgress(j),
  All: () => true,
} satisfies Record<string, (job: Job) => boolean>;
type View = keyof typeof VIEWS;

const POSTING_COLORS = {
  live: "green",
  unverified: "yellow",
  "not found once": "orange",
  removed: "red",
  "removed by you": "red",
};

// A second failed check in a row marks the posting as removed. An open posting shows as live,
// so that it isn't read as your application status.
const postingLabel = (job: Job): keyof typeof POSTING_COLORS => {
  if (job.removed_by_user) return "removed by you";
  if (job.failed_checks > 0 && job.posting_status !== "removed") return "not found once";
  return job.posting_status === "open" ? "live" : job.posting_status;
};

type Column = { sortBy?: (job: Job) => string | number | null; highestFirst?: boolean };
const byFit = (job: Job) => job.profile_fit;
const COLUMNS: Record<string, Column> = {
  Profile: { sortBy: byFit, highestFirst: true },
  "Pay fit": { sortBy: (j) => j.pay_fit, highestFirst: true },
  Job: { sortBy: (j) => j.company.toLowerCase() },
  Pay: { sortBy: payMidpoint, highestFirst: true },
  Posting: { sortBy: (j) => Object.keys(POSTING_COLORS).indexOf(postingLabel(j)) },
  Found: { sortBy: (j) => j.created_at, highestFirst: true },
  Updated: { sortBy: (j) => j.updated_at, highestFirst: true },
  "Your status": { sortBy: (j) => Object.keys(STATUSES).indexOf(j.application_status) },
};

function sorted(jobs: Job[], column: string, descending: boolean) {
  const value = COLUMNS[column]?.sortBy ?? byFit;
  return jobs.toSorted((a, b) => {
    const [x, y] = [value(a), value(b)];
    // Equal profile fits go by pay fit, best first.
    if (x === y && value === byFit) return (b.pay_fit ?? -1) - (a.pay_fit ?? -1);
    if (x === y) return 0;
    if (x === null) return 1; // unknown values stay last either way
    if (y === null) return -1;
    return x < y === descending ? 1 : -1;
  });
}

export function Fit({ score, label }: { score: number | null; label: string }) {
  if (score === null) {
    return (
      <Badge variant="outline" color="gray" miw={44} title={`${label} unknown`}>
        ?
      </Badge>
    );
  }
  const color = score >= 85 ? "green" : score >= 70 ? "yellow" : "gray";
  return (
    <Badge color={color} miw={44} title={`${label} ${score}`}>
      {score}
    </Badge>
  );
}

export function Posting({ job }: { job: Job }) {
  const label = postingLabel(job);
  return (
    <Badge variant="light" color={POSTING_COLORS[label]} miw="max-content">
      {label}
    </Badge>
  );
}

export function StatusSelect({ job }: { job: Job }) {
  const send = useSend();
  return (
    <Select
      aria-label={`Application status for ${job.company}`}
      data={statusOptions}
      value={job.application_status}
      allowDeselect={false}
      disabled={send.isPending}
      w={150}
      onChange={(type) => send.mutate({ path: `/jobs/${job.id}/events`, body: { type } })}
    />
  );
}

export function Jobs() {
  const { data: jobs = [] } = useApi<Job[]>("/jobs");
  const { data: account } = useApi<Account>("/account");
  const minimum = account?.pay_minimum ?? null;
  const [hideLowPay, setHideLowPay] = useLocalStorage({
    key: "jobs-hide-low-pay",
    defaultValue: false,
    getInitialValueInEffect: false,
  });
  const [view, setView] = useState<View>("To review");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useLocalStorage({
    key: "jobs-sort",
    defaultValue: { column: "Profile", descending: true },
    getInitialValueInEffect: false,
  });
  const [adding, modal] = useDisclosure();

  // Jobs whose pay isn't published stay in.
  const lowPay = (j: Job) =>
    hideLowPay && minimum !== null && (payMidpoint(j) ?? minimum) < minimum;
  const matching = jobs.filter(
    (j) =>
      VIEWS[view](j) &&
      !lowPay(j) &&
      `${j.company} ${j.title}`.toLowerCase().includes(search.toLowerCase()),
  );
  const shown = sorted(matching, sort.column, sort.descending);

  return (
    <Stack>
      <RunScout />
      <Group>
        <SegmentedControl data={Object.keys(VIEWS) as View[]} value={view} onChange={setView} />
        <TextInput
          aria-label="Search"
          placeholder="Search company or title"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          flex={1}
          miw={180}
        />
        <Button variant="default" onClick={modal.open}>
          Add job
        </Button>
      </Group>
      <Checkbox
        label="Hide pay below my minimum"
        description={
          minimum === null
            ? "Set your minimum pay on the Profile page first"
            : "Jobs without published pay stay in the list"
        }
        checked={hideLowPay && minimum !== null}
        disabled={minimum === null}
        onChange={(e) => setHideLowPay(e.currentTarget.checked)}
      />
      <Table.ScrollContainer minWidth={900}>
        <Table verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              {Object.entries(COLUMNS).map(([column, { sortBy, highestFirst = false }]) => {
                const active = sort.column === column;
                const arrow = !active ? "↕" : sort.descending ? "↓" : "↑";
                const direction = sort.descending ? "descending" : "ascending";
                const descending = active ? !sort.descending : highestFirst;
                return (
                  <Table.Th key={column} aria-sort={active ? direction : undefined}>
                    {sortBy ? (
                      <UnstyledButton
                        fz="inherit"
                        fw="inherit"
                        style={{ whiteSpace: "nowrap" }}
                        onClick={() => setSort({ column, descending })}
                      >
                        {column}{" "}
                        <Text span inherit aria-hidden c={active ? undefined : "dimmed"}>
                          {arrow}
                        </Text>
                      </UnstyledButton>
                    ) : (
                      column
                    )}
                  </Table.Th>
                );
              })}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((job) => (
              <Table.Tr key={job.id}>
                <Table.Td>
                  <Fit score={job.profile_fit} label="Profile fit" />
                </Table.Td>
                <Table.Td>
                  <Fit score={job.pay_fit} label="Pay fit" />
                </Table.Td>
                <Table.Td>
                  <Anchor component={Link} to={`/jobs/${job.id}`}>
                    {job.title}
                  </Anchor>
                  <Text size="sm" c="dimmed">
                    {job.company}
                  </Text>
                </Table.Td>
                <Table.Td maw={240}>
                  <Text size="sm" lineClamp={2}>
                    {formatPay(job)}
                  </Text>
                  {job.pay_notes && (
                    <Text size="xs" c="dimmed" lineClamp={1} title={job.pay_notes}>
                      {job.pay_notes}
                    </Text>
                  )}
                </Table.Td>
                <Table.Td>
                  <Posting job={job} />
                </Table.Td>
                <Table.Td>{formatDate(job.created_at)}</Table.Td>
                <Table.Td title={formatTime(job.updated_at)}>{formatDate(job.updated_at)}</Table.Td>
                <Table.Td>
                  <StatusSelect job={job} />
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Text c="dimmed" size="sm">
        {shown.length} of {jobs.length} jobs
      </Text>
      <Modal opened={adding} onClose={modal.close} title="Add a job">
        <AddJob />
      </Modal>
    </Stack>
  );
}

function AddJob() {
  const send = useSend<JobDetail | Run>();
  const navigate = useNavigate();
  const [link, setLink] = useState("");
  const [text, setText] = useState("");
  const [read, setRead] = useState(true);
  const [runId, setRunId] = useState<number | null>(null);
  const { options, fields } = useReadOptions();
  if (runId !== null) return <Reading runId={runId} />;
  const pasted = text.trim() !== "";
  // A link alone is read for its company and title. Pasted text needs them typed in.
  const fromLink = !!link && read && !pasted;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
        const named = !!(f.company && f.title);
        if (!named && !fromLink) {
          notifications.show({
            color: "red",
            message: pasted
              ? "Enter the company and title"
              : "Enter the company and title, or read them from the link",
          });
          return;
        }
        if (!named) {
          send.mutate(
            { path: "/jobs/from-link", body: { url: link, ...options } },
            { onSuccess: (run) => setRunId(run.id) },
          );
          return;
        }
        const body = {
          company: f.company,
          title: f.title,
          url: link || null,
          posting_text: pasted ? text : null,
          read: (link || pasted) && read ? options : null,
        };
        send.mutate(
          { path: "/jobs", body },
          { onSuccess: (added) => navigate(`/jobs/${added.id}`) },
        );
      }}
    >
      <Stack>
        <TextInput
          name="url"
          label="Link"
          type="url"
          placeholder="https://"
          value={link}
          onChange={(e) => setLink(e.currentTarget.value)}
          data-autofocus
        />
        <Textarea
          label="Posting text"
          description="Paste it when the posting's page can't be read, such as on LinkedIn. The AI then reads it instead of the link."
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          autosize
          minRows={2}
          maxRows={8}
        />
        <Checkbox
          label="Read the posting and score it with AI"
          description={
            pasted
              ? "Enter the company and title below."
              : "Company and title are read from the link when you leave them empty."
          }
          checked={read}
          onChange={(e) => setRead(e.currentTarget.checked)}
          disabled={!link && !pasted}
        />
        {(link || pasted) && read && fields}
        <TextInput name="company" label="Company" required={!fromLink} />
        <TextInput name="title" label="Job title" required={!fromLink} />
        <Button type="submit" loading={send.isPending}>
          Add
        </Button>
      </Stack>
    </form>
  );
}

// Waits for a job added from a link alone, then opens it.
function Reading({ runId }: { runId: number }) {
  const navigate = useNavigate();
  const { data: run } = useApi<Run>(`/runs/${runId}`, (r) => (r && isActive(r) ? 3000 : false));
  useEffect(() => {
    if (run?.status === "succeeded" && run.job_id !== null) navigate(`/jobs/${run.job_id}`);
  }, [run, navigate]);
  if (run?.status === "failed") {
    return <Text c="red">{run.error ?? "Reading the posting failed."}</Text>;
  }
  return (
    <Group>
      <Loader size="sm" />
      <Text>
        Reading the posting. This can take a few minutes. You can close this: the job will appear in
        the list, and a notification says when it's read.
      </Text>
    </Group>
  );
}

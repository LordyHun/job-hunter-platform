import {
  Anchor,
  Button,
  Card,
  CloseButton,
  Grid,
  Group,
  Loader,
  Popover,
  Select,
  Spoiler,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Timeline,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { Link, useParams } from "react-router";

import { type Account, type JobDetail, type JobEvent, type Score, useApi, useSend } from "../api";
import {
  EVENTS,
  explainPayFit,
  formatDate,
  formatPay,
  formatTime,
  PROVIDERS,
  statusOptions,
} from "../labels";
import { ReadWithAi } from "../ReadWithAi";
import { companyPath } from "./Companies";
import { Fit, Posting, StatusSelect } from "./Jobs";
import { TailoredCvs } from "./TailoredCvs";

export function Job() {
  const { id } = useParams();
  // Checked every few seconds while the AI reads it, to show what it found.
  const { data: job, error } = useApi<JobDetail>(`/jobs/${id}`, (j) => (j?.reading ? 5000 : false));
  const { data: account } = useApi<Account>("/account");
  if (error) return <Text>{error.message}</Text>;
  if (!job) return <Loader />;

  const { "Application form": applicationForm, ...details } = job.details;
  const facts = {
    Pay: formatPay(job),
    "Pay notes": job.pay_notes,
    "Pay fit": account ? explainPayFit(job, account) : "",
    Remote: job.remote_rules,
    Contract: job.contract_type,
    "Application form": applicationForm,
    Posted: formatDate(job.posted_on),
    "Last checked": formatTime(job.last_checked_at),
    "Last updated": formatTime(job.updated_at),
    "Why the profile fits": job.profile_fit_rationale,
    ...details,
  };

  return (
    <Stack>
      <Group justify="space-between">
        <div>
          <Title order={2}>{job.title}</Title>
          <Group gap="xs">
            <Anchor component={Link} to={companyPath(job.company_key)}>
              {job.company}
            </Anchor>
            <Text size="sm" c="dimmed">
              Profile
            </Text>
            <Fit score={job.profile_fit} label="Profile fit" />
            <Text size="sm" c="dimmed">
              Pay
            </Text>
            <Fit score={job.pay_fit} label="Pay fit" />
            <Posting job={job} />
          </Group>
        </div>
        <Group>
          {job.url && (
            <Button component="a" href={job.url} target="_blank" rel="noreferrer">
              Open posting
            </Button>
          )}
          <ReadWithAi job={job} />
          <PostingSwitch job={job} />
          <WatchBoard job={job} />
          <ExcludeCompany job={job} />
          <StatusSelect job={job} />
        </Group>
      </Group>

      <Grid>
        <Grid.Col span={{ base: 12, md: 7 }}>
          <Stack>
            <Notes key={job.id} job={job} />
            <TailoredCvs jobId={job.id} />
            <Card withBorder>
              <Stack gap="sm">
                {Object.entries(facts).map(
                  ([label, value]) =>
                    value && (
                      <div key={label}>
                        <Text size="sm" c="dimmed">
                          {label}
                        </Text>
                        <Text style={{ overflowWrap: "anywhere" }}>{value}</Text>
                      </div>
                    ),
                )}
                <Text size="sm" c="dimmed">
                  Source:{" "}
                  {job.source_url ? (
                    <Anchor href={job.source_url} target="_blank" rel="noreferrer">
                      {job.source}
                    </Anchor>
                  ) : (
                    job.source
                  )}
                </Text>
              </Stack>
            </Card>
            <PostingText key={job.id} job={job} />
            <ScoreHistory scores={job.scores} />
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 5 }}>
          <Stack>
            <AddEvent jobId={job.id} />
            <Card withBorder>
              <Timeline active={job.events.length} bulletSize={14}>
                {job.events.toReversed().map((event) => (
                  <Timeline.Item key={event.id} title={EVENTS[event.type] ?? event.type}>
                    <EventBody jobId={job.id} event={event} />
                  </Timeline.Item>
                ))}
              </Timeline>
            </Card>
          </Stack>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}

// For postings the checks can't judge, such as a page that stays up after the company has gone.
function PostingSwitch({ job }: { job: JobDetail }) {
  const send = useSend();
  const [opened, { toggle, close }] = useDisclosure(false);
  const mark = (status: "open" | "removed", note?: string) =>
    send.mutate(
      { path: `/jobs/${job.id}/posting`, method: "PUT", body: { status, note: note || null } },
      { onSuccess: close },
    );

  if (job.posting_status === "removed") {
    return (
      <Button variant="default" loading={send.isPending} onClick={() => mark("open")}>
        Mark as open
      </Button>
    );
  }
  return (
    <Popover opened={opened} onChange={close} position="bottom-end" withArrow trapFocus>
      <Popover.Target>
        <Button variant="default" onClick={toggle}>
          Mark as removed
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            mark("removed", new FormData(e.currentTarget).get("note") as string);
          }}
        >
          <Stack gap="xs" w={280}>
            <TextInput
              name="note"
              label="Why (optional)"
              placeholder="The company has shut down"
              data-autofocus
            />
            <Text size="xs" c="dimmed">
              Posting checks and scout runs won't reopen it. You can undo this here.
            </Text>
            <Button type="submit" color="red" loading={send.isPending}>
              Mark as removed
            </Button>
          </Stack>
        </form>
      </Popover.Dropdown>
    </Popover>
  );
}

// Offered when the posting is on a careers board the app reads, and undone on the company's page.
function WatchBoard({ job }: { job: JobDetail }) {
  const send = useSend();
  const [opened, { toggle, close }] = useDisclosure(false);

  if (job.company_excluded) return null;
  if (job.company_board) {
    return (
      <Button component={Link} to={companyPath(job.company_key)} variant="light">
        Board watched
      </Button>
    );
  }
  if (!job.posting_board) return null;
  const body = { name: job.company, board_url: job.posting_board };
  return (
    <Popover opened={opened} onChange={close} position="bottom-end" withArrow>
      <Popover.Target>
        <Button variant="default" onClick={toggle}>
          Watch careers board
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap="xs" w={280}>
          <Text size="sm">
            Scout runs will read{" "}
            <Anchor href={job.posting_board} target="_blank" rel="noreferrer">
              {job.company}'s careers board
            </Anchor>{" "}
            and send the AI each of its roles that names your feed keywords, once.
          </Text>
          <Text size="xs" c="dimmed">
            You can stop watching it on the company's page.
          </Text>
          <Button
            loading={send.isPending}
            onClick={() => send.mutate({ path: "/companies", body }, { onSuccess: close })}
          >
            Watch careers board
          </Button>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

// Undone on the company's page.
function ExcludeCompany({ job }: { job: JobDetail }) {
  const send = useSend();
  const [opened, { toggle, close }] = useDisclosure(false);

  if (job.company_excluded) {
    return (
      <Button component={Link} to={companyPath(job.company_key)} variant="light" color="red">
        Company excluded
      </Button>
    );
  }
  return (
    <Popover opened={opened} onChange={close} position="bottom-end" withArrow trapFocus>
      <Popover.Target>
        <Button variant="default" onClick={toggle}>
          Exclude company
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const reason = new FormData(e.currentTarget).get("reason") as string;
            const body = { name: job.company, excluded: true, excluded_reason: reason || null };
            send.mutate({ path: "/companies", body }, { onSuccess: close });
          }}
        >
          <Stack gap="xs" w={280}>
            <TextInput
              name="reason"
              label="Why (optional)"
              placeholder="Pays below my range"
              data-autofocus
            />
            <Text size="xs" c="dimmed">
              Scout runs won't suggest {job.company} again or read its careers board. Jobs you
              already have stay. You can undo this on the company's page.
            </Text>
            <Button type="submit" color="red" loading={send.isPending}>
              Exclude company
            </Button>
          </Stack>
        </form>
      </Popover.Dropdown>
    </Popover>
  );
}

function Notes({ job }: { job: JobDetail }) {
  const send = useSend();
  return (
    <Card withBorder>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = Object.fromEntries(new FormData(e.currentTarget));
          const body = { ...form, follow_up_on: form.follow_up_on || null };
          send.mutate({ path: `/jobs/${job.id}`, method: "PATCH", body });
        }}
      >
        <Stack>
          <Textarea name="notes" label="Your notes" defaultValue={job.notes} autosize minRows={3} />
          <Group align="end">
            <TextInput
              name="follow_up_on"
              label="Follow up on"
              type="date"
              defaultValue={job.follow_up_on ?? ""}
            />
            <Button type="submit" variant="default" loading={send.isPending}>
              Save
            </Button>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}

// The posting's text that Read with AI and Tailor CV read. Pasting it helps when the page can't
// be read, such as on LinkedIn; readings never replace pasted text.
function PostingText({ job }: { job: JobDetail }) {
  const send = useSend();
  const [editing, { open, close }] = useDisclosure(false);
  const pasted = !!job.posting_pasted_at;
  const save = (text: string) =>
    send.mutate(
      { path: `/jobs/${job.id}/posting-text`, method: "PUT", body: { text } },
      { onSuccess: close },
    );
  return (
    <Card withBorder>
      <Stack gap="xs">
        <Group justify="space-between">
          <Title order={4}>Posting text</Title>
          {!editing && (
            <Group gap="xs">
              <Button size="xs" variant="default" onClick={open}>
                {pasted ? "Edit" : "Paste posting text"}
              </Button>
              {pasted && (
                <Button
                  size="xs"
                  variant="subtle"
                  color="red"
                  loading={send.isPending}
                  onClick={() => save("")}
                >
                  Remove
                </Button>
              )}
            </Group>
          )}
        </Group>
        <Text size="sm" c="dimmed">
          {pasted
            ? `Pasted by you, ${formatTime(job.posting_pasted_at)}. Read with AI and Tailor CV read this text, and readings never replace it.`
            : job.posting_text
              ? "Read from the posting. Paste the text instead if this is wrong or incomplete."
              : "None saved. Paste it when the posting's page can't be read, such as on LinkedIn, then use Read with AI."}
        </Text>
        {editing ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              save(String(new FormData(e.currentTarget).get("text") ?? ""));
            }}
          >
            <Stack gap="xs">
              <Textarea
                name="text"
                aria-label="Posting text"
                defaultValue={pasted ? (job.posting_text ?? "") : ""}
                autosize
                minRows={6}
                maxRows={20}
                data-autofocus
              />
              <Group>
                <Button type="submit" size="xs" loading={send.isPending}>
                  Save
                </Button>
                <Button size="xs" variant="default" onClick={close}>
                  Cancel
                </Button>
              </Group>
            </Stack>
          </form>
        ) : (
          job.posting_text && (
            <Spoiler maxHeight={96} showLabel="Show all" hideLabel="Show less">
              <Text size="sm" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                {job.posting_text}
              </Text>
            </Spoiler>
          )
        )}
      </Stack>
    </Card>
  );
}

function AddEvent({ jobId }: { jobId: number }) {
  const send = useSend();
  return (
    <Card withBorder>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const { type, when, note } = Object.fromEntries(new FormData(form)) as Record<
            string,
            string
          >;
          const occurred_at = when ? new Date(when).toISOString() : null;
          send.mutate(
            { path: `/jobs/${jobId}/events`, body: { type, occurred_at, note } },
            { onSuccess: () => form.reset() },
          );
        }}
      >
        <Stack>
          <Group grow>
            <Select
              name="type"
              label="What happened"
              data={[{ value: "note", label: "Note" }, ...statusOptions]}
              defaultValue="note"
              allowDeselect={false}
            />
            <TextInput name="when" label="When (empty for now)" type="datetime-local" />
          </Group>
          <TextInput name="note" label="Details" placeholder="Interview with the CTO" />
          <Button type="submit" variant="default" loading={send.isPending}>
            Add to timeline
          </Button>
        </Stack>
      </form>
    </Card>
  );
}

function EventBody({ jobId, event }: { jobId: number; event: JobEvent }) {
  const send = useSend();
  return (
    <Group justify="space-between" wrap="nowrap" align="start">
      <div>
        {event.note && (
          <Text size="sm" style={{ whiteSpace: "pre-line" }}>
            {event.note}
          </Text>
        )}
        <Text size="xs" c="dimmed">
          {formatTime(event.occurred_at)}, {event.actor}
          {event.run_id !== null && (
            <>
              {", "}
              <Anchor component={Link} to={`/runs?run=${event.run_id}`} inherit>
                open run
              </Anchor>
            </>
          )}
        </Text>
      </div>
      {event.actor === "you" && !event.type.startsWith("posting_") && (
        <CloseButton
          size="sm"
          aria-label="Delete this entry"
          onClick={() =>
            send.mutate({ path: `/jobs/${jobId}/events/${event.id}`, method: "DELETE" })
          }
        />
      )}
    </Group>
  );
}

const SOURCES = { scout: "Scout run", read: "Read with AI", import: "Old tracker", earlier: "" };

function scoredBy(score: Score) {
  if (!score.provider) return score.source === "import" ? "Old tracker" : "Not recorded";
  return `${PROVIDERS[score.provider]}, ${score.model ?? "default model"}`;
}

// Every profile fit the job has had, newest first, to compare the AIs.
function ScoreHistory({ scores }: { scores: Score[] }) {
  if (!scores.length) return null;
  return (
    <Card withBorder>
      <Stack gap="xs">
        <Title order={4}>Profile fit history</Title>
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Fit</Table.Th>
                <Table.Th>When</Table.Th>
                <Table.Th>AI</Table.Th>
                <Table.Th>Why</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {scores.toReversed().map((score) => (
                <Table.Tr key={score.id}>
                  <Table.Td>
                    <Fit score={score.profile_fit} label="Profile fit" />
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm" style={{ whiteSpace: "nowrap" }}>
                      {score.source === "earlier" ? "Before history" : formatTime(score.scored_at)}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {[SOURCES[score.source], score.prompt_name].filter(Boolean).join(", ")}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{scoredBy(score)}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{score.rationale}</Text>
                    {score.details.Seniority && (
                      <Text size="xs" c="dimmed">
                        Level: {score.details.Seniority}. Missing: {score.details.Missing ?? "—"}
                      </Text>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Stack>
    </Card>
  );
}

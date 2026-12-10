import {
  Anchor,
  Badge,
  Button,
  Card,
  Grid,
  Group,
  Loader,
  Modal,
  NumberInput,
  Radio,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { type ReactNode, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { type CompanyDetail, type CompanyStats, useApi, useSend } from "../api";
import { formatDate, formatTime, STATUSES } from "../labels";
import { companyPath, Logo } from "./Companies";
import { Fit } from "./Jobs";

const POSTING = { open: "Open", unverified: "Unverified", removed: "Removed" };

export function Company() {
  const { key = "" } = useParams();
  // Checked every few seconds while its website is read, to show the logo once it's there.
  const { data: company, error } = useApi<CompanyDetail>(companyPath(key), (c) =>
    c?.reading_website ? 4000 : false,
  );
  // Kept on screen when a refresh fails, as right after it is deleted or renamed.
  if (!company) return error ? <Text>{error.message}</Text> : <Loader />;

  return (
    <Stack maw={1100}>
      <Group justify="space-between">
        <Group>
          <Logo company={company} size={56} />
          <div>
            <Title order={2}>{company.name}</Title>
            <Group gap="xs">
              {company.website && (
                <Anchor href={company.website} target="_blank" rel="noreferrer" size="sm">
                  {company.website.replace(/^https?:\/\//, "").replace(/\/$/, "")}
                </Anchor>
              )}
              {company.board_url && (
                <Anchor href={company.board_url} target="_blank" rel="noreferrer" size="sm">
                  Careers board ({company.board_kind})
                </Anchor>
              )}
              {company.excluded && <Badge color="red">Excluded</Badge>}
              {company.board_kind && !company.excluded && <Badge color="blue">Watched</Badge>}
              {!company.saved && (
                <Badge color="gray" variant="light">
                  Only on jobs
                </Badge>
              )}
            </Group>
          </div>
        </Group>
        <Group>
          <ReadWebsite company={company} />
          <EditCompany key={editableFields(company)} company={company} />
          <DeleteCompany company={company} />
        </Group>
      </Group>

      <Grid>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <Stack>
            <About company={company} />
            <Rating company={company} />
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <Statistics stats={company.stats} />
        </Grid.Col>
      </Grid>

      <Title order={3}>Jobs ({company.job_list.length})</Title>
      <Table.ScrollContainer minWidth={560}>
        <Table>
          <Table.Tbody>
            {company.job_list.map((job) => (
              <Table.Tr key={job.id}>
                <Table.Td>
                  <Fit score={job.profile_fit} label="Profile fit" />
                </Table.Td>
                <Table.Td>
                  <Anchor component={Link} to={`/jobs/${job.id}`}>
                    {job.title}
                  </Anchor>
                </Table.Td>
                <Table.Td>{STATUSES[job.application_status] ?? job.application_status}</Table.Td>
                <Table.Td>{POSTING[job.posting_status]}</Table.Td>
                <Table.Td>
                  <Text size="sm" c="dimmed">
                    Found {formatDate(job.created_at)}
                  </Text>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  );
}

// The form starts again from the saved values whenever they change.
const editableFields = ({ stats, job_list, reading_website, ...fields }: CompanyDetail) =>
  JSON.stringify(fields);

function Fact({ label, children }: { label: string; children: ReactNode }) {
  if (children === null || children === undefined || children === "" || children === false) {
    return null;
  }
  return (
    <div>
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text style={{ overflowWrap: "anywhere", whiteSpace: "pre-wrap" }}>{children}</Text>
    </div>
  );
}

function About({ company }: { company: CompanyDetail }) {
  const empty = !company.summary && !company.headquarters && !company.size && !company.notes;
  return (
    <Card withBorder>
      <Stack gap="sm">
        <Title order={4}>About</Title>
        {empty && (
          <Text c="dimmed" size="sm">
            Nothing saved yet. Use Edit, or save the website and read it for a summary and logo.
          </Text>
        )}
        <Fact label="What they do">{company.summary}</Fact>
        <Fact label="Headquarters">{company.headquarters}</Fact>
        <Fact label="Size">{company.size}</Fact>
        <Fact label="Notes">{company.notes}</Fact>
        <Fact label="Excluded because">{company.excluded && company.excluded_reason}</Fact>
        {company.website_read_at && (
          <Text size="xs" c="dimmed">
            Website last read {formatTime(company.website_read_at)}
          </Text>
        )}
      </Stack>
    </Card>
  );
}

// Looked up by hand: review sites' terms don't allow the app to fetch scores.
function Rating({ company }: { company: CompanyDetail }) {
  const search = `https://www.google.com/search?q=${encodeURIComponent(`${company.name} Glassdoor`)}`;
  return (
    <Card withBorder>
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={4}>Rating</Title>
          <Anchor href={search} target="_blank" rel="noreferrer" size="sm">
            Look it up
          </Anchor>
        </Group>
        {company.rating === null ? (
          <Text c="dimmed" size="sm">
            No rating yet. Look it up, then enter it with Edit.
          </Text>
        ) : (
          <>
            <Text size="xl" fw={600}>
              {company.rating} / 5
              {company.review_count !== null && (
                <Text span size="sm" c="dimmed" fw={400}>
                  {" "}
                  from {company.review_count.toLocaleString()} reviews
                </Text>
              )}
            </Text>
            <Fact label="Checked">{formatDate(company.rating_checked_on)}</Fact>
            <Fact label="Note">{company.rating_note}</Fact>
          </>
        )}
      </Stack>
    </Card>
  );
}

const days = (value: number | null) =>
  value === null ? "–" : `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })} days`;

export function Stat({
  label,
  value,
  about,
}: {
  label: string;
  value: string | number;
  about?: string;
}) {
  return (
    <div>
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text size="lg" fw={600}>
        {value}
      </Text>
      {about && (
        <Text size="xs" c="dimmed">
          {about}
        </Text>
      )}
    </div>
  );
}

function Statistics({ stats }: { stats: CompanyStats }) {
  return (
    <Card withBorder>
      <Stack>
        <Title order={4}>Job posts</Title>
        <SimpleGrid cols={{ base: 2, sm: 3 }}>
          <Stat label="Jobs saved" value={stats.jobs} />
          <Stat label="Open now" value={stats.open_postings} />
          <Stat label="Taken down" value={stats.removed_postings} />
          <Stat
            label="Live for"
            value={days(stats.days_live_median)}
            about={`Median of ${stats.days_live_known} taken down, until the app saw them gone`}
          />
          <Stat
            label="Open ones up for"
            value={days(stats.open_days_median)}
            about="Median so far"
          />
        </SimpleGrid>
        <Title order={4}>Replies</Title>
        <SimpleGrid cols={{ base: 2, sm: 3 }}>
          <Stat label="Applications" value={stats.applications} />
          <Stat
            label="Replied"
            value={
              stats.applications
                ? `${Math.round((100 * stats.replies) / stats.applications)}%`
                : "–"
            }
            about={`${stats.replies} of ${stats.applications}`}
          />
          <Stat
            label="Reply time"
            value={days(stats.reply_days_median)}
            about="Median, from applying to the first answer"
          />
          <Stat label="Waiting" value={stats.waiting} />
          <Stat label="Ghosted" value={stats.ghosted} />
        </SimpleGrid>
        <Text size="xs" c="dimmed">
          From the timelines of this company's jobs: an answer is screening, an interview, an offer
          or a rejection.
        </Text>
      </Stack>
    </Card>
  );
}

function ReadWebsite({ company }: { company: CompanyDetail }) {
  const send = useSend();
  if (!company.website) return null;
  return (
    <Button
      variant="default"
      loading={company.reading_website || send.isPending}
      onClick={() =>
        send.mutate({ path: `${companyPath(company.key)}/read-website`, method: "POST" })
      }
      title="Fetches the logo, and a summary when there is none, from the home page"
    >
      Read website
    </Button>
  );
}

function EditCompany({ company }: { company: CompanyDetail }) {
  const send = useSend<CompanyDetail>();
  const navigate = useNavigate();
  const [opened, { open, close }] = useDisclosure(false);
  const [excluded, setExcluded] = useState(company.excluded);
  return (
    <>
      <Button onClick={open}>{company.saved ? "Edit" : "Add details"}</Button>
      <Modal opened={opened} onClose={close} title={`Edit ${company.name}`} size="lg">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
            const number = (value: string | undefined) =>
              value ? Number(value.replace(/,/g, "")) : null;
            const body = {
              ...f,
              excluded,
              rating: number(f.rating),
              review_count: number(f.review_count),
              rating_checked_on: f.rating_checked_on || null,
            };
            send.mutate(
              { path: companyPath(company.key), method: "PUT", body },
              {
                onSuccess: (saved) => {
                  close();
                  if (saved.key !== company.key) navigate(companyPath(saved.key));
                },
              },
            );
          }}
        >
          <Stack>
            <TextInput
              name="name"
              label="Name"
              defaultValue={company.name}
              required
              description={
                company.jobs > 0 ? "A new name moves this company's jobs to it too." : undefined
              }
            />
            <TextInput
              name="website"
              label="Website"
              placeholder="https://acme.com"
              defaultValue={company.website ?? ""}
            />
            <TextInput
              name="board_url"
              label="Careers board to watch"
              description="Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable"
              placeholder="https://jobs.ashbyhq.com/company"
              defaultValue={company.board_url ?? ""}
            />
            <Textarea
              name="summary"
              label="What they do"
              autosize
              minRows={2}
              defaultValue={company.summary ?? ""}
            />
            <Group grow>
              <TextInput
                name="headquarters"
                label="Headquarters"
                defaultValue={company.headquarters ?? ""}
              />
              <TextInput
                name="size"
                label="Size"
                placeholder="51-200 people"
                defaultValue={company.size ?? ""}
              />
            </Group>
            <Group grow align="start">
              <NumberInput
                name="rating"
                label="Rating out of 5"
                min={0}
                max={5}
                step={0.1}
                decimalScale={1}
                defaultValue={company.rating ?? ""}
              />
              <NumberInput
                name="review_count"
                label="Reviews"
                min={0}
                allowDecimal={false}
                thousandSeparator=","
                defaultValue={company.review_count ?? ""}
              />
              <TextInput
                name="rating_checked_on"
                label="Checked on"
                type="date"
                defaultValue={company.rating_checked_on ?? ""}
              />
            </Group>
            <TextInput
              name="rating_note"
              label="Rating note"
              placeholder="Glassdoor"
              defaultValue={company.rating_note ?? ""}
            />
            <Textarea
              name="notes"
              label="Notes"
              autosize
              minRows={2}
              defaultValue={company.notes}
            />
            <Switch
              label="Exclude: the scout never saves jobs from this company"
              checked={excluded}
              onChange={(e) => setExcluded(e.currentTarget.checked)}
            />
            {excluded && (
              <TextInput
                name="excluded_reason"
                label="Why"
                defaultValue={company.excluded_reason ?? ""}
              />
            )}
            <Group justify="end">
              <Button variant="default" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" loading={send.isPending}>
                Save
              </Button>
            </Group>
          </Stack>
        </form>
      </Modal>
    </>
  );
}

function DeleteCompany({ company }: { company: CompanyDetail }) {
  const send = useSend();
  const navigate = useNavigate();
  const [opened, { open, close }] = useDisclosure(false);
  // A company that only appears on jobs has nothing else to delete.
  const [jobs, setJobs] = useState(company.saved ? "keep" : "delete");
  const count = company.jobs;
  return (
    <>
      <Button variant="default" color="red" onClick={open}>
        Delete
      </Button>
      <Modal opened={opened} onClose={close} title={`Delete ${company.name}`}>
        <Stack>
          {count > 0 ? (
            <Radio.Group value={jobs} onChange={setJobs} label={`What about its ${count} jobs?`}>
              <Stack mt="xs">
                <Radio
                  value="keep"
                  label="Keep them"
                  description="Only what you saved about the company goes. It stays in the list while it has jobs."
                  disabled={!company.saved}
                />
                <Radio
                  value="delete"
                  label="Delete them too"
                  description="Their timelines, notes and CVs go as well. This can't be undone."
                />
              </Stack>
            </Radio.Group>
          ) : (
            <Text>What you saved about this company will be deleted.</Text>
          )}
          <Group justify="end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={send.isPending}
              disabled={!company.saved && jobs === "keep"}
              onClick={() =>
                send.mutate(
                  { path: `${companyPath(company.key)}?jobs=${jobs}`, method: "DELETE" },
                  { onSuccess: () => navigate("/companies") },
                )
              }
            >
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

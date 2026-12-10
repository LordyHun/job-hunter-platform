import {
  Accordion,
  Anchor,
  Badge,
  Code,
  Loader,
  Modal,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from "@mantine/core";
import { Link, useSearchParams } from "react-router";

import { type Prompt, type RunDetail, useApi, useRuns } from "../api";
import { EVENTS, formatTime, limitName, PROVIDERS } from "../labels";

const COLORS = { queued: "gray", running: "blue", succeeded: "green", failed: "red" };

export function Runs() {
  const { data: runs = [] } = useRuns();
  const { data: prompts = [] } = useApi<Prompt[]>("/prompts");
  // In the address, so that a notification can link to its run.
  const [params, setParams] = useSearchParams();
  const openId = Number(params.get("run")) || null;
  const setOpenId = (id: number | null) => setParams(id === null ? {} : { run: String(id) });

  return (
    <Stack>
      <Title order={2}>Runs</Title>
      <Table.ScrollContainer minWidth={920}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Started</Table.Th>
              <Table.Th>Prompt</Table.Th>
              <Table.Th>AI</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>New</Table.Th>
              <Table.Th>Seen again</Table.Th>
              <Table.Th>Removed</Table.Th>
              <Table.Th>Limit used</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {runs.map((run) => (
              <Table.Tr key={run.id}>
                <Table.Td>
                  <UnstyledButton c="blue" onClick={() => setOpenId(run.id)}>
                    {formatTime(run.started_at ?? run.created_at)}
                  </UnstyledButton>
                </Table.Td>
                <Table.Td>
                  {run.provider === "posting check"
                    ? "Posting check"
                    : run.trigger === "tailor"
                      ? "Tailor CV"
                      : run.trigger === "read"
                        ? "Read job"
                        : run.trigger === "website"
                          ? "Read website"
                          : (prompts.find((p) => p.id === run.prompt_id)?.name ?? "Deleted")}
                </Table.Td>
                <Table.Td>{PROVIDERS[run.provider as keyof typeof PROVIDERS]}</Table.Td>
                <Table.Td>
                  <Badge color={COLORS[run.status]} miw="max-content">
                    {run.status}
                  </Badge>
                </Table.Td>
                <Table.Td>{run.jobs_new}</Table.Td>
                <Table.Td>{run.jobs_updated}</Table.Td>
                <Table.Td>{run.jobs_removed}</Table.Td>
                <Table.Td>
                  {/* Claude only reports its usage with an answer, so its runs have no before. */}
                  {run.usage_after && (
                    <>
                      {run.usage_before && `${run.usage_before.used_percent}% → `}
                      {run.usage_after.used_percent}%
                      {run.usage_after.short_limit && (
                        <Text size="xs" c="dimmed">
                          {limitName(run.usage_after.short_limit.window_minutes)}:{" "}
                          {run.usage_after.short_limit.used_percent}%
                        </Text>
                      )}
                    </>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Modal opened={openId !== null} onClose={() => setOpenId(null)} title="Run" size="xl">
        {openId !== null && <RunInfo id={openId} />}
      </Modal>
    </Stack>
  );
}

function RunInfo({ id }: { id: number }) {
  const { data: run } = useApi<RunDetail>(`/runs/${id}`);
  if (!run) return <Loader />;
  return (
    <Stack>
      {run.summary && <Text>{run.summary}</Text>}
      {run.error && (
        <Text c={run.status === "failed" ? "red" : "dimmed"} style={{ whiteSpace: "pre-wrap" }}>
          {run.error}
        </Text>
      )}
      {run.changes.length > 0 && (
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Change</Table.Th>
              <Table.Th>Job</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {run.changes.map((change) => (
              <Table.Tr key={`${change.job_id}-${change.type}`}>
                <Table.Td style={{ whiteSpace: "nowrap" }}>
                  {EVENTS[change.type] ?? change.type}
                </Table.Td>
                <Table.Td>
                  <Anchor component={Link} to={`/jobs/${change.job_id}`}>
                    {change.title}
                  </Anchor>
                  <Text size="sm" c="dimmed">
                    {change.company}
                  </Text>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Accordion multiple>
        {Object.entries({ "Prompt sent": run.prompt_text, "Raw answer": run.raw_output }).map(
          ([label, text]) =>
            text && (
              <Accordion.Item key={label} value={label}>
                <Accordion.Control>{label}</Accordion.Control>
                <Accordion.Panel>
                  <Code block style={{ whiteSpace: "pre-wrap" }}>
                    {text}
                  </Code>
                </Accordion.Panel>
              </Accordion.Item>
            ),
        )}
      </Accordion>
    </Stack>
  );
}

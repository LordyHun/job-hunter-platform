import {
  Anchor,
  Badge,
  Card,
  Chip,
  Group,
  Loader,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from "@mantine/core";
import { useLocalStorage } from "@mantine/hooks";
import { useState } from "react";
import { Link } from "react-router";

import {
  type BoardState,
  type BoardStats,
  type SourceStats,
  type Statistics as StatisticsData,
  useApi,
} from "../api";
import { formatDate, formatTime } from "../labels";
import { companyPath } from "./Companies";
import { Stat } from "./Company";
import { Fit } from "./Jobs";

const BOARD_NAMES: Record<string, string> = {
  ashby: "Ashby",
  greenhouse: "Greenhouse",
  lever: "Lever",
  personio: "Personio",
  teamtailor: "Teamtailor",
  workable: "Workable",
};

// How each state is shown; "ok" needs no badge.
const STATES: Record<BoardState, { label: string; color: string } | null> = {
  ok: null,
  "can't read": { label: "Can't read", color: "red" },
  "no roles": { label: "No roles", color: "orange" },
  "nothing for you": { label: "Nothing for you", color: "yellow" },
  "not read yet": { label: "Not read yet", color: "gray" },
};

const VIEWS = {
  All: (_: BoardStats) => true,
  "Gave jobs": (b: BoardStats) => b.saved.jobs > 0,
  "For you now": (b: BoardStats) => (b.for_you ?? 0) > 0,
  "Need a look": (b: BoardStats) => b.state === "can't read" || b.state === "no roles",
  "Nothing for you": (b: BoardStats) => b.state === "nothing for you",
};
type View = keyof typeof VIEWS;

const rate = (part: number, whole: number | null) =>
  whole ? `${Math.round((100 * part) / whole)}%` : "–";
const count = (value: number | null) => (value === null ? "–" : value);

type Column = { sortBy: (b: BoardStats) => string | number | null; highestFirst?: boolean };
const COLUMNS: Record<string, Column> = {
  Company: { sortBy: (b) => b.company.toLowerCase() },
  Board: { sortBy: (b) => b.board_kind },
  "Last read": { sortBy: (b) => b.read_at, highestFirst: true },
  Roles: { sortBy: (b) => b.roles, highestFirst: true },
  "For you": { sortBy: (b) => b.for_you, highestFirst: true },
  Sent: { sortBy: (b) => b.sent, highestFirst: true },
  Jobs: { sortBy: (b) => b.saved.jobs, highestFirst: true },
  "Saved of sent": { sortBy: (b) => (b.sent ? b.saved.jobs / b.sent : null), highestFirst: true },
  "Best fit": { sortBy: (b) => b.saved.best_fit, highestFirst: true },
  Applied: { sortBy: (b) => b.saved.applied, highestFirst: true },
};

function sorted(boards: BoardStats[], column: string, descending: boolean) {
  const value = COLUMNS[column]?.sortBy ?? COLUMNS.Jobs?.sortBy ?? ((b) => b.company);
  return boards.toSorted((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (x === y) return a.company.localeCompare(b.company);
    if (x === null) return 1; // unknown values stay last either way
    if (y === null) return -1;
    return x < y === descending ? 1 : -1;
  });
}

export function Statistics() {
  const { data, error } = useApi<StatisticsData>("/statistics");
  const [view, setView] = useState<View>("All");
  const [sort, setSort] = useLocalStorage({
    key: "board-statistics-sort",
    defaultValue: { column: "Jobs", descending: true },
    getInitialValueInEffect: false,
  });
  if (error) return <Text>{error.message}</Text>;
  if (!data) return <Loader />;

  const shown = sorted(data.boards.filter(VIEWS[view]), sort.column, sort.descending);
  return (
    <Stack maw={1200}>
      <Title order={2}>Statistics</Title>
      <Text c="dimmed" size="sm">
        How the careers boards you watch do, and where your jobs come from. Every scout run reads
        each watched board and sends the AI its new roles that name a feed keyword and are open to
        where you live, each once. Watch a board, or stop watching it, on the company's page.
      </Text>
      <Totals data={data} />
      <Chip.Group value={view} onChange={(value) => setView(value as View)}>
        <Group gap="xs">
          {Object.keys(VIEWS).map((name) => (
            <Chip key={name} value={name} variant="light">
              {name} ({data.boards.filter(VIEWS[name as View]).length})
            </Chip>
          ))}
        </Group>
      </Chip.Group>
      <Table.ScrollContainer minWidth={1000}>
        <Table verticalSpacing="xs" striped>
          <Table.Thead>
            <Table.Tr>
              {Object.entries(COLUMNS).map(([column, { highestFirst = false }]) => {
                const active = sort.column === column;
                const arrow = !active ? "↕" : sort.descending ? "↓" : "↑";
                const descending = active ? !sort.descending : highestFirst;
                return (
                  <Table.Th
                    key={column}
                    aria-sort={active ? (sort.descending ? "descending" : "ascending") : undefined}
                  >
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
                  </Table.Th>
                );
              })}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((board) => (
              <BoardRow key={board.key} board={board} />
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {shown.length === 0 && (
        <Text c="dimmed">
          {data.boards.length ? "No boards in this view." : "You don't watch any careers board."}
        </Text>
      )}
      <Text size="xs" c="dimmed">
        Roles and For you are from each board's last read. For you counts the roles that name one of
        the prompt's feed keywords and that its Remote from setting doesn't leave out. Sent counts
        each posting the AI was given, and Jobs the ones it saved.
      </Text>
      <Sources sources={data.sources} />
    </Stack>
  );
}

function Totals({ data }: { data: StatisticsData }) {
  const { totals } = data;
  const states = Object.entries(totals.states)
    .filter(([state]) => state !== "ok")
    .map(([state, n]) => `${n} ${STATES[state as BoardState]?.label.toLowerCase()}`);
  return (
    <Card withBorder>
      <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }}>
        <Stat
          label="Boards watched"
          value={totals.boards}
          about={states.length ? states.join(", ") : "All read fine"}
        />
        <Stat
          label="Roles listed"
          value={totals.roles}
          about={
            totals.last_read_at ? `Last read ${formatTime(totals.last_read_at)}` : "Not read yet"
          }
        />
        <Stat
          label="For you now"
          value={totals.for_you}
          about={`${rate(totals.for_you, totals.roles)} of the roles listed`}
        />
        <Stat label="Sent to the AI" value={totals.sent} about="Each posting once" />
        <Stat
          label="Jobs saved"
          value={totals.jobs}
          about={`${rate(totals.jobs, totals.sent)} of those sent${
            totals.best_fit === null ? "" : `, best fit ${totals.best_fit}`
          }`}
        />
        <Stat
          label="Applied"
          value={totals.applied}
          about={`${rate(totals.applied, totals.jobs)} of the jobs saved`}
        />
      </SimpleGrid>
    </Card>
  );
}

function BoardRow({ board }: { board: BoardStats }) {
  const state = STATES[board.state];
  const problem =
    board.state === "can't read"
      ? `${board.error ?? "Couldn't be read"}. ${board.failed_reads} reads in a row failed.`
      : undefined;
  return (
    <Table.Tr>
      <Table.Td>
        <Stack gap={2} align="flex-start">
          <Anchor component={Link} to={companyPath(board.key)}>
            {board.company}
          </Anchor>
          {state && (
            <Badge color={state.color} variant="light" size="sm">
              {state.label}
            </Badge>
          )}
          {problem && (
            <Text size="xs" c="dimmed" maw={260}>
              {problem}
            </Text>
          )}
        </Stack>
      </Table.Td>
      <Table.Td>
        <Anchor href={board.board_url} target="_blank" rel="noreferrer">
          {BOARD_NAMES[board.board_kind] ?? board.board_kind}
        </Anchor>
      </Table.Td>
      <Table.Td style={{ whiteSpace: "nowrap" }}>
        <span title={board.first_read_at ? `First read ${formatTime(board.first_read_at)}` : ""}>
          {formatTime(board.read_at) || "–"}
        </span>
      </Table.Td>
      <Table.Td>{count(board.roles)}</Table.Td>
      <Table.Td>{count(board.for_you)}</Table.Td>
      <Table.Td>{board.sent}</Table.Td>
      <Table.Td>{board.saved.jobs}</Table.Td>
      <Table.Td>{rate(board.saved.jobs, board.sent)}</Table.Td>
      <Table.Td>
        {board.saved.best_fit === null ? (
          "–"
        ) : (
          <Fit score={board.saved.best_fit} label="Best fit" />
        )}
      </Table.Td>
      <Table.Td>{board.saved.applied}</Table.Td>
    </Table.Tr>
  );
}

const KINDS: Record<SourceStats["kind"], string> = {
  boards: "The boards above, together",
  feed: "Job feed or project portal",
  ai: "Found by the AI's web search",
  you: "Added on the Jobs page or from a link",
  import: "Imported",
};

function Sources({ sources }: { sources: SourceStats[] }) {
  return (
    <Stack gap="xs">
      <Title order={3}>Where jobs come from</Title>
      <Text c="dimmed" size="sm">
        Every job by where it was found. Sent counts postings given to the AI since the date shown,
        and Saved of sent how many of those became jobs.
      </Text>
      <Table.ScrollContainer minWidth={900}>
        <Table verticalSpacing="xs" striped>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Source</Table.Th>
              <Table.Th>Sent</Table.Th>
              <Table.Th>Saved of sent</Table.Th>
              <Table.Th>Jobs</Table.Th>
              <Table.Th>Open</Table.Th>
              <Table.Th>Median fit</Table.Th>
              <Table.Th>Best fit</Table.Th>
              <Table.Th>Applied</Table.Th>
              <Table.Th>Last found</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {sources.map((source) => (
              <Table.Tr key={source.name}>
                <Table.Td>
                  <Text size="sm">{source.name}</Text>
                  <Text size="xs" c="dimmed">
                    {KINDS[source.kind]}
                  </Text>
                </Table.Td>
                <Table.Td>
                  {source.sent === null ? (
                    "–"
                  ) : (
                    <>
                      {source.sent}
                      {source.sent_since && (
                        <Text size="xs" c="dimmed">
                          since {formatDate(source.sent_since)}
                        </Text>
                      )}
                    </>
                  )}
                </Table.Td>
                <Table.Td>
                  {source.sent === null
                    ? "–"
                    : `${source.saved_from_sent} (${rate(source.saved_from_sent, source.sent)})`}
                </Table.Td>
                <Table.Td>{source.saved.jobs}</Table.Td>
                <Table.Td>{source.saved.open}</Table.Td>
                <Table.Td>{source.saved.median_fit ?? "–"}</Table.Td>
                <Table.Td>
                  {source.saved.best_fit === null ? (
                    "–"
                  ) : (
                    <Fit score={source.saved.best_fit} label="Best fit" />
                  )}
                </Table.Td>
                <Table.Td>{source.saved.applied}</Table.Td>
                <Table.Td style={{ whiteSpace: "nowrap" }}>
                  {formatDate(source.saved.last_found_at) || "–"}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  );
}

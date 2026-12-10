import {
  Anchor,
  Avatar,
  Badge,
  Button,
  Card,
  Group,
  SegmentedControl,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { type Company, type CompanyDetail, useApi, useSend } from "../api";

export const companyPath = (key: string) => `/companies/${encodeURIComponent(key)}`;

const VIEWS = {
  all: { label: "All", show: (_: Company) => true },
  watched: { label: "Watched", show: (c: Company) => !!c.board_kind && !c.excluded },
  excluded: { label: "Excluded", show: (c: Company) => c.excluded },
  applied: { label: "Applied to", show: (c: Company) => c.applications > 0 },
};
type View = keyof typeof VIEWS;

export function Companies() {
  const { data: companies = [] } = useApi<Company[]>("/companies");
  const [view, setView] = useState<View>("all");
  const [search, setSearch] = useState("");
  const shown = companies.filter(
    (c) => VIEWS[view].show(c) && c.name.toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <Stack maw={1100}>
      <Title order={2}>Companies</Title>
      <Text c="dimmed" size="sm">
        Every company you saved or have a job from. Watched companies' career boards are read on
        every scout run, and the scout never saves jobs from excluded ones. See how each watched
        board does on the{" "}
        <Anchor component={Link} to="/statistics" inherit>
          Statistics
        </Anchor>{" "}
        page.
      </Text>
      <AddCompany />
      <Group>
        <SegmentedControl
          value={view}
          onChange={(value) => setView(value as View)}
          data={Object.entries(VIEWS).map(([value, v]) => ({
            value,
            label: `${v.label} (${companies.filter(v.show).length})`,
          }))}
        />
        <TextInput
          placeholder="Search companies"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
        />
      </Group>
      <Table.ScrollContainer minWidth={640}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Company</Table.Th>
              <Table.Th>Careers board</Table.Th>
              <Table.Th>Rating</Table.Th>
              <Table.Th>Jobs</Table.Th>
              <Table.Th>Open</Table.Th>
              <Table.Th>Applied</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((company) => (
              <Table.Tr key={company.key}>
                <Table.Td>
                  <Group gap="sm" wrap="nowrap">
                    <Logo company={company} size={28} />
                    <Anchor component={Link} to={companyPath(company.key)}>
                      {company.name}
                    </Anchor>
                    {company.excluded && (
                      <Badge color="red" variant="light" title={company.excluded_reason ?? ""}>
                        Excluded
                      </Badge>
                    )}
                  </Group>
                </Table.Td>
                <Table.Td>
                  <Text size="sm" c="dimmed">
                    {company.board_kind && `${company.board_kind}: ${company.board_slug}`}
                  </Text>
                </Table.Td>
                <Table.Td>{company.rating !== null && `${company.rating} / 5`}</Table.Td>
                <Table.Td>{company.jobs}</Table.Td>
                <Table.Td>{company.open_postings}</Table.Td>
                <Table.Td>{company.applications}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {shown.length === 0 && <Text c="dimmed">No companies here yet.</Text>}
    </Stack>
  );
}

// Drawn by the app from the website's icon; the initials until then.
export function Logo({ company, size }: { company: Company; size: number }) {
  return (
    <Avatar
      src={company.has_logo ? `/api${companyPath(company.key)}/logo` : null}
      alt=""
      size={size}
      radius="sm"
      name={company.name}
      color="initials"
    />
  );
}

function AddCompany() {
  const send = useSend<CompanyDetail>();
  const navigate = useNavigate();
  const [excluded, setExcluded] = useState(false);
  return (
    <Card withBorder>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const fields = Object.fromEntries(new FormData(form)) as Record<string, string>;
          const body = excluded
            ? { name: fields.name, excluded: true, excluded_reason: fields.excluded_reason }
            : { name: fields.name, ...(fields.board_url && { board_url: fields.board_url }) };
          send.mutate(
            { path: "/companies", body },
            { onSuccess: (company) => navigate(companyPath(company.key)) },
          );
        }}
      >
        <Group align="end">
          <TextInput name="name" label="Company" required />
          {excluded ? (
            <TextInput name="excluded_reason" label="Reason" flex={1} miw={200} />
          ) : (
            <TextInput
              name="board_url"
              label="Careers link to watch (optional)"
              description="Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable"
              placeholder="https://jobs.ashbyhq.com/company"
              type="url"
              flex={1}
              miw={200}
            />
          )}
          <Switch
            label="Exclude"
            mb={8}
            checked={excluded}
            onChange={(e) => setExcluded(e.currentTarget.checked)}
          />
          <Button type="submit" loading={send.isPending}>
            Add
          </Button>
        </Group>
      </form>
    </Card>
  );
}

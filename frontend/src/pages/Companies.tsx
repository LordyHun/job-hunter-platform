import { Button, Card, Group, Stack, Switch, Table, Text, TextInput, Title } from "@mantine/core";
import { useState } from "react";

import { type Company, useApi, useSend } from "../api";

export function Companies() {
  const { data: companies = [] } = useApi<Company[]>("/companies");
  return (
    <Stack maw={1000}>
      <Title order={2}>Companies</Title>
      <AddCompany />
      <CompanyTable
        title="Watched"
        about="New openings on their career boards are added to every scout run."
        companies={companies.filter((c) => !c.excluded)}
      />
      <CompanyTable
        title="Excluded"
        about="The scout never saves jobs from these."
        companies={companies.filter((c) => c.excluded)}
      />
    </Stack>
  );
}

function CompanyTable(props: { title: string; about: string; companies: Company[] }) {
  const send = useSend();
  return (
    <div>
      <Title order={3}>
        {props.title} ({props.companies.length})
      </Title>
      <Text c="dimmed" size="sm">
        {props.about}
      </Text>
      <Table>
        <Table.Tbody>
          {props.companies.map((company) => (
            <Table.Tr key={company.id}>
              <Table.Td>{company.name}</Table.Td>
              <Table.Td>
                <Text size="sm" c="dimmed">
                  {company.excluded
                    ? company.excluded_reason
                    : `${company.board_kind}: ${company.board_slug}`}
                </Text>
              </Table.Td>
              <Table.Td align="right">
                <Button
                  size="xs"
                  variant="subtle"
                  onClick={() =>
                    send.mutate({ path: `/companies/${company.id}`, method: "DELETE" })
                  }
                >
                  Remove
                </Button>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </div>
  );
}

function AddCompany() {
  const send = useSend();
  const [excluded, setExcluded] = useState(false);
  return (
    <Card withBorder>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const body = { ...Object.fromEntries(new FormData(form)), excluded };
          send.mutate({ path: "/companies", body }, { onSuccess: () => form.reset() });
        }}
      >
        <Group align="end">
          <TextInput name="name" label="Company" required />
          {excluded ? (
            <TextInput name="excluded_reason" label="Reason" flex={1} miw={200} />
          ) : (
            <TextInput
              name="board_url"
              label="Careers link (Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable)"
              placeholder="https://jobs.ashbyhq.com/company"
              type="url"
              required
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

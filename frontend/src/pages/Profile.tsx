import { Button, Loader, Select, Stack, Tabs, Text, Textarea, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";

import { type Account, useApi, useSend } from "../api";
import type { CvProfile } from "../cv";
import { ContactForm, Experience, ImportExport, SummaryForm, Templates } from "./CvProfile";

export function Profile({ account }: { account: Account }) {
  const { data: cv } = useApi<CvProfile>("/profile/cv");
  return (
    <Stack>
      <Title order={2}>Profile</Title>
      <Tabs defaultValue="preferences" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="preferences">Preferences</Tabs.Tab>
          <Tabs.Tab value="summary">Summary and skills</Tabs.Tab>
          <Tabs.Tab value="experience">Experience</Tabs.Tab>
          <Tabs.Tab value="templates">CV templates</Tabs.Tab>
          <Tabs.Tab value="contact">Contact details</Tabs.Tab>
          <Tabs.Tab value="import">Import and export</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="preferences" pt="md">
          <Preferences account={account} />
        </Tabs.Panel>
        {(["summary", "experience", "templates", "contact"] as const).map((tab) => (
          <Tabs.Panel key={tab} value={tab} pt="md">
            {!cv ? (
              <Loader />
            ) : !cv.exists && tab !== "summary" && tab !== "contact" ? (
              <Text>
                There is no detailed profile yet. Import one from cv-gen, or start with Summary and
                skills.
              </Text>
            ) : tab === "summary" ? (
              <SummaryForm key={JSON.stringify(cv.candidate)} profile={cv} />
            ) : tab === "experience" ? (
              <Experience profile={cv} />
            ) : tab === "templates" ? (
              <Templates profile={cv} />
            ) : (
              <ContactForm key={JSON.stringify(cv.contact)} profile={cv} />
            )}
          </Tabs.Panel>
        ))}
        <Tabs.Panel value="import" pt="md">
          {cv ? <ImportExport profile={cv} /> : <Loader />}
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

function Preferences({ account }: { account: Account }) {
  const send = useSend();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate(
          {
            path: "/account",
            method: "PUT",
            body: Object.fromEntries(new FormData(e.currentTarget)),
          },
          { onSuccess: () => notifications.show({ message: "Saved" }) },
        );
      }}
    >
      <Stack maw={900}>
        <Text c="dimmed">
          What you want and how you can be hired, added to every prompt with a summary of your
          experience. Leave out contact details: the AI visits web pages while it works.
        </Text>
        <Textarea
          name="profile"
          label="Preferences"
          defaultValue={account.profile}
          autosize
          minRows={10}
          maxRows={30}
        />
        <Select
          name="timezone"
          label="Timezone"
          data={[...new Set([account.timezone, "UTC", ...Intl.supportedValuesOf("timeZone")])]}
          defaultValue={account.timezone}
          allowDeselect={false}
          searchable
        />
        <Button type="submit" loading={send.isPending} w="fit-content">
          Save
        </Button>
      </Stack>
    </form>
  );
}

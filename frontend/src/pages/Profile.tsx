import { Button, Select, Stack, Text, Textarea, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";

import { type Account, useSend } from "../api";

export function Profile({ account }: { account: Account }) {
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
        <Title order={2}>Profile</Title>
        <Text c="dimmed">
          Added to every prompt. Leave out contact details: the AI visits web pages while it works.
        </Text>
        <Textarea
          name="profile"
          label="About you"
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

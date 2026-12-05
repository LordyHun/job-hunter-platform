import { Anchor, Badge, Button, Group, Paper, Stack, Text, Title } from "@mantine/core";
import { Link } from "react-router";

import { type AppNotification, useNotifications, useSend } from "../api";
import { formatTime, NOTIFICATION_KINDS } from "../labels";

export function Notifications() {
  const { data } = useNotifications();
  const send = useSend();
  const items = data?.items ?? [];

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Notifications</Title>
        {!!data?.unread && (
          <Button
            variant="light"
            loading={send.isPending}
            onClick={() => send.mutate({ path: "/notifications/read-all" })}
          >
            Mark all read
          </Button>
        )}
      </Group>
      {data && !items.length && (
        <Text c="dimmed">
          Nothing yet. Failed runs, new jobs, a plan limit nearly used and follow-up dates show up
          here.
        </Text>
      )}
      {items.map((item) => (
        <Item key={item.id} item={item} />
      ))}
    </Stack>
  );
}

function target(item: AppNotification): { to: string; label: string } | null {
  if (item.job_id !== null) return { to: `/jobs/${item.job_id}`, label: "Open job" };
  if (item.kind === "new_jobs") return { to: "/", label: "Open jobs" };
  if (item.run_id !== null) return { to: `/runs?run=${item.run_id}`, label: "Open run" };
  return null;
}

function Item({ item }: { item: AppNotification }) {
  const send = useSend();
  const unread = item.read_at === null;
  const kind = NOTIFICATION_KINDS[item.kind];
  const link = target(item);
  const markRead = () => {
    if (unread) send.mutate({ path: `/notifications/${item.id}/read` });
  };

  return (
    <Paper withBorder p="sm" bg={unread ? "var(--mantine-color-default-hover)" : undefined}>
      <Stack gap={4}>
        <Group gap="xs">
          <Badge color={kind.color} variant={unread ? "filled" : "light"} miw="max-content">
            {kind.label}
          </Badge>
          <Text fw={unread ? 700 : 400} flex={1}>
            {item.title}
          </Text>
          <Text size="sm" c="dimmed">
            {formatTime(item.created_at)}
          </Text>
        </Group>
        {item.body && (
          <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
            {item.body}
          </Text>
        )}
        <Group gap="md">
          {link && (
            <Anchor component={Link} to={link.to} size="sm" onClick={markRead}>
              {link.label}
            </Anchor>
          )}
          {unread ? (
            <Anchor component="button" size="sm" onClick={markRead}>
              Mark read
            </Anchor>
          ) : (
            <Text size="sm" c="dimmed">
              Read {formatTime(item.read_at)}
            </Text>
          )}
        </Group>
      </Stack>
    </Paper>
  );
}

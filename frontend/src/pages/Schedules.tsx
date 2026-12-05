import {
  Button,
  Card,
  Group,
  Modal,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";

import { type Prompt, type Schedule, useApi, useSend } from "../api";
import { formatTime, PROVIDERS } from "../labels";

// Off the hour, because the job feeds ask for that.
const DAILY = "17 8 * * *";
const TIMINGS = [
  { value: DAILY, label: "Every day at 08:17" },
  { value: "17 8 * * 1-5", label: "Weekdays at 08:17" },
  { value: "17 8,18 * * *", label: "Every day at 08:17 and 18:17" },
  { value: "17 8 * * 1", label: "Mondays at 08:17" },
  { value: "custom", label: "Custom" },
];

export function Schedules() {
  const { data: schedules = [] } = useApi<Schedule[]>("/schedules");
  const { data: prompts = [] } = useApi<Prompt[]>("/prompts");
  const [editing, setEditing] = useState<Schedule | "new" | null>(null);
  const send = useSend();

  return (
    <Stack maw={900}>
      <Group justify="space-between">
        <Title order={2}>Schedules</Title>
        <Button onClick={() => setEditing("new")} disabled={!prompts.length}>
          New schedule
        </Button>
      </Group>
      {!prompts.length && <Text c="dimmed">Create a prompt first.</Text>}
      {schedules.map((schedule) => {
        const { id, next_run_at, ...fields } = schedule;
        const path = `/schedules/${id}`;
        return (
          <Card key={id} withBorder>
            <Group justify="space-between">
              <div>
                <Text fw={600}>{prompts.find((p) => p.id === schedule.prompt_id)?.name}</Text>
                <Text size="sm" c="dimmed">
                  {[PROVIDERS[schedule.provider], schedule.model].filter(Boolean).join(" ")}.{" "}
                  {schedule.enabled ? `Next run: ${formatTime(next_run_at)}` : "Paused"}
                </Text>
              </div>
              <Group>
                <Switch
                  label="On"
                  checked={schedule.enabled}
                  onChange={(e) =>
                    send.mutate({
                      path,
                      method: "PUT",
                      body: { ...fields, enabled: e.currentTarget.checked },
                    })
                  }
                />
                <Button variant="default" onClick={() => setEditing(schedule)}>
                  Edit
                </Button>
                <Button
                  onClick={() =>
                    send.mutate(
                      { path: `${path}/run` },
                      {
                        onSuccess: () =>
                          notifications.show({ message: "Queued. Follow it on the Runs page." }),
                      },
                    )
                  }
                >
                  Run now
                </Button>
              </Group>
            </Group>
          </Card>
        );
      })}
      <Modal opened={editing !== null} onClose={() => setEditing(null)} title="Schedule">
        <ScheduleForm
          schedule={editing === "new" ? null : editing}
          prompts={prompts}
          onDone={() => setEditing(null)}
        />
      </Modal>
    </Stack>
  );
}

function ScheduleForm({
  schedule,
  prompts,
  onDone,
}: {
  schedule: Schedule | null;
  prompts: Prompt[];
  onDone: () => void;
}) {
  const send = useSend();
  const preset = TIMINGS.find((t) => t.value === schedule?.cron)?.value;
  const [timing, setTiming] = useState(schedule ? (preset ?? "custom") : DAILY);
  const path = schedule ? `/schedules/${schedule.id}` : "/schedules";

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const form = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
        const body = {
          prompt_id: Number(form.prompt_id),
          provider: form.provider,
          model: form.model || null,
          cron: timing === "custom" ? form.cron : timing,
          enabled: schedule?.enabled ?? true,
        };
        send.mutate({ path, method: schedule ? "PUT" : "POST", body }, { onSuccess: onDone });
      }}
    >
      <Stack>
        <Select
          name="prompt_id"
          label="Prompt"
          data={prompts.map((p) => ({ value: String(p.id), label: p.name }))}
          defaultValue={String(schedule?.prompt_id ?? prompts[0]?.id)}
          allowDeselect={false}
        />
        <Select
          name="provider"
          label="AI subscription"
          data={Object.entries(PROVIDERS).map(([value, label]) => ({ value, label }))}
          defaultValue={schedule?.provider ?? "claude"}
          allowDeselect={false}
        />
        <TextInput
          name="model"
          label="Model"
          description="Leave empty for the default. For Claude, sonnet or haiku use less of your plan than opus."
          defaultValue={schedule?.model ?? ""}
        />
        <Select
          label="When"
          data={TIMINGS}
          value={timing}
          onChange={(value) => value && setTiming(value)}
          allowDeselect={false}
        />
        {timing === "custom" && (
          <TextInput
            name="cron"
            label="Custom timing (cron)"
            description="Minute, hour, day, month, weekday. 17 */6 * * * is every six hours."
            defaultValue={schedule?.cron ?? "17 */6 * * *"}
          />
        )}
        <Group>
          <Button type="submit" loading={send.isPending}>
            Save
          </Button>
          {schedule && (
            <Button
              variant="subtle"
              color="red"
              onClick={() => send.mutate({ path, method: "DELETE" }, { onSuccess: onDone })}
            >
              Delete
            </Button>
          )}
        </Group>
      </Stack>
    </form>
  );
}

import { Anchor, Button, Group, Menu, Stack, Text } from "@mantine/core";
import { useDidUpdate } from "@mantine/hooks";
import { Fragment } from "react";
import { Link } from "react-router";

import { isActive, isForOneJob, type Prompt, queryClient, useApi, useRuns, useSend } from "./api";
import { formatDate, formatTime, limitName, PROVIDERS } from "./labels";

export function RunScout() {
  const { data: prompts = [] } = useApi<Prompt[]>("/prompts");
  const { data: allRuns = [] } = useRuns();
  const runs = allRuns.filter((run) => !isForOneJob(run));
  const send = useSend();
  const active = runs.find(isActive);
  const busy = !!active || send.isPending;
  const scout = runs.find((run) => run.provider in PROVIDERS && !isActive(run));
  const check = runs.find((run) => run.provider === "posting check" && !isActive(run));
  const usage = scout?.usage_after;
  const short = usage?.short_limit;

  // Shows what changed as soon as a run finishes, including one that read a single job.
  const anyActive = allRuns.some(isActive);
  useDidUpdate(() => {
    if (!anyActive) {
      queryClient.invalidateQueries({ queryKey: ["/jobs"] });
      queryClient.invalidateQueries({ queryKey: ["/notifications"] });
    }
  }, [anyActive]);

  return (
    <Stack gap="xs">
      <Group>
        <Menu>
          <Menu.Target>
            <Button disabled={busy}>
              {active && active.provider in PROVIDERS ? "Scout is running…" : "Run scout now"}
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            {prompts.map((prompt) => (
              <Fragment key={prompt.id}>
                <Menu.Label>{prompt.name}</Menu.Label>
                {Object.entries(PROVIDERS).map(([provider, label]) => (
                  <Menu.Item
                    key={provider}
                    onClick={() =>
                      send.mutate({ path: "/runs", body: { prompt_id: prompt.id, provider } })
                    }
                  >
                    Use {label}
                  </Menu.Item>
                ))}
              </Fragment>
            ))}
            {!prompts.length && (
              <Menu.Item component={Link} to="/prompts">
                Create a prompt first
              </Menu.Item>
            )}
          </Menu.Dropdown>
        </Menu>
        <Button
          variant="default"
          disabled={busy}
          onClick={() => send.mutate({ path: "/posting-checks" })}
        >
          {active?.provider === "posting check" ? "Checking postings…" : "Check postings"}
        </Button>
        <Anchor component={Link} to="/runs" size="sm">
          All runs
        </Anchor>
      </Group>
      {active && (
        <Text size="sm" c="dimmed">
          This can take a few minutes. The list updates when it finishes.
        </Text>
      )}
      {!active && scout && (
        <Text size="sm" c={scout.status === "failed" ? "red" : "dimmed"}>
          Last scout: {formatTime(scout.finished_at)}.{" "}
          {scout.status === "failed" ? "It failed." : `New jobs: ${scout.jobs_new}.`}
          {usage &&
            ` ${PROVIDERS[scout.provider as keyof typeof PROVIDERS]} ${limitName(
              usage.window_minutes,
            )}: ${usage.used_percent}% used, resets ${formatDate(usage.resets_at)}.`}
          {short &&
            ` ${limitName(short.window_minutes)}: ${short.used_percent}% used, resets ${formatTime(short.resets_at)}.`}
        </Text>
      )}
      {!active && check && (
        <Text size="sm" c={check.status === "failed" ? "red" : "dimmed"}>
          Last check: {formatTime(check.finished_at)}.{" "}
          {check.status === "failed" ? "It failed." : check.summary}
        </Text>
      )}
    </Stack>
  );
}

import { Button, Group, Popover, Select, Stack, Text } from "@mantine/core";
import { useDisclosure, useLocalStorage } from "@mantine/hooks";

import { type JobDetail, type Prompt, useApi, useSend } from "./api";
import { PROVIDERS } from "./labels";

// Which AI reads a job, and which prompt's criteria it judges fit by. "" means the profile only.
export type ReadOptions = { provider: string; prompt_id: number | null };

const PROFILE_ONLY = "";

// The last choice is kept in the browser and offered again next time.
export function useReadOptions() {
  const { data: prompts = [] } = useApi<Prompt[]>("/prompts");
  const [provider, setProvider] = useLocalStorage({ key: "read-provider", defaultValue: "codex" });
  const [promptId, setPromptId] = useLocalStorage<string | null>({
    key: "read-prompt",
    defaultValue: null,
  });
  const known = prompts.some((p) => String(p.id) === promptId);
  // Until one is chosen, the first prompt's criteria are used, if there is one.
  const chosen = promptId === PROFILE_ONLY ? PROFILE_ONLY : known ? promptId : prompts[0]?.id;
  const options: ReadOptions = {
    provider,
    prompt_id: chosen ? Number(chosen) : null,
  };
  const fields = (
    <Group grow align="start">
      <Select
        label="AI"
        data={Object.entries(PROVIDERS).map(([value, label]) => ({ value, label }))}
        value={provider}
        onChange={(value) => value && setProvider(value)}
        allowDeselect={false}
      />
      <Select
        label="Judge fit by"
        data={[
          ...prompts.map((p) => ({ value: String(p.id), label: `${p.name} and your profile` })),
          { value: PROFILE_ONLY, label: "Your profile only" },
        ]}
        value={chosen === undefined ? PROFILE_ONLY : String(chosen)}
        onChange={(value) => setPromptId(value)}
        allowDeselect={false}
      />
    </Group>
  );
  return { options, fields };
}

// Reads a saved job's posting again: fills in and improves its facts, and scores it.
export function ReadWithAi({ job }: { job: JobDetail }) {
  const send = useSend();
  const [opened, { toggle, close }] = useDisclosure(false);
  const { options, fields } = useReadOptions();
  if (!job.url && !job.posting_text) return null;
  return (
    <Popover opened={opened} onChange={close} position="bottom-end" withArrow trapFocus>
      <Popover.Target>
        <Button variant="default" onClick={toggle} loading={job.reading} disabled={job.reading}>
          Read with AI
        </Button>
      </Popover.Target>
      <Popover.Dropdown maw={420}>
        <Stack gap="xs">
          <Text size="sm">
            The AI reads the posting, or the text you pasted, fills in its pay, remote rules,
            contract, level and requirements, and scores how well it fits you. It replaces a saved
            fact only when it can quote the posting, and the timeline shows what changed.
          </Text>
          {fields}
          <Button
            loading={send.isPending}
            onClick={() =>
              send.mutate({ path: `/jobs/${job.id}/read`, body: options }, { onSuccess: close })
            }
          >
            Read and score
          </Button>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

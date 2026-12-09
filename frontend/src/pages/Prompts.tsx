import {
  Accordion,
  Alert,
  Button,
  Group,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import { useState } from "react";

import { type Prompt, useApi, useSend } from "../api";

export function Prompts() {
  const { data: prompts = [] } = useApi<Prompt[]>("/prompts");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Stack maw={900}>
      <Title order={2}>Prompts</Title>
      <Text c="dimmed">
        Describe the jobs you want. Your profile, excluded companies, known jobs and the output
        format are added automatically.
      </Text>
      <Accordion variant="separated" value={open} onChange={setOpen}>
        {[...prompts, null].map((prompt) => (
          <Accordion.Item key={prompt?.id ?? "new"} value={String(prompt?.id ?? "new")}>
            <Accordion.Control>{prompt?.name ?? "New prompt"}</Accordion.Control>
            <Accordion.Panel>
              <PromptForm key={prompts.length} prompt={prompt} onSaved={() => setOpen(null)} />
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Stack>
  );
}

// The app scores jobs itself: the AI gives a profile fit from experience, skills and seniority
// only, and pay fit is worked out from the advertised pay. A prompt that sets its own weighting
// or a pay score contradicts that.
function scoringConflict(text: string): string | null {
  if (/pay[ -]?fit/i.test(text)) {
    return "This prompt mentions a pay fit.";
  }
  const weighted = text.split("\n").some((line) => (line.match(/\d{1,3}\s?%/g) ?? []).length >= 2);
  if (weighted && /scor|weight/i.test(text)) {
    return "This prompt seems to set a score weighting.";
  }
  if (/\d{1,3}\s?\/\s?100/.test(text)) {
    return "This prompt seems to give scores out of 100.";
  }
  return null;
}

function PromptForm({ prompt, onSaved }: { prompt: Prompt | null; onSaved: () => void }) {
  const send = useSend();
  const [conflict, setConflict] = useState(() => scoringConflict(prompt?.body ?? ""));
  const path = prompt ? `/prompts/${prompt.id}` : "/prompts";
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const body = Object.fromEntries(new FormData(e.currentTarget));
        send.mutate({ path, method: prompt ? "PUT" : "POST", body }, { onSuccess: onSaved });
      }}
    >
      <Stack>
        <TextInput name="name" label="Name" defaultValue={prompt?.name} required />
        <Textarea
          name="body"
          label="What to look for"
          defaultValue={prompt?.body}
          autosize
          minRows={8}
          maxRows={30}
          required
          onChange={(e) => setConflict(scoringConflict(e.currentTarget.value))}
        />
        {conflict && (
          <Alert color="yellow" p="xs">
            {conflict} The app scores jobs itself: the AI's profile fit covers only experience,
            skills and seniority, and pay fit is worked out from the advertised pay against the
            minimum and target on the Profile page. Describe what matters in a role instead of
            weights, so the two instructions don't contradict each other.
          </Alert>
        )}
        <TextInput
          name="feed_keywords"
          label="Feed keywords"
          description="Comma-separated, up to three. Job feeds and watched companies are searched for these. Leave empty to skip them."
          defaultValue={prompt?.feed_keywords}
          placeholder="python, fastapi"
        />
        <TextInput
          name="remote_from"
          label="Remote from"
          description="Comma-separated countries an employer can hire you in, usually where you are registered for tax, not where you happen to be. Postings from feeds and watched companies that clearly aren't remote, or are remote only from other places, are left out before the AI sees them. Leave empty to keep them all."
          defaultValue={prompt?.remote_from}
          placeholder="Portugal"
        />
        <Group>
          <Button type="submit" loading={send.isPending}>
            Save
          </Button>
          {prompt && (
            <Button
              variant="subtle"
              color="red"
              onClick={() =>
                confirm(`Delete "${prompt.name}" and its schedules?`) &&
                send.mutate({ path, method: "DELETE" })
              }
            >
              Delete
            </Button>
          )}
        </Group>
      </Stack>
    </form>
  );
}

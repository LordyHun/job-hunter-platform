import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Collapse,
  Group,
  Loader,
  Select,
  Stack,
  Text,
  Textarea,
  Title,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useState } from "react";
import { Link } from "react-router";

import { useApi, useSend } from "../api";
import type { CvProfile, Selection, TailoredCv } from "../cv";
import { formatTime, PROVIDERS } from "../labels";
import { SelectionEditor } from "../SelectionEditor";
import { StyleFields } from "./CvProfile";

const busy = (cv: TailoredCv) => cv.status === "queued" || cv.status === "running";

export function TailoredCvs({ jobId }: { jobId: number }) {
  const { data: profile } = useApi<CvProfile>("/profile/cv");
  const { data: cvs } = useApi<TailoredCv[]>(`/jobs/${jobId}/cvs`, (list) =>
    list?.some(busy) ? 5000 : false,
  );
  if (!profile || !cvs) return <Loader />;
  return (
    <Card withBorder>
      <Stack>
        <Title order={4}>Tailored CV</Title>
        {!profile.exists || profile.templates.length === 0 ? (
          <Text c="dimmed">
            Add your detailed profile and a CV template on the{" "}
            <Anchor component={Link} to="/profile">
              Profile page
            </Anchor>{" "}
            first.
          </Text>
        ) : (
          <NewCv jobId={jobId} profile={profile} />
        )}
        {cvs.map((cv) => (
          // Its picks arrive when the run finishes, so the card starts afresh then.
          <CvCard key={`${cv.id}-${cv.status}`} jobId={jobId} cv={cv} profile={profile} />
        ))}
      </Stack>
    </Card>
  );
}

function NewCv({ jobId, profile }: { jobId: number; profile: CvProfile }) {
  const send = useSend();
  const [paste, { toggle }] = useDisclosure(false);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
        send.mutate({
          path: `/jobs/${jobId}/cvs`,
          body: {
            template: f.template,
            provider: f.provider,
            posting_text: f.posting_text || null,
          },
        });
      }}
    >
      <Stack gap="xs">
        <Text size="sm" c="dimmed">
          The AI picks and orders your prepared highlights and bullet points for this posting. It
          writes nothing new, and you can change its picks before making the PDF.
        </Text>
        <Group align="end">
          <Select
            name="template"
            label="Start from"
            data={profile.templates.map((t) => ({
              value: t.name,
              label: `${t.name}: ${t.selection.role}`,
            }))}
            defaultValue={profile.templates[0]?.name}
            allowDeselect={false}
          />
          <Select
            name="provider"
            label="AI"
            data={Object.entries(PROVIDERS).map(([value, label]) => ({ value, label }))}
            defaultValue="codex"
            allowDeselect={false}
          />
          <Button type="submit" loading={send.isPending}>
            Tailor CV
          </Button>
        </Group>
        <Anchor component="button" type="button" size="sm" onClick={toggle} w="fit-content">
          {paste ? "Use the saved posting or its page" : "Paste the posting's text instead"}
        </Anchor>
        {/* Unmounted when closed, so a hidden paste is never sent. */}
        <Collapse expanded={paste} keepMounted={false}>
          <Textarea
            name="posting_text"
            label="The posting's text"
            description="Needed when the posting's page can't be read, for example when it needs a browser"
            autosize
            minRows={4}
            maxRows={15}
          />
        </Collapse>
      </Stack>
    </form>
  );
}

const STATUS = {
  queued: { label: "Waiting", color: "gray" },
  running: { label: "Picking", color: "blue" },
  failed: { label: "Failed", color: "red" },
  succeeded: { label: "Picked", color: "green" },
};

function CvCard({ jobId, cv, profile }: { jobId: number; cv: TailoredCv; profile: CvProfile }) {
  const send = useSend();
  const path = `/jobs/${jobId}/cvs/${cv.id}`;
  const [selection, setSelection] = useState<Selection>(cv.selection);
  const [style, setStyle] = useState({ style: cv.style, compact: cv.compact });
  const [editing, { toggle }] = useDisclosure(false);
  const changed =
    JSON.stringify(selection) !== JSON.stringify(cv.selection) ||
    style.style !== cv.style ||
    style.compact !== cv.compact;
  const status = STATUS[cv.status];

  return (
    <Card withBorder padding="sm">
      <Stack gap="xs">
        <Group justify="space-between">
          <Group gap="xs">
            <Badge color={status.color}>{status.label}</Badge>
            <Text size="sm">
              From {cv.template}, {formatTime(cv.created_at)}
            </Text>
            {busy(cv) && <Loader size="xs" />}
          </Group>
          <Group gap="xs">
            {cv.run_id && (
              <Anchor component={Link} to={`/runs?run=${cv.run_id}`} size="sm">
                Run
              </Anchor>
            )}
            <Button
              size="compact-xs"
              variant="subtle"
              color="red"
              onClick={() => send.mutate({ path, method: "DELETE" })}
            >
              Delete
            </Button>
          </Group>
        </Group>
        {cv.status === "failed" && (
          <Text size="sm" c="red">
            Open the run to see why. You can paste the posting and try again.
          </Text>
        )}
        {cv.ai_note && (
          <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
            {cv.ai_note}
          </Text>
        )}
        {cv.warnings.length > 0 && (
          <Alert color="yellow" p="xs">
            {cv.warnings.map((w) => (
              <Text key={w} size="sm">
                {w}
              </Text>
            ))}
          </Alert>
        )}
        {cv.selection.pages && (
          <>
            <Group>
              <Button
                loading={send.isPending}
                disabled={changed}
                onClick={() => send.mutate({ path: `${path}/pdf` })}
              >
                {cv.pdf_made_at ? "Make the PDF again" : "Make PDF"}
              </Button>
              {cv.pdf_made_at && !changed && (
                <Anchor href={`/api${path}/pdf`} target="_blank">
                  Open the PDF ({formatTime(cv.pdf_made_at)})
                </Anchor>
              )}
              <Button variant="default" onClick={toggle}>
                {editing ? "Hide the picks" : "Change the picks"}
              </Button>
            </Group>
            {editing && (
              <Stack>
                <StyleFields
                  styles={profile.styles}
                  style={style.style}
                  compact={style.compact}
                  onChange={(s, compact) => setStyle({ style: s, compact })}
                />
                <SelectionEditor profile={profile} value={selection} onChange={setSelection} />
                <Group>
                  <Button
                    disabled={!changed}
                    loading={send.isPending}
                    onClick={() =>
                      send.mutate({ path, method: "PUT", body: { selection, ...style } })
                    }
                  >
                    Save the picks
                  </Button>
                  <Button
                    variant="subtle"
                    disabled={!changed}
                    onClick={() => {
                      setSelection(cv.selection);
                      setStyle({ style: cv.style, compact: cv.compact });
                    }}
                  >
                    Undo changes
                  </Button>
                </Group>
              </Stack>
            )}
          </>
        )}
      </Stack>
    </Card>
  );
}

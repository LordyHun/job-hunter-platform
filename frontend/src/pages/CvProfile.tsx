import {
  Accordion,
  Alert,
  Anchor,
  Button,
  Card,
  FileInput,
  Group,
  JsonInput,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";

import { ApiError, queryClient, useSend } from "../api";
import {
  type Candidate,
  type Contact,
  type CvJob,
  type CvProfile,
  commaList,
  type Item,
  moved,
  type SkillGroup,
  type Template,
  uniqueId,
} from "../cv";
import { Mover, SelectionEditor } from "../SelectionEditor";

const saved = () => notifications.show({ message: "Saved" });

export function ContactForm({ profile }: { profile: CvProfile }) {
  const send = useSend();
  const [contact, setContact] = useState<Contact>(profile.contact);
  const address =
    typeof contact.address === "string" ? { city: contact.address } : (contact.address ?? {});
  const links = contact.links ?? [];
  const field = (key: "name" | "email" | "phone", label: string) => (
    <TextInput
      label={label}
      value={contact[key] ?? ""}
      onChange={(e) => setContact({ ...contact, [key]: e.currentTarget.value })}
    />
  );
  return (
    <Stack maw={700}>
      <Alert color="gray">
        Only added to a CV when its PDF is made. Never sent to an AI, since the scout visits web
        pages while it works.
      </Alert>
      {field("name", "Name")}
      <Group grow>
        {field("email", "Email")}
        {field("phone", "Phone")}
      </Group>
      <Group grow>
        {["city", "country"].map((key) => (
          <TextInput
            key={key}
            label={key === "city" ? "City" : "Country"}
            value={address[key] ?? ""}
            onChange={(e) =>
              setContact({ ...contact, address: { ...address, [key]: e.currentTarget.value } })
            }
          />
        ))}
      </Group>
      <Text size="sm" fw={500}>
        Links
      </Text>
      {links.map((link, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: links have no ID, and a label can change
        <Group key={index} grow align="end">
          <TextInput
            label="Label"
            value={link.label}
            onChange={(e) => {
              const copy = [...links];
              copy[index] = { ...link, label: e.currentTarget.value };
              setContact({ ...contact, links: copy });
            }}
          />
          <TextInput
            label="Address"
            value={link.url}
            onChange={(e) => {
              const copy = [...links];
              copy[index] = { ...link, url: e.currentTarget.value };
              setContact({ ...contact, links: copy });
            }}
          />
          <Button
            variant="subtle"
            color="red"
            maw={90}
            onClick={() => setContact({ ...contact, links: links.filter((_, i) => i !== index) })}
          >
            Remove
          </Button>
        </Group>
      ))}
      <Group>
        <Button
          variant="default"
          size="xs"
          onClick={() => setContact({ ...contact, links: [...links, { label: "", url: "" }] })}
        >
          Add a link
        </Button>
      </Group>
      <Button
        w="fit-content"
        loading={send.isPending}
        onClick={() =>
          send.mutate(
            { path: "/profile/cv/contact", method: "PUT", body: { contact } },
            { onSuccess: saved },
          )
        }
      >
        Save contact details
      </Button>
    </Stack>
  );
}

// Fields with their own inputs here. Everything else in the candidate object (wording variants,
// education, the compact summary of earlier jobs) is edited as JSON.
const FORM_FIELDS = ["headline", "summary", "availability", "skills", "highlights"];

export function SummaryForm({ profile }: { profile: CvProfile }) {
  const send = useSend();
  const [candidate, setCandidate] = useState<Candidate>(profile.candidate);
  const rest = Object.fromEntries(
    Object.entries(candidate).filter(([key]) => !FORM_FIELDS.includes(key)),
  );
  const [json, setJson] = useState(JSON.stringify(rest, null, 2));
  const text = (key: "headline" | "summary" | "availability", label: string, long = false) => {
    const Input = long ? Textarea : TextInput;
    return (
      <Input
        label={label}
        autosize={long || undefined}
        minRows={long ? 3 : undefined}
        value={candidate[key] ?? ""}
        onChange={(e) => setCandidate({ ...candidate, [key]: e.currentTarget.value })}
      />
    );
  };
  const save = () => {
    let extra: Record<string, unknown>;
    try {
      extra = JSON.parse(json);
    } catch {
      notifications.show({ color: "red", message: "The JSON below isn't valid" });
      return;
    }
    const picked = Object.fromEntries(
      Object.entries(candidate).filter(([key]) => FORM_FIELDS.includes(key)),
    );
    const body = { candidate: { ...extra, ...picked } };
    if (!body.candidate.availability) delete body.candidate.availability;
    send.mutate({ path: "/profile/cv/candidate", method: "PUT", body }, { onSuccess: saved });
  };
  return (
    <Stack maw={900}>
      {text("headline", "Headline")}
      {text("summary", "Summary", true)}
      {text("availability", "Availability (optional)")}
      <SkillsEditor
        skills={candidate.skills ?? []}
        onChange={(skills) => setCandidate({ ...candidate, skills })}
      />
      <ItemsEditor
        title="Highlights about you"
        withSubtitle
        items={candidate.highlights ?? []}
        onChange={(highlights) => setCandidate({ ...candidate, highlights })}
      />
      <JsonInput
        label="Wording variants, education and the rest"
        description="headline_variants, summary_variants, skills_variants, education and compact_earlier_experience, as in cv-gen's main.json"
        value={json}
        onChange={setJson}
        autosize
        minRows={6}
        maxRows={30}
        validationError="Not valid JSON"
        formatOnBlur
      />
      <Button w="fit-content" loading={send.isPending} onClick={save}>
        Save summary
      </Button>
    </Stack>
  );
}

function SkillsEditor({
  skills,
  onChange,
}: {
  skills: SkillGroup[];
  onChange: (skills: SkillGroup[]) => void;
}) {
  const set = (index: number, group: SkillGroup) =>
    onChange(skills.map((g, i) => (i === index ? group : g)));
  return (
    <Stack gap="xs">
      <Text size="sm" fw={500}>
        Skills
      </Text>
      {skills.map((group, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: areas have no ID, and a name can change
        <Group key={index} align="end" wrap="nowrap">
          <TextInput
            label="Area"
            value={group.area}
            w={200}
            onChange={(e) => set(index, { ...group, area: e.currentTarget.value })}
          />
          <TextInput
            label="Skills, separated by commas"
            defaultValue={group.items.join(", ")}
            style={{ flex: 1 }}
            onBlur={(e) => set(index, { ...group, items: commaList(e.currentTarget.value) })}
          />
          <Mover onMove={(by) => onChange(moved(skills, index, by))} />
          <Button
            variant="subtle"
            color="red"
            onClick={() => onChange(skills.filter((_, i) => i !== index))}
          >
            Remove
          </Button>
        </Group>
      ))}
      <Group>
        <Button
          variant="default"
          size="xs"
          onClick={() => onChange([...skills, { area: "New area", items: [] }])}
        >
          Add a skill area
        </Button>
      </Group>
    </Stack>
  );
}

// Highlights and bullet points. An item's ID is made from its text when it is added and never
// changes, since templates and tailored CVs refer to it.
function ItemsEditor({
  title,
  items,
  onChange,
  withSubtitle = false,
}: {
  title: string;
  items: Item[];
  onChange: (items: Item[]) => void;
  withSubtitle?: boolean;
}) {
  const set = (index: number, item: Item) =>
    onChange(items.map((it, i) => (i === index ? item : it)));
  const [draft, setDraft] = useState("");
  return (
    <Stack gap="xs">
      <Text size="sm" fw={500}>
        {title}
      </Text>
      {items.map((item, index) => (
        <Card key={item.id} withBorder padding="xs">
          <Group justify="space-between" mb={4}>
            <Text size="xs" c="dimmed">
              ID: {item.id}
            </Text>
            <Group gap={4}>
              <Mover onMove={(by) => onChange(moved(items, index, by))} />
              <Button
                size="compact-xs"
                variant="subtle"
                color="red"
                onClick={() => onChange(items.filter((_, i) => i !== index))}
              >
                Delete
              </Button>
            </Group>
          </Group>
          {withSubtitle && (
            <TextInput
              placeholder="Subtitle"
              value={item.subtitle ?? ""}
              onChange={(e) => set(index, { ...item, subtitle: e.currentTarget.value })}
              mb={4}
            />
          )}
          <Textarea
            autosize
            minRows={1}
            value={item.text}
            onChange={(e) => set(index, { ...item, text: e.currentTarget.value })}
          />
          <TextInput
            mt={4}
            size="xs"
            placeholder="Tags, separated by commas"
            defaultValue={(item.tags ?? []).join(", ")}
            onBlur={(e) => set(index, { ...item, tags: commaList(e.currentTarget.value) })}
          />
        </Card>
      ))}
      <Group align="end">
        <TextInput
          style={{ flex: 1 }}
          placeholder={withSubtitle ? "Subtitle of a new highlight" : "Text of a new bullet point"}
          value={draft}
          onChange={(e) => setDraft(e.currentTarget.value)}
        />
        <Button
          variant="default"
          disabled={!draft.trim()}
          onClick={() => {
            const id = uniqueId(
              draft,
              items.map((i) => i.id),
            );
            const item = withSubtitle
              ? { id, subtitle: draft.trim(), text: "", tags: [] }
              : { id, text: draft.trim(), tags: [] };
            onChange([...items, item]);
            setDraft("");
          }}
        >
          Add
        </Button>
      </Group>
    </Stack>
  );
}

export function Experience({ profile }: { profile: CvProfile }) {
  const send = useSend();
  const slugs = profile.jobs.map((j) => j.slug);
  return (
    <Stack maw={1000}>
      <Text c="dimmed">
        Your past jobs, newest first. A hidden job never goes on a CV and isn't sent to an AI.
      </Text>
      <Accordion variant="separated" multiple>
        {profile.jobs.map((job, index) => (
          <Accordion.Item key={job.slug} value={job.slug}>
            <Accordion.Control>
              <Group justify="space-between" pr="md">
                <Text fw={500} c={job.hidden ? "dimmed" : undefined}>
                  {job.content.position}, {job.content.company}
                  {job.hidden && " (hidden)"}
                </Text>
                <Text size="sm" c="dimmed">
                  {job.content.duration.start} to {job.content.duration.end}
                </Text>
              </Group>
            </Accordion.Control>
            <Accordion.Panel>
              <JobForm
                slug={job.slug}
                hidden={job.hidden}
                job={job.content}
                onMove={(by) =>
                  send.mutate({
                    path: "/profile/cv/job-order",
                    method: "PUT",
                    body: moved(slugs, index, by),
                  })
                }
              />
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
      <NewJob taken={slugs} />
    </Stack>
  );
}

function JobForm({
  slug,
  hidden,
  job: stored,
  onMove,
}: {
  slug: string;
  hidden: boolean;
  job: CvJob;
  onMove: (by: -1 | 1) => void;
}) {
  const send = useSend();
  const [job, setJob] = useState<CvJob>(stored);
  const [isHidden, setHidden] = useState(hidden);
  const text = (key: "position" | "company" | "location" | "note", label: string) => (
    <TextInput
      label={label}
      value={(job[key] as string | undefined) ?? ""}
      onChange={(e) => setJob({ ...job, [key]: e.currentTarget.value })}
    />
  );
  const save = () => {
    const content = { ...job };
    if (!content.note) delete content.note;
    send.mutate(
      {
        path: `/profile/cv/jobs/${slug}`,
        method: "PUT",
        body: { slug, hidden: isHidden, content },
      },
      { onSuccess: saved },
    );
  };
  return (
    <Stack>
      <Group grow>
        {text("position", "Position")}
        {text("company", "Company")}
        {text("location", "Location")}
      </Group>
      <Group grow>
        <TextInput
          label="Start"
          value={job.duration.start}
          onChange={(e) =>
            setJob({ ...job, duration: { ...job.duration, start: e.currentTarget.value } })
          }
        />
        <TextInput
          label="End"
          value={job.duration.end}
          onChange={(e) =>
            setJob({ ...job, duration: { ...job.duration, end: e.currentTarget.value } })
          }
        />
        {text("note", "Note (optional)")}
      </Group>
      <TextInput
        label="Technologies, separated by commas"
        defaultValue={job.technologies.join(", ")}
        onBlur={(e) => setJob({ ...job, technologies: commaList(e.currentTarget.value) })}
      />
      <ItemsEditor
        title="Highlights"
        withSubtitle
        items={job.highlights}
        onChange={(highlights) => setJob({ ...job, highlights })}
      />
      <ItemsEditor
        title="Bullet points"
        items={job.bullet_points}
        onChange={(bullet_points) => setJob({ ...job, bullet_points })}
      />
      <Switch
        label="Hide from CVs and the AI"
        checked={isHidden}
        onChange={(e) => setHidden(e.currentTarget.checked)}
      />
      <Group justify="space-between">
        <Group>
          <Button loading={send.isPending} onClick={save}>
            Save job
          </Button>
          <Text size="sm" c="dimmed">
            Order:
          </Text>
          <Mover onMove={onMove} />
        </Group>
        <Button
          variant="subtle"
          color="red"
          onClick={() =>
            window.confirm(`Delete ${stored.position} at ${stored.company}?`) &&
            send.mutate({ path: `/profile/cv/jobs/${slug}`, method: "DELETE" })
          }
        >
          Delete job
        </Button>
      </Group>
    </Stack>
  );
}

function NewJob({ taken }: { taken: string[] }) {
  const send = useSend();
  return (
    <Card withBorder>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = Object.fromEntries(new FormData(form)) as Record<string, string>;
          const slug = uniqueId(f.company ?? "job", taken);
          const content: CvJob = {
            position: f.position ?? "",
            company: f.company ?? "",
            location: f.location ?? "",
            duration: { start: f.start ?? "", end: f.end ?? "" },
            technologies: [],
            highlights: [],
            bullet_points: [],
          };
          send.mutate(
            { path: `/profile/cv/jobs/${slug}`, method: "PUT", body: { slug, content } },
            { onSuccess: () => form.reset() },
          );
        }}
      >
        <Stack gap="xs">
          <Text fw={500}>Add a job</Text>
          <Group grow>
            <TextInput name="position" label="Position" required />
            <TextInput name="company" label="Company" required />
            <TextInput name="location" label="Location" required />
          </Group>
          <Group grow align="end">
            <TextInput name="start" label="Start" placeholder="Mar 2022" required />
            <TextInput name="end" label="End" placeholder="Present" required />
            <Button type="submit" variant="default" loading={send.isPending}>
              Add job
            </Button>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}

export function Templates({ profile }: { profile: CvProfile }) {
  const send = useSend();
  return (
    <Stack maw={1000}>
      <Text c="dimmed">
        Base CVs. Tailoring starts from one of these, and the AI only picks among your prepared
        items.
      </Text>
      <Accordion variant="separated">
        {profile.templates.map((template) => (
          <Accordion.Item key={template.name} value={template.name}>
            <Accordion.Control>
              {template.name}: {template.selection.role}
            </Accordion.Control>
            <Accordion.Panel>
              <TemplateForm profile={profile} template={template} />
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
      <Button
        variant="default"
        w="fit-content"
        onClick={() => {
          const name = uniqueId(
            "new template",
            profile.templates.map((t) => t.name),
          );
          const selection = {
            role: profile.candidate.headline ?? "Engineer",
            variant: "general",
            pages: [
              { number: 1, highlights: [] },
              { number: 2, section_title: "Professional Experience", jobs: [] },
            ],
          };
          send.mutate({
            path: `/profile/cv/templates/${name}`,
            method: "PUT",
            body: { name, style: null, compact: false, selection },
          });
        }}
      >
        Add a template
      </Button>
    </Stack>
  );
}

export function StyleFields({
  styles,
  style,
  compact,
  onChange,
}: {
  styles: string[];
  style: string | null;
  compact: boolean;
  onChange: (style: string | null, compact: boolean) => void;
}) {
  return (
    <Group align="end">
      <Select
        label="Style"
        data={[{ value: "", label: "Plain" }, ...styles.map((s) => ({ value: s, label: s }))]}
        value={style ?? ""}
        onChange={(value) => onChange(value || null, compact)}
        allowDeselect={false}
      />
      <Switch
        label="Compact: summarize earlier experience"
        checked={compact}
        onChange={(e) => onChange(style, e.currentTarget.checked)}
        mb={8}
      />
    </Group>
  );
}

function TemplateForm({ profile, template }: { profile: CvProfile; template: Template }) {
  const send = useSend();
  const [draft, setDraft] = useState(template);
  return (
    <Stack>
      <Group align="end">
        <TextInput
          label="Name"
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.currentTarget.value })}
        />
        <StyleFields
          styles={profile.styles}
          style={draft.style}
          compact={draft.compact}
          onChange={(style, compact) => setDraft({ ...draft, style, compact })}
        />
      </Group>
      <SelectionEditor
        profile={profile}
        value={draft.selection}
        onChange={(selection) => setDraft({ ...draft, selection })}
      />
      <Group justify="space-between">
        <Group>
          <Button
            loading={send.isPending}
            onClick={() =>
              send.mutate(
                { path: `/profile/cv/templates/${template.name}`, method: "PUT", body: draft },
                { onSuccess: saved },
              )
            }
          >
            Save template
          </Button>
          <Anchor href={`/api/profile/cv/templates/${template.name}/pdf`} target="_blank">
            Preview the saved template as a PDF
          </Anchor>
        </Group>
        <Button
          variant="subtle"
          color="red"
          onClick={() =>
            window.confirm(`Delete the ${template.name} template?`) &&
            send.mutate({ path: `/profile/cv/templates/${template.name}`, method: "DELETE" })
          }
        >
          Delete template
        </Button>
      </Group>
    </Stack>
  );
}

type ImportResult = { saved: boolean; jobs: number; templates: string[]; notes: string[] };

export function ImportExport({ profile }: { profile: CvProfile }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const upload = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    try {
      const response = await fetch(`/api/profile/cv/import?dry_run=${dryRun}`, {
        method: "POST",
        headers: { "Content-Type": "application/zip" },
        body: file,
      });
      const data = await response.json();
      if (!response.ok) throw new ApiError(data.detail ?? "Import failed", response.status);
      setResult(data);
      if (!dryRun) {
        notifications.show({ message: "Imported" });
        queryClient.invalidateQueries();
      }
    } catch (error) {
      notifications.show({ color: "red", message: (error as Error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack maw={700}>
      <Text>
        Import a zip of cv-gen's data folder: main.json, jobs/ and roles/. Other files, such as
        generated PDFs and backups, are ignored. It replaces the whole profile here.
      </Text>
      <FileInput
        label="cv-gen folder as a zip"
        accept=".zip,application/zip"
        value={file}
        onChange={(f) => {
          setFile(f);
          setResult(null);
        }}
        clearable
      />
      <Group>
        <Button variant="default" disabled={!file} loading={busy} onClick={() => upload(true)}>
          Check it
        </Button>
        <Button
          color="red"
          disabled={!file || !result || result.saved}
          loading={busy}
          onClick={() => upload(false)}
        >
          Replace my profile with it
        </Button>
      </Group>
      {result && (
        <Alert color={result.saved ? "green" : "blue"}>
          {result.saved ? "Imported" : "Ready to import"}: {result.jobs} jobs and templates{" "}
          {result.templates.join(", ") || "none"}.
          {result.notes.map((note) => (
            <Text key={note} size="sm">
              {note}
            </Text>
          ))}
        </Alert>
      )}
      {profile.exists && (
        <Text>
          <Anchor href="/api/profile/cv/export">Download the profile as cv-gen files</Anchor>, which
          the cv-generator command can render.
        </Text>
      )}
    </Stack>
  );
}

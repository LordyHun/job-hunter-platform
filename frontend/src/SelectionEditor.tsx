import {
  ActionIcon,
  Button,
  Card,
  Checkbox,
  Group,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";

import {
  type CvProfile,
  EDUCATION_SECTIONS,
  type Item,
  moved,
  type Page,
  type PickedHighlight,
  type PickedJob,
  type Selection,
  variantNames,
} from "./cv";

// Picks and orders prepared items for a CV, as a cv-gen role file does. Used for templates and
// for the picks an AI made for one job. Nothing here changes any wording.
export function SelectionEditor({
  profile,
  value,
  onChange,
}: {
  profile: CvProfile;
  value: Selection;
  onChange: (selection: Selection) => void;
}) {
  const jobs = profile.jobs.filter((j) => !j.hidden);
  const setPage = (index: number, page: Page) =>
    onChange({ ...value, pages: value.pages.map((p, i) => (i === index ? page : p)) });
  const variants = ["general", ...variantNames(profile.candidate)];

  return (
    <Stack>
      <Group grow>
        <TextInput
          label="Role shown on the CV"
          value={value.role}
          onChange={(e) => onChange({ ...value, role: e.currentTarget.value })}
        />
        <Select
          label="Wording variant"
          description="Which headline, summary and skills wording to use"
          data={[...new Set([value.variant ?? "general", ...variants])]}
          value={value.variant ?? "general"}
          onChange={(variant) => onChange({ ...value, variant: variant ?? "general" })}
          allowDeselect={false}
        />
      </Group>
      {value.pages.map((page, index) =>
        index === 0 ? (
          <FirstPage
            key={page.number}
            profile={profile}
            page={page}
            onChange={(p) => setPage(index, p)}
          />
        ) : (
          <LaterPage
            key={page.number}
            jobs={jobs}
            page={page}
            onChange={(p) => setPage(index, p)}
            usedJobs={value.pages.flatMap((p) => (p.jobs ?? []).map((j) => j.id))}
          />
        ),
      )}
      <Group>
        <Button
          variant="default"
          size="xs"
          onClick={() =>
            onChange({
              ...value,
              pages: [
                ...value.pages,
                { number: value.pages.length + 1, section_title: "Experience", jobs: [] },
              ],
            })
          }
        >
          Add a page section
        </Button>
        {value.pages.length > 1 && (
          <Button
            variant="subtle"
            color="red"
            size="xs"
            onClick={() => onChange({ ...value, pages: value.pages.slice(0, -1) })}
          >
            Remove the last section
          </Button>
        )}
      </Group>
    </Stack>
  );
}

function FirstPage({
  profile,
  page,
  onChange,
}: {
  profile: CvProfile;
  page: Page;
  onChange: (page: Page) => void;
}) {
  const all: (PickedHighlight & { item: Item; from: string })[] = [
    ...(profile.candidate.highlights ?? []).map((item) => ({
      source: "candidate" as const,
      id: item.id,
      item,
      from: "You",
    })),
    ...profile.jobs
      .filter((j) => !j.hidden)
      .flatMap((job) =>
        job.content.highlights.map((item) => ({
          source: "job" as const,
          id: item.id,
          job_id: job.slug,
          item,
          from: job.content.company,
        })),
      ),
  ];
  const key = (h: PickedHighlight) => `${h.job_id ?? ""}/${h.id}`;
  const picked = page.highlights ?? [];
  const pickedKeys = picked.map(key);
  const ordered = [
    ...picked.flatMap((p) => all.filter((h) => key(h) === key(p))),
    ...all.filter((h) => !pickedKeys.includes(key(h))),
  ];
  const strip = ({ source, id, job_id }: PickedHighlight) =>
    job_id ? { source, id, job_id } : { source, id };

  return (
    <Card withBorder>
      <Stack gap="xs">
        <Title order={5}>Page 1: highlights</Title>
        {ordered.length === 0 && <Text c="dimmed">No highlights in the profile yet.</Text>}
        {ordered.map((h) => {
          const index = pickedKeys.indexOf(key(h));
          return (
            <PickRow
              key={key(h)}
              checked={index >= 0}
              label={`${h.item.subtitle ?? h.id} (${h.from})`}
              detail={h.item.text}
              onCheck={(on) =>
                onChange({
                  ...page,
                  highlights: on ? [...picked, strip(h)] : picked.filter((p) => key(p) !== key(h)),
                })
              }
              onMove={
                index >= 0
                  ? (by) => onChange({ ...page, highlights: moved(picked, index, by) })
                  : undefined
              }
            />
          );
        })}
        <Education page={page} onChange={onChange} />
      </Stack>
    </Card>
  );
}

function LaterPage({
  jobs,
  page,
  onChange,
  usedJobs,
}: {
  jobs: CvProfile["jobs"];
  page: Page;
  onChange: (page: Page) => void;
  usedJobs: string[];
}) {
  const picked = page.jobs ?? [];
  const setJob = (index: number, job: PickedJob) =>
    onChange({ ...page, jobs: picked.map((j, i) => (i === index ? job : j)) });
  const free = jobs.filter((j) => !usedJobs.includes(j.slug));

  return (
    <Card withBorder>
      <Stack gap="xs">
        <TextInput
          label={`Page ${page.number}: section title`}
          value={page.section_title ?? ""}
          onChange={(e) => onChange({ ...page, section_title: e.currentTarget.value })}
        />
        {picked.map((pickedJob, index) => {
          const job = jobs.find((j) => j.slug === pickedJob.id);
          if (!job) return null;
          const bullets = job.content.bullet_points;
          const ordered = [
            ...pickedJob.bullet_points.flatMap((id) => bullets.filter((b) => b.id === id)),
            ...bullets.filter((b) => !pickedJob.bullet_points.includes(b.id)),
          ];
          return (
            <Card key={pickedJob.id} withBorder padding="sm">
              <Group justify="space-between">
                <Text fw={600}>
                  {job.content.position}, {job.content.company}
                </Text>
                <Group gap={4}>
                  <Mover onMove={(by) => onChange({ ...page, jobs: moved(picked, index, by) })} />
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    color="red"
                    onClick={() =>
                      onChange({ ...page, jobs: picked.filter((_, i) => i !== index) })
                    }
                  >
                    Remove
                  </Button>
                </Group>
              </Group>
              {ordered.map((bullet) => {
                const at = pickedJob.bullet_points.indexOf(bullet.id);
                return (
                  <PickRow
                    key={bullet.id}
                    checked={at >= 0}
                    label={bullet.text}
                    onCheck={(on) =>
                      setJob(index, {
                        ...pickedJob,
                        bullet_points: on
                          ? [...pickedJob.bullet_points, bullet.id]
                          : pickedJob.bullet_points.filter((id) => id !== bullet.id),
                      })
                    }
                    onMove={
                      at >= 0
                        ? (by) =>
                            setJob(index, {
                              ...pickedJob,
                              bullet_points: moved(pickedJob.bullet_points, at, by),
                            })
                        : undefined
                    }
                  />
                );
              })}
            </Card>
          );
        })}
        {free.length > 0 && (
          <Select
            placeholder="Add a job to this section"
            data={free.map((j) => ({
              value: j.slug,
              label: `${j.content.position}, ${j.content.company}`,
            }))}
            value={null}
            onChange={(slug) =>
              slug && onChange({ ...page, jobs: [...picked, { id: slug, bullet_points: [] }] })
            }
          />
        )}
        <Education page={page} onChange={onChange} />
      </Stack>
    </Card>
  );
}

function Education({ page, onChange }: { page: Page; onChange: (page: Page) => void }) {
  return (
    <Checkbox.Group
      label="Education shown in this section"
      value={page.education_sections ?? []}
      onChange={(sections) =>
        onChange({
          ...page,
          education_sections: EDUCATION_SECTIONS.filter((s) => sections.includes(s)),
        })
      }
    >
      <Group mt={4}>
        {EDUCATION_SECTIONS.map((s) => (
          <Checkbox key={s} value={s} label={s[0]?.toUpperCase() + s.slice(1)} />
        ))}
      </Group>
    </Checkbox.Group>
  );
}

function PickRow({
  checked,
  label,
  detail,
  onCheck,
  onMove,
}: {
  checked: boolean;
  label: string;
  detail?: string;
  onCheck: (on: boolean) => void;
  onMove?: (by: -1 | 1) => void;
}) {
  return (
    <Group justify="space-between" wrap="nowrap" align="start">
      <Checkbox
        checked={checked}
        onChange={(e) => onCheck(e.currentTarget.checked)}
        label={label}
        description={detail}
        styles={{ label: { opacity: checked ? 1 : 0.6 } }}
      />
      {onMove && <Mover onMove={onMove} />}
    </Group>
  );
}

export function Mover({ onMove }: { onMove: (by: -1 | 1) => void }) {
  return (
    <Group gap={2} wrap="nowrap">
      <ActionIcon variant="subtle" size="sm" aria-label="Move up" onClick={() => onMove(-1)}>
        ↑
      </ActionIcon>
      <ActionIcon variant="subtle" size="sm" aria-label="Move down" onClick={() => onMove(1)}>
        ↓
      </ActionIcon>
    </Group>
  );
}

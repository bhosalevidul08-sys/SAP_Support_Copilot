import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { getJson, postJson, putJson } from '../api/client'
import type { components } from '../api/schema'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import type { SourceTarget } from '../components/CitationChip'
import { ModuleTag } from '../components/ModuleTag'
import { toast } from '../components/ToastRegion'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { MarkdownPanes } from './MarkdownPanes'

type Candidate = components['schemas']['ProblemDetail']
type RecordRevision = components['schemas']['ProblemRecord']
type OpenSource = (target: SourceTarget, trigger: HTMLElement) => void

export function ProblemMeter({ label, value, explanation }: {
  label: string; value: number; explanation?: string
}) {
  const pct = Math.round(value * 100)
  return <span className="grid gap-1 text-xs" title={explanation}>
    <span className="flex justify-between gap-2"><span>{label}</span><span className="tabular-nums">{pct}%</span></span>
    <span role="meter" aria-label={label} aria-description={explanation}
      aria-valuemin={pct < 0 ? -100 : 0} aria-valuemax={100} aria-valuenow={pct}
      className="block h-1.5 overflow-hidden rounded bg-sheet-2">
      <span className="block h-full rounded bg-accent" style={{ width: Math.max(0, pct) + '%' }} />
    </span>
  </span>
}

function MarkdownActions({ id, content }: { id: string; content: string }) {
  return <>
    <Button onClick={async () => {
      try { await navigator.clipboard.writeText(content); toast('Markdown copied') }
      catch { toast('Markdown could not be copied', true) }
    }}>Copy markdown</Button>
    <Button onClick={() => {
      const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
      const link = document.createElement('a')
      link.href = url
      link.download = id + '.md'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }}>Download .md</Button>
  </>
}

function RecordEditor({ revision, onUpdate, onOpenSource, onDirtyChange }: {
  revision: RecordRevision
  onUpdate: (revision: RecordRevision) => void
  onOpenSource: OpenSource
  onDirtyChange: (dirty: boolean) => void
}) {
  const [content, setContent] = useState(revision.content_md)
  const [confirming, setConfirming] = useState(false)
  const params = { rid: revision.id }
  const save = useMutation({
    mutationFn: (value: string) => putJson('/api/problems/records/{rid}', { content_md: value }, { params }),
    onSuccess: result => { onUpdate(result); onDirtyChange(result.content_md !== content); toast('Problem record saved') },
    onError: () => toast('Problem record could not be saved', true),
  })
  const approve = useMutation({
    mutationFn: () => postJson('/api/problems/records/{rid}/approve', null, { params }),
    onSuccess: result => { onUpdate(result); toast('Problem record approved') },
    onError: () => toast('Problem record could not be approved', true),
  })
  const dirty = content !== revision.content_md
  const busy = save.isPending || approve.isPending
  const canSave = dirty && Boolean(content.trim()) && !busy
  const commit = () => { if (canSave) save.mutate(content) }
  const approved = revision.status === 'approved'
  return <section className="flex min-h-[25rem] flex-col gap-2" aria-label="Problem record editor">
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone={approved ? 'good' : 'stamp'}>{approved ? 'Record approved' : 'Candidate: not yet reviewed'}</Badge>
      <Button onClick={commit} disabled={!canSave}>{save.isPending ? 'Saving…' : 'Save'}</Button>
      <Button variant="primary" onClick={() => setConfirming(true)} disabled={approved || dirty || busy}>Approve</Button>
      <MarkdownActions id={revision.problem_id} content={content} />
    </div>
    {approved && <p className="text-xs text-ink-2">Saving an edit returns the record to draft.</p>}
    {dirty && <p role="status" className="text-xs text-ink-2">Unsaved changes</p>}
    <MarkdownPanes content={content} setContent={value => {
      setContent(value)
      onDirtyChange(value !== revision.content_md)
    }} onSave={commit} onOpenSource={onOpenSource} />
    {confirming && <ConfirmDialog subject="problem record"
      description="Approve the saved revision of this recurring-problem candidate."
      onCancel={() => setConfirming(false)} onConfirm={() => {
        setConfirming(false)
        approve.mutate()
      }} />}
  </section>
}

const componentBars = [
  ['size', 'Size', 'Member count, normalized across candidates. Weight 40%.'],
  ['effort', 'Synthetic effort', 'Total illustrative turnaround hours, normalized. Weight 30%.'],
  ['coverage_gap', 'SOP coverage gap', 'One minus normalized best-SOP similarity. Weight 20%.'],
  ['module_spread', 'Module spread', 'Normalized share outside the dominant module. Weight 10%.'],
] as const

export function ProblemDetail({ problem, onIncident, onDraftKb, onOpenSource, onDirtyChange }: {
  problem: Candidate
  onIncident: (id: string) => void
  onDraftKb: (id: string) => void
  onOpenSource: OpenSource
  onDirtyChange: (dirty: boolean) => void
}) {
  const [record, setRecord] = useState<RecordRevision | null>(null)
  const client = useQueryClient()
  const records = useQuery({
    queryKey: ['problem-records'],
    queryFn: ({ signal }) => getJson('/api/problems/records', { signal }),
  })
  const existing = records.data?.find(item => item.problem_id === problem.id)
  const updateRecord = (revision: RecordRevision) => {
    setRecord(revision)
    void client.invalidateQueries({ queryKey: ['problem-records'] })
  }
  const create = useMutation({
    mutationFn: () => postJson('/api/problems/{id}/record', null, { params: { id: problem.id } }),
    onSuccess: updateRecord,
    onError: () => toast('Problem record could not be opened', true),
  })
  return <article className="grid gap-4 rounded-xl border border-rule-2 bg-sheet p-4">
    <header className="grid gap-2">
      <span className="font-mono text-xs text-ink-2">{problem.id}</span>
      <h2 className="text-xl font-semibold">{problem.label}</h2>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <ModuleTag module={problem.dominant_module} /><span>{problem.size} incidents</span>
        {!record && (existing?.status === 'approved'
          ? <Badge tone="good">Record approved</Badge>
          : <Badge tone="stamp">Candidate: not yet reviewed</Badge>)}
      </div>
    </header>
    <section className="grid gap-2" aria-label="Priority formula">
      <ProblemMeter label="Priority score" value={problem.priority} />
      <div className="grid gap-2 sm:grid-cols-2">
        {componentBars.map(([key, label, explanation]) => <ProblemMeter key={key} label={label}
          value={problem.components[key]} explanation={explanation} />)}
      </div>
    </section>
    <section>
      <h3 className="font-semibold">Module distribution</h3>
      <div className="my-2 flex h-2 gap-px overflow-hidden rounded" aria-hidden="true">
        {problem.module_counts.map((item, index) => <span key={item.label}
          className={index === 0 ? 'bg-accent' : 'bg-rule-3'} style={{ flex: item.count }} />)}
      </div>
      <ul className="flex flex-wrap gap-2 text-xs">
        {problem.module_counts.map(item => <li key={item.label}><ModuleTag module={item.label} /> {item.count}</li>)}
      </ul>
    </section>
    <section className="grid gap-1">
      <h3 className="font-semibold">Probable root-cause themes</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {problem.themes.map(theme => <li key={theme.text}>{theme.text} ({theme.count})
          {theme.categories.length > 0 && <span className="text-ink-2"> · {theme.categories.join(', ')}</span>}</li>)}
      </ul>
    </section>
    <section className="grid gap-1">
      <h3 className="font-semibold">Representative incidents</h3>
      <div className="flex flex-wrap gap-2">{problem.representatives.map(id =>
        <Button key={id} onClick={() => onIncident(id)}><span className="font-mono">{id}</span></Button>)}</div>
    </section>
    <section className="grid gap-2 text-sm">
      <h3 className="font-semibold">Existing SOP coverage</h3>
      <p>{problem.best_sop.title} <Badge tone="accent">Draft SOP</Badge></p>
      <p className="font-mono text-xs">{problem.best_sop.sop_id}</p>
      <ProblemMeter label="Best SOP similarity" value={problem.best_sop_similarity} />
      {problem.is_gap && <p>No close SOP found.</p>}
    </section>
    <section className="grid gap-1 text-sm">
      <h3 className="font-semibold">Effort (synthetic hours)</h3>
      <p>{problem.total_hours.toLocaleString()} total · {problem.median_hours.toLocaleString()} median</p>
    </section>
    <div className="flex flex-wrap gap-2">
      {!record && <Button variant="primary" disabled={create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? 'Opening…' : existing ? 'Open problem record' : 'Create problem record'}
      </Button>}
      <Button onClick={() => onDraftKb(problem.medoid_id)}>Draft KB article from representative incident</Button>
      {!record && <MarkdownActions id={problem.id} content={existing?.content_md ?? problem.draft_md} />}
    </div>
    {record && <RecordEditor revision={record} onUpdate={updateRecord} onOpenSource={onOpenSource}
      onDirtyChange={onDirtyChange} />}
  </article>
}

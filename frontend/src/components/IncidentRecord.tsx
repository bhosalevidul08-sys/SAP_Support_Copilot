import type { GetResponse } from '../api/client'
import { Badge } from './Badge'

type Incident = GetResponse<'/api/incidents/{incident_id}'>

/** One labelled row of the record. Empty values are omitted, never blank. */
function Row({ label, children }: { label: string; children?: string | number | null }) {
  if (children === '' || children === null || children === undefined) return null
  return (
    <div className="grid grid-cols-[132px_1fr] gap-x-[10px] border-b border-rule
      py-[5px] last:border-b-0">
      <dt className="lab pt-[1px]">{label}</dt>
      <dd className="min-w-0 text-[13px] leading-[1.55]">{children}</dd>
    </div>
  )
}

/** A block of prose with its own pre-printed label. */
function Block({ label, text }: { label: string; text?: string }) {
  if (!text) return null
  return (
    <section className="mt-[12px]">
      <h3 className="lab border-b border-rule-3 pb-[3px]">{label}</h3>
      <p className="max-w-[72ch] pt-[6px] text-[13px] leading-[1.6]">{text}</p>
    </section>
  )
}

/** The incident in full, as the drawer and the explorer's detail panel show it. */
export function IncidentRecord({ incident }: { incident: Incident }) {
  return (
    <div>
      {incident.short_description ? (
        <h3 className="mb-[9px] text-[15px] font-semibold leading-[1.35]">
          {incident.short_description}
        </h3>
      ) : null}
      <div className="mb-[10px] flex flex-wrap items-center gap-[5px]">
        <Badge tone="canary">{incident.module}</Badge>
        <Badge>{incident.tier}</Badge>
        <Badge>{incident.source}</Badge>
        <Badge>{incident.split} split</Badge>
        {incident.priority ? <Badge tone="accent">{incident.priority}</Badge> : null}
      </div>
      <dl>
        <Row label="Support team">{incident.support_team}</Row>
        <Row label="Destination">{incident.destination}</Row>
        <Row label="Turnaround">
          {incident.turnaround_original
            && incident.turnaround_original !== `${incident.turnaround_hours} hours`
            ? `${incident.turnaround_hours} h — recorded as ${incident.turnaround_original}`
            : `${incident.turnaround_hours} h`}
        </Row>
        <Row label="Issue category">{incident.issue_category}</Row>
        <Row label="Root cause type">{incident.root_cause_category}</Row>
      </dl>
      {incident.message_code ? (
        <section className="mt-[12px] field px-[9px] py-[7px]">
          <div className="flex items-baseline gap-[8px]">
            <span className="break-all font-mono text-[15px] font-semibold">
              {incident.message_code}
            </span>
            <Badge tone="stamp">Unverified</Badge>
          </div>
          <p className="pt-[3px] text-[13px]">{incident.message_text}</p>
        </section>
      ) : null}
      {incident.sop_id ? (
        <p className="mt-[10px] text-[13px]">
          <span className="lab mr-[7px]">Linked SOP</span>
          <span className="font-mono">{incident.sop_id}</span>
          <span className="text-ink-2"> — {incident.sop_title}</span>
        </p>
      ) : null}
      <Block label="Description" text={incident.description} />
      <Block label="Likely root cause" text={incident.likely_root_cause} />
      <Block label="Resolution" text={incident.resolution} />
      <Block label="Solution summary" text={incident.solution_summary} />
    </div>
  )
}

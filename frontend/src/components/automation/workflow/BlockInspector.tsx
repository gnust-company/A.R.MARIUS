// The settings of the block chosen on the canvas (spec 006 T036).
//
// Each kind of block shows only what it has: an Agent block the same place, model, skills and
// prompt a Basic automation has; a Condition its test; an Extract its mode. A prompt or template
// turns each `{{name}}` into an input port, so the panel lists them with where each is wired
// from, and offers the names the other blocks put out, to insert where the cursor is.

import { useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Trash2 } from 'lucide-react'

import RuntimeOptionFields from '@/components/RuntimeOptionFields'
import RuntimePicker from '@/components/agent/RuntimePicker'
import SkillChips from '@/components/skills/SkillChips'
import type { RuntimeOffer } from '@/hooks/use-runtime-offer'
import {
  KEY_PATTERN,
  isReservedRoute,
  MAX_JOIN_INPUTS,
  inPorts,
  outPorts,
  type WorkflowBlock,
  type WorkflowGraph,
} from '@/lib/workflowPorts'
import type { Skill } from '@/store/appStore'
import { cn } from '@/lib/utils'

import { machineOf } from '@/lib/runtimeChoice'

import { BLOCK_ICON, promptVariables } from './blockMeta'
import type { CanvasSelection } from './WorkflowCanvas'

const LABEL = 'mb-1.5 block font-body text-[13px] font-semibold text-ink'
const HINT = 'mt-1.5 font-body text-[12px] leading-relaxed text-ink-muted'

type Offer = RuntimeOffer

export default function BlockInspector({
  graph,
  selection,
  editable,
  offer,
  machines,
  skills,
  faults,
  onConfig,
  onRename,
  onDelete,
}: {
  graph: WorkflowGraph
  selection: CanvasSelection
  editable: boolean
  offer: Offer
  /** The machines this person may put work on (FR-011). */
  machines: Offer['machines']
  skills: Skill[]
  /** What the server found wrong with the chosen block or wire, already in words. */
  faults: string[]
  onConfig: (key: string, config: Record<string, unknown>) => void
  onRename: (from: string, to: string) => boolean
  onDelete: (selection: CanvasSelection) => void
}) {
  const { t } = useTranslation()

  if (!selection) {
    return (
      <p className="font-body text-body-sm text-ink-muted">
        {editable ? t('automation.workflow.inspector.empty') : t('automation.workflow.inspector.emptyReadOnly')}
      </p>
    )
  }

  if (selection.kind === 'edge') {
    const edge = graph.edges[selection.index]
    if (!edge) return null
    return (
      <div className="flex flex-col gap-3" data-testid="wf-inspector-edge">
        <h3 className="font-display text-[17px] font-normal text-ink-strong">{t('automation.workflow.inspector.wire')}</h3>
        <p className="break-all font-mono text-[12px] text-ink">
          {edge.from.block}.{edge.from.port} → {edge.to.block}.{edge.to.port}
        </p>
        <Faults faults={faults} />
        {editable && (
          <button type="button" className="btn btn-ghost self-start text-danger" onClick={() => onDelete(selection)}>
            <Trash2 className="h-4 w-4" aria-hidden />
            {t('automation.workflow.inspector.deleteWire')}
          </button>
        )}
      </div>
    )
  }

  const block = graph.blocks.find((b) => b.key === selection.key)
  if (!block) return null
  return (
    <BlockSettings
      key={block.key}
      graph={graph}
      block={block}
      editable={editable}
      offer={offer}
      machines={machines}
      skills={skills}
      faults={faults}
      onConfig={(config) => onConfig(block.key, config)}
      onRename={(to) => onRename(block.key, to)}
      onDelete={() => onDelete(selection)}
    />
  )
}

function Faults({ faults }: { faults: string[] }) {
  if (faults.length === 0) return null
  return (
    <ul className="flex flex-col gap-1 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2" role="alert">
      {faults.map((f, i) => (
        <li key={i} className="flex items-start gap-1.5 font-body text-[12px] text-danger">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {f}
        </li>
      ))}
    </ul>
  )
}

function BlockSettings({
  graph,
  block,
  editable,
  offer,
  machines,
  skills,
  faults,
  onConfig,
  onRename,
  onDelete,
}: {
  graph: WorkflowGraph
  block: WorkflowBlock
  editable: boolean
  offer: Offer
  machines: Offer['machines']
  skills: Skill[]
  faults: string[]
  onConfig: (config: Record<string, unknown>) => void
  onRename: (to: string) => boolean
  onDelete: () => void
}) {
  const { t } = useTranslation()
  const Icon = BLOCK_ICON[block.type] ?? AlertTriangle
  const c = block.config
  const set = (patch: Record<string, unknown>) => onConfig({ ...c, ...patch })
  const [keyDraft, setKeyDraft] = useState(block.key)
  const [keyBad, setKeyBad] = useState(false)

  function commitKey() {
    const next = keyDraft.trim()
    if (next === block.key) return setKeyBad(false)
    if (!KEY_PATTERN.test(next) || !onRename(next)) {
      setKeyBad(true)
      return
    }
    setKeyBad(false)
  }

  return (
    <div className="flex flex-col gap-4" data-testid="wf-inspector" data-block={block.key}>
      <div className="flex items-start gap-2">
        <Icon className="mt-1 h-5 w-5 shrink-0 text-sapphire-strong" aria-hidden />
        <div className="min-w-0 flex-1">
          <h3 className="font-display text-[18px] font-normal text-ink-strong">
            {t(`automation.workflow.blocks.${block.type}`, { defaultValue: block.type })}
          </h3>
          <p className="font-body text-[12px] leading-snug text-ink-muted">
            {t(`automation.workflow.blockHints.${block.type}`, { defaultValue: '' })}
          </p>
        </div>
      </div>

      <Faults faults={faults} />

      <div>
        <label htmlFor="wf-block-key" className={LABEL}>
          {t('automation.workflow.inspector.key')}
        </label>
        <input
          id="wf-block-key"
          className={cn('field font-mono', keyBad && 'border-danger')}
          value={keyDraft}
          maxLength={32}
          disabled={!editable}
          onChange={(e) => setKeyDraft(e.target.value.toLowerCase())}
          onBlur={commitKey}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitKey()
          }}
        />
        {editable && (
          <p className={cn(HINT, keyBad && 'text-danger')}>
            {keyBad ? t('automation.workflow.inspector.keyInvalid') : t('automation.workflow.inspector.keyHint')}
          </p>
        )}
      </div>

      {(block.type === 'agent' || block.type === 'router') && (
        <AgentFields block={block} graph={graph} editable={editable} offer={offer} machines={machines} skills={skills} set={set} />
      )}
      {block.type === 'template' && <TemplateFields block={block} graph={graph} editable={editable} set={set} />}
      {block.type === 'condition' && <ConditionFields block={block} editable={editable} set={set} />}
      {block.type === 'extract' && <ExtractFields block={block} editable={editable} set={set} />}
      {block.type === 'join' && <JoinFields block={block} editable={editable} set={set} />}
      {block.type === 'datetime' && (
        <div>
          <label htmlFor="wf-format" className={LABEL}>
            {t('automation.workflow.inspector.format')}
          </label>
          <select id="wf-format" className="field" value={String(c.format ?? 'date')} disabled={!editable} onChange={(e) => set({ format: e.target.value })}>
            {(['iso', 'date', 'datetime', 'weekday'] as const).map((f) => (
              <option key={f} value={f}>
                {t(`automation.workflow.formats.${f}`)}
              </option>
            ))}
          </select>
          <p className={HINT}>{t('automation.workflow.inspector.formatHint')}</p>
        </div>
      )}
      {(block.type === 'input' || block.type === 'loop' || block.type === 'output') && (
        <p className="font-body text-[13px] leading-relaxed text-ink-light">{t(`automation.workflow.inspector.${block.type}Hint`)}</p>
      )}

      <Ports graph={graph} block={block} />

      {editable && (
        <button type="button" className="btn btn-ghost self-start text-danger" onClick={onDelete}>
          <Trash2 className="h-4 w-4" aria-hidden />
          {t('automation.workflow.inspector.delete')}
        </button>
      )}
    </div>
  )
}

/** The block's ports, each with where it is wired from or to. */
function Ports({ graph, block }: { graph: WorkflowGraph; block: WorkflowBlock }) {
  const { t } = useTranslation()
  const ins = inPorts(block)
  const outs = outPorts(block)
  if (ins.length === 0 && outs.length === 0) return null
  const from = (port: string) => graph.edges.find((e) => e.to.block === block.key && e.to.port === port)
  const to = (port: string) => graph.edges.filter((e) => e.from.block === block.key && e.from.port === port)
  return (
    <div className="grid gap-3 border-t border-line-soft pt-3 sm:grid-cols-2 lg:grid-cols-1">
      {ins.length > 0 && (
        <div>
          <span className={LABEL}>{t('automation.workflow.inspector.inPorts')}</span>
          <ul className="flex flex-col gap-1">
            {ins.map((p) => {
              const e = from(p.name)
              return (
                <li key={p.name} className="flex flex-wrap items-baseline gap-x-2 font-mono text-[12px]">
                  <span className="text-ink">{p.name}</span>
                  <span className="text-ink-muted">{p.accepts.length === 3 ? t('automation.workflow.anyType') : p.accepts.map(type => t(`automation.workflow.portType.${type}`)).join('/')}</span>
                  <span className={cn('font-body', e ? 'text-ink-light' : 'text-warning')}>
                    {e ? t('automation.workflow.inspector.wiredFrom', { from: `${e.from.block}.${e.from.port}` }) : t('automation.workflow.inspector.notWired')}
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      )}
      {outs.length > 0 && (
        <div>
          <span className={LABEL}>{t('automation.workflow.inspector.outPorts')}</span>
          <ul className="flex flex-col gap-1">
            {outs.map((p) => {
              const wired = to(p.name)
              return (
                <li key={p.name} className="flex flex-wrap items-baseline gap-x-2 font-mono text-[12px]">
                  <span className="text-ink">{p.name}</span>
                  <span className="text-ink-muted">{t(`automation.workflow.portType.${p.type}`)}</span>
                  <span className="font-body text-ink-light">
                    {wired.length > 0
                      ? t('automation.workflow.inspector.wiredTo', { to: wired.map((e) => `${e.to.block}.${e.to.port}`).join(', ') })
                      : t('automation.workflow.inspector.notWired')}
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}

/** A prompt or a template, with its `{{variables}}` and names to insert. */
function VariableText({
  id,
  label,
  hint,
  placeholder,
  value,
  graph,
  block,
  editable,
  onChange,
}: {
  id: string
  label: string
  hint: string
  placeholder: string
  value: string
  graph: WorkflowGraph
  block: WorkflowBlock
  editable: boolean
  onChange: (value: string) => void
}) {
  const { t } = useTranslation()
  const area = useRef<HTMLTextAreaElement>(null)
  const used = promptVariables(block)
  // The names other blocks put out: what a wire into this block will most likely carry.
  const offered = useMemo(() => {
    const names = new Set<string>()
    for (const b of graph.blocks) {
      if (b.key === block.key) continue
      for (const p of outPorts(b)) names.add(p.name)
    }
    return [...names].filter((n) => !used.includes(n))
  }, [graph.blocks, block.key, used])

  function insert(name: string) {
    const el = area.current
    const token = `{{${name}}}`
    if (!el) return onChange(value + token)
    const start = el.selectionStart ?? value.length
    const end = el.selectionEnd ?? value.length
    onChange(value.slice(0, start) + token + value.slice(end))
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(start + token.length, start + token.length)
    })
  }

  return (
    <div>
      <label htmlFor={id} className={LABEL}>
        {label}
      </label>
      <textarea
        ref={area}
        id={id}
        rows={6}
        className="field resize-y py-2.5 font-body leading-relaxed"
        value={value}
        disabled={!editable}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
      <p className={HINT}>{hint}</p>
      {used.length > 0 && (
        <p className="mt-1.5 flex flex-wrap items-center gap-1 font-body text-[12px] text-ink-light">
          {t('automation.workflow.inspector.variables')}
          {used.map((v) => (
            <code key={v} className="rounded-sm bg-canvas-deep px-1 font-mono text-[11px] text-ink">{`{{${v}}}`}</code>
          ))}
        </p>
      )}
      {editable && offered.length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1">
          <span className="font-body text-[12px] text-ink-muted">{t('automation.workflow.inspector.insert')}</span>
          {offered.map((name) => (
            <button
              key={name}
              type="button"
              className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-[11px] text-ink-light hover:border-sapphire hover:text-ink-strong"
              onClick={() => insert(name)}
            >
              {`{{${name}}}`}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function AgentFields({
  block,
  graph,
  editable,
  offer,
  machines,
  skills,
  set,
}: {
  block: WorkflowBlock
  graph: WorkflowGraph
  editable: boolean
  offer: Offer
  machines: Offer['machines']
  skills: Skill[]
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const c = block.config
  const placeId = typeof c.place_id === 'string' ? c.place_id : null
  const options = (c.options && typeof c.options === 'object' ? c.options : {}) as Record<string, string>
  const skillIds = Array.isArray(c.skill_ids) ? (c.skill_ids as string[]) : []
  const chosen = offer.ready.find((w) => w.id === placeId)
  const placeLabel = useMemo(() => {
    for (const m of offer.machines) {
      const w = m.workplaces.find((p) => p.id === placeId)
      if (w) return `${w.cli_kind} · ${m.display_name}`
    }
    return null
  }, [offer.machines, placeId])

  return (
    <>
      <div>
        <span className={LABEL}>
          {t('automation.form.place')} <span className="text-danger">*</span>
        </span>
        {editable ? (
          <RuntimePicker
            ready={offer.ready}
            machines={machines}
            purpose="automation"
            chosen={placeId}
            loading={offer.loading}
            onChoose={(next) => set({ place_id: next, options: next === placeId ? options : {} })}
          />
        ) : (
          <p className="font-body text-body-md text-ink">{placeLabel ?? '—'}</p>
        )}
        <p className={HINT}>{t('automation.workflow.inspector.placeHint')}</p>
      </div>
      {editable && chosen && (
        <RuntimeOptionFields
          machine={machineOf(offer.machines, placeId)}
          idPrefix={`wf-${block.key}-option`}
          options={chosen.options ?? []}
          chosen={options}
          onChange={(key, value) => set({ options: { ...options, [key]: value } })}
        />
      )}
      {block.type === 'agent' && <>
      <div>
        <span className={LABEL}>{t('automation.form.skills')}</span>
        {skills.length === 0 ? (
          <p className="font-body text-body-sm text-ink-muted">{t('automation.form.skillsNone')}</p>
        ) : (
          <SkillChips
            skills={skills}
            selected={skillIds}
            disabled={!editable}
            onToggle={(id) => set({ skill_ids: skillIds.includes(id) ? skillIds.filter((s) => s !== id) : [...skillIds, id] })}
          />
        )}
      </div>
      <VariableText
        id="wf-prompt"
        label={t('automation.form.prompt')}
        hint={t('automation.workflow.inspector.promptHint')}
        placeholder={t('automation.workflow.inspector.promptPlaceholder')}
        value={typeof c.prompt === 'string' ? c.prompt : ''}
        graph={graph}
        block={block}
        editable={editable}
        onChange={(prompt) => set({ prompt })}
      />
      </>}
      <OutputFields block={block} editable={editable} set={set} />
    </>
  )
}

function TemplateFields({
  block,
  graph,
  editable,
  set,
}: {
  block: WorkflowBlock
  graph: WorkflowGraph
  editable: boolean
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  return (
    <VariableText
      id="wf-template"
      label={t('automation.workflow.inspector.template')}
      hint={t('automation.workflow.inspector.templateHint')}
      placeholder={t('automation.workflow.inspector.templatePlaceholder')}
      value={typeof block.config.template === 'string' ? block.config.template : ''}
      graph={graph}
      block={block}
      editable={editable}
      onChange={(template) => set({ template })}
    />
  )
}

function ConditionFields({
  block,
  editable,
  set,
}: {
  block: WorkflowBlock
  editable: boolean
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const c = block.config
  const operator = String(c.operator ?? 'contains')
  return (
    <>
      <div>
        <label htmlFor="wf-operator" className={LABEL}>
          {t('automation.workflow.inspector.operator')}
        </label>
        <select id="wf-operator" className="field" value={operator} disabled={!editable} onChange={(e) => set({ operator: e.target.value })}>
          {(['equals', 'contains', 'starts_with', 'matches_regex', 'is_empty'] as const).map((op) => (
            <option key={op} value={op}>
              {t(`automation.workflow.operators.${op}`)}
            </option>
          ))}
        </select>
      </div>
      {operator !== 'is_empty' && (
        <div>
          <label htmlFor="wf-operand" className={LABEL}>
            {operator === 'matches_regex' ? t('automation.workflow.inspector.pattern') : t('automation.workflow.inspector.operand')}
          </label>
          <input
            id="wf-operand"
            className={cn('field', operator === 'matches_regex' && 'font-mono')}
            value={String(c.operand ?? '')}
            disabled={!editable}
            onChange={(e) => set({ operand: e.target.value })}
          />
        </div>
      )}
      <label className="flex items-center gap-2 font-body text-[13px] text-ink">
        <input
          type="checkbox"
          checked={Boolean(c.case_sensitive)}
          disabled={!editable}
          onChange={(e) => set({ case_sensitive: e.target.checked })}
        />
        {t('automation.workflow.inspector.caseSensitive')}
      </label>
      <p className="font-body text-[12px] leading-relaxed text-ink-muted">{t('automation.workflow.inspector.conditionHint')}</p>
    </>
  )
}

function ExtractFields({
  block,
  editable,
  set,
}: {
  block: WorkflowBlock
  editable: boolean
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const c = block.config
  const mode = String(c.mode ?? 'split')
  const field = mode === 'split' ? 'separator' : mode === 'regex' ? 'pattern' : 'path'
  return (
    <>
      <div>
        <label htmlFor="wf-mode" className={LABEL}>
          {t('automation.workflow.inspector.mode')}
        </label>
        <select id="wf-mode" className="field" value={mode} disabled={!editable} onChange={(e) => set({ mode: e.target.value })}>
          {(['split', 'regex', 'json_path'] as const).map((m) => (
            <option key={m} value={m}>
              {t(`automation.workflow.modes.${m}`)}
            </option>
          ))}
        </select>
        <p className={HINT}>{t(`automation.workflow.inspector.modeHint.${mode}`)}</p>
      </div>
      <div>
        <label htmlFor="wf-extract-field" className={LABEL}>
          {t(`automation.workflow.inspector.${field}`)}
        </label>
        <input
          id="wf-extract-field"
          className="field font-mono"
          value={String(c[field] ?? '')}
          disabled={!editable}
          placeholder={field === 'path' ? 'pull_request.title' : field === 'separator' ? '\\n' : ''}
          onChange={(e) => set({ [field]: e.target.value })}
        />
        <p className={HINT}>{t(`automation.workflow.inspector.${field}Hint`)}</p>
      </div>
    </>
  )
}

function JoinFields({
  block,
  editable,
  set,
}: {
  block: WorkflowBlock
  editable: boolean
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const c = block.config
  const inputs = typeof c.inputs === 'number' ? c.inputs : 0
  return (
    <>
      <div>
        <label htmlFor="wf-join-inputs" className={LABEL}>
          {t('automation.workflow.inspector.joinInputs')}
        </label>
        <select
          id="wf-join-inputs"
          className="field"
          value={inputs}
          disabled={!editable}
          onChange={(e) => set({ inputs: Number(e.target.value) })}
        >
          <option value={0}>{t('automation.workflow.joinList')}</option>
          {Array.from({ length: MAX_JOIN_INPUTS - 1 }, (_, i) => i + 2).map((n) => (
            <option key={n} value={n}>
              {t('automation.workflow.joinTexts', { count: n })}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="wf-join-separator" className={LABEL}>
          {t('automation.workflow.inspector.joinSeparator')}
        </label>
        <input
          id="wf-join-separator"
          className="field font-mono"
          value={String(c.separator ?? '')}
          disabled={!editable}
          placeholder="\n\n"
          onChange={(e) => set({ separator: e.target.value })}
        />
        <p className={HINT}>{t('automation.workflow.inspector.separatorHint')}</p>
      </div>
    </>
  )
}

function OutputFields({ block, editable, set }: {
  block: WorkflowBlock
  editable: boolean
  set: (patch: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const label = (key: string) => t(`automation.workflow.inspector.llm.${key}`)
  const router = block.type === 'router'
  const json = block.config.output_mode === 'json'
  const key = router ? 'routes' : 'fields'
  const entries = block.config[key]
  const rows: Record<string, unknown>[] = Array.isArray(entries) ? entries.map(e => e ?? {}) : []
  function update(i: number, patch: Record<string, unknown>) {
    set({ [key]: rows.map((row, j) => i === j ? { ...row, ...patch } : row) })
  }
  function add() {
    let n = 1
    const prefix = router ? 'route' : 'field'
    while (rows.some(row => row.name === prefix + n)) n++
    set({ [key]: [...rows, router ? { name: prefix + n } : { name: prefix + n, type: 'text' }] })
  }
  return (
    <fieldset disabled={!editable} className="flex min-w-0 flex-col gap-3 text-body-sm text-ink">
      {!router && (
        <label>
          <input type="checkbox" checked={json} onChange={e => set({
            output_mode: e.target.checked ? 'json' : 'text',
            fields: rows.length ? rows : [{ name: 'title', type: 'text' }],
          })} /> {t('automation.workflow.blocks.structured')}
        </label>
      )}
      {(router || json) && <>
        <p className={HINT}>{label('hint')}</p>
        {rows.map((row, i) => (
          <div className="flex flex-col gap-2 rounded-md border border-line p-2" key={i}>
            <label>{label('name')}
              <input className="field font-mono" maxLength={32} value={String(row.name ?? '')}
                aria-invalid={router && isReservedRoute(row.name)}
                onChange={e => update(i, { name: e.target.value })} />
              {router && isReservedRoute(row.name) && (
                <span className="block text-danger" role="alert">{label('reservedRoute')}</span>
              )}
            </label>
            {!router && <>
              <label>{label('type')}
                <select className="field" value={String(row.type ?? 'text')} onChange={e => update(i, { type: e.target.value })}>
                  {['text', 'number', 'boolean'].map(kind => <option key={kind} value={kind}>{label(kind)}</option>)}
                </select>
              </label>
              <div className="flex flex-wrap gap-3">
                {['list', 'required'].map(flag => <label key={flag}>
                  <input type="checkbox" checked={Boolean(row[flag] ?? (flag === 'required'))}
                    onChange={e => update(i, { [flag]: e.target.checked })} /> {label(flag)}
                </label>)}
              </div>
            </>}
            <label>{label('description')}
              <textarea className="field" maxLength={500} value={String(row.description ?? '')}
                onChange={e => update(i, { description: e.target.value })} />
            </label>
            {editable && <button type="button" className="btn-text self-end text-danger" disabled={rows.length <= (router ? 2 : 1)}
              onClick={() => set({ [key]: rows.filter((_, j) => j !== i) })}>{label('remove')}</button>}
          </div>
        ))}
        {editable && <button type="button" className="btn btn-ghost" disabled={rows.length >= (router ? 8 : 20)}
          onClick={add}>{label(router ? 'addRoute' : 'addField')}</button>}
        {router && <label>{label('instructions')}
          <textarea className="field" maxLength={2000} value={String(block.config.instructions ?? '')}
            onChange={e => set({ instructions: e.target.value })} />
        </label>}
      </>}
    </fieldset>
  )
}

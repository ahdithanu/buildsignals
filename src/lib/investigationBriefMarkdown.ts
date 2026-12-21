import type { InvestigationBrief } from '@/api/investigationBrief';
import { safeSourceUrl } from '@/lib/sourceUrl';

const text = (value: string) => value
  .replace(/[\r\n\u2028\u2029]+/g, ' ')
  .replace(/[\\`*_{}[\]()<>#!|~]/g, '\\$&');

export function briefMarkdown(b: InvestigationBrief) {
  const sections = [
    `# ${text(b.title)}`,
    `Permit: ${text(b.permit_id)}`,
    `Reference: ${text(b.reference)}`,
    `Location: ${text(b.location ?? 'not recorded')}`,
    `Stored filing status: ${text(b.filing_status ?? 'not recorded')}`,
    `Stored approval stage: ${text(b.approval_stage ?? 'not recorded')}`,
    `Generated: ${text(b.generated_at)}`,
    `Evidence fingerprint: ${text(b.evidence_fingerprint)}`,
    'Research only; investment merit is not assessed.',
    '## Observed facts',
    ...b.facts.map(f => `- ${text(f.label)}: ${text(f.value)} [evidence: ${text(f.evidence_id ?? 'unavailable')}]`),
    '## Source version differences',
    `Comparison status: ${text(b.observation.kind)}`,
    `Current raw: ${text(b.observation.current_raw_id ?? 'unavailable')}`,
    `Previous raw: ${text(b.observation.previous_raw_id ?? 'unavailable')}`,
    `Observed at: ${text(b.observation.observed_at ?? 'unknown')}`,
    `Source updated at: ${text(b.observation.source_updated_at ?? 'unknown')}`,
    `Other source fields changed: ${b.observation.other_fields_changed ? 'yes' : 'no'}`,
    text(b.observation.summary),
    ...b.observation.changed_fields.map(f => `- ${text(f)}`),
    '## Company identity',
    ...b.companies.map(c => `- ${text(c.name)}: ${text(c.review_status)}; match ${text(c.id)}; ${Math.round(c.confidence * 100)}% company-match confidence${c.needs_reverification ? '; reverification needed' : ''}`),
    '## Related entities',
    ...b.related_entities.map(e => `- ${text(e.name)} (${text(e.entity_type)}, ${text(e.id)}): ${text(e.relationship_type)}; ${e.is_current ? 'current' : 'historical'}; ${Math.round(e.confidence * 100)}% relationship confidence; evidence ${e.evidence_ids.map(text).join(', ')}`),
    '## Research hypotheses (unassessed)',
    ...b.hypotheses.map(h => `- ${text(h.statement)} Basis: ${text(h.basis)}`),
    '## Counterevidence',
    ...(b.counterevidence.length
      ? b.counterevidence.map(c => `- ${text(c.statement)}; evidence ${c.evidence_ids.map(text).join(', ') || 'unavailable'}`)
      : ['No counterevidence supplied; this does not establish its absence.']),
    '## Unknowns',
    ...b.unknowns.map(v => `- ${text(v)}`),
    '## Verification steps',
    ...b.next_steps.map(v => `- ${text(v)}`),
    '## Sources',
    ...b.sources.map(s => `- ${text(s.source_name)}; evidence ${text(s.evidence_id)}; observed ${text(s.observed_at ?? 'unknown')}; hash ${text(s.content_hash ?? 'unavailable')}${safeSourceUrl(s.url) ? `; ${text(safeSourceUrl(s.url)!)}` : '; source link unavailable'}`),
  ];
  if (Object.values(b.limits).some(Boolean)) {
    sections.push('## Scope limits', ...Object.entries(b.limits)
      .filter(([, limited]) => limited).map(([name]) => `- ${text(name)}`));
  }
  return sections.join('\n\n');
}

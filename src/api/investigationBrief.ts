import { apiClient } from './client';

export interface InvestigationBrief {
  schema_version: '1'; permit_id: string; generated_at: string; evidence_fingerprint: string;
  title: string; reference: string; location: string | null; filing_status: string | null; approval_stage: string | null;
  observation: { kind: 'first_observation' | 'raw_changed' | 'raw_unchanged' | 'unavailable'; changed_fields: string[]; other_fields_changed: boolean; current_raw_id: string | null; previous_raw_id: string | null; observed_at: string | null; source_updated_at: string | null; summary: string };
  facts: { label: string; value: string; evidence_id: string | null }[];
  companies: { id: string; name: string; review_status: string; confidence: number; needs_reverification: boolean }[];
  related_entities: { id: string; name: string; entity_type: string; relationship_type: string; is_current: boolean; confidence: number; evidence_ids: string[] }[];
  hypotheses: { statement: string; basis: string; confidence: 'unassessed' }[];
  counterevidence: { statement: string; evidence_ids: string[] }[];
  unknowns: string[]; next_steps: string[];
  sources: { evidence_id: string; source_name: string; url: string | null; observed_at: string | null; content_hash: string | null }[];
  limits: { companies_truncated: boolean; related_entities_truncated: boolean; history_truncated: boolean; payload_unavailable: boolean };
}
export const investigationBriefApi = { get: (id: string) => apiClient.get<InvestigationBrief>(`/ingestion/permits/${encodeURIComponent(id)}/investigation-brief`) };

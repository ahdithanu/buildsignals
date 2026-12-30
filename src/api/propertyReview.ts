import { apiClient } from './client';
import type { ResearchProperty } from './propertyIntake';
import type { PropertyBriefView } from './propertyBrief';

export type PropertyReviewStatus = 'unreviewed' | 'saved' | 'dismissed' | 'follow_up';
export type PropertyReviewFilter = PropertyReviewStatus | 'all';
export interface PropertyReviewState {
  status: PropertyReviewStatus;
  version: number;
  note: string | null;
  follow_up_date: string | null;
  updated_at: string | null;
}
export interface PropertyReviewItem { property: ResearchProperty; review: PropertyReviewState }
export interface PropertyReviewList {
  items: PropertyReviewItem[];
  has_more: boolean;
  limit: number;
  offset: number;
  next_offset: number | null;
}
export const decisionReasonCodes = ['criteria_fit', 'criteria_mismatch', 'evidence_gap', 'conflicting_evidence', 'supply_risk', 'portfolio_fit', 'pricing', 'other'] as const;
export type DecisionReasonCode = typeof decisionReasonCodes[number];
export type AcquisitionDecision = 'pursue' | 'reject' | 'monitor';
export type PropertyDecisionFormat = 'json' | 'markdown';
export interface PropertyDecisionCapture {
  idempotency_key: string;
  expected_basis_fingerprint: string;
  acquisition_decision: AcquisitionDecision | null;
  rationale: string | null;
  investment_thesis: string | null;
  reason_codes: DecisionReasonCode[];
  supersedes_event_id: string | null;
}
export interface PropertyDecisionBasis { basis_fingerprint: string; brief: PropertyBriefView }
export interface PropertyDecisionSummary {
  id: string; property_id: string; actor_id: string | null; recorded_at: string;
  review_version: number; review_status: PropertyReviewStatus;
  acquisition_decision: AcquisitionDecision | null; rationale: string | null;
  investment_thesis: string | null; reason_codes: DecisionReasonCode[];
  supersedes_event_id: string | null; evidence_fingerprint: string; snapshot_sha256: string;
  capture_basis: string; schema_version: string; method: string;
}
export interface PropertyDecisionHistoryList {
  items: PropertyDecisionSummary[]; has_more: boolean; limit: number; offset: number; next_offset: number | null;
}
export interface PropertyReviewInput {
  status: PropertyReviewStatus;
  expected_version: number;
  note: string | null;
  follow_up_date: string | null;
  decision_capture?: PropertyDecisionCapture;
}
const endpoint = '/property-review';
export const propertyReviewApi = {
  list: (status: PropertyReviewFilter = 'all', offset = 0) =>
    apiClient.get<PropertyReviewList>(endpoint, { status, limit: 50, offset }),
  decisionBasis: (propertyId: string) => apiClient.get<PropertyDecisionBasis>(`${endpoint}/${encodeURIComponent(propertyId)}/decision-basis`),
  history: (propertyId: string, offset = 0) => apiClient.get<PropertyDecisionHistoryList>(`${endpoint}/${encodeURIComponent(propertyId)}/history`, { limit: 50, offset }),
  exportHistory: (propertyId: string, eventId: string, format: PropertyDecisionFormat) => apiClient.download(`${endpoint}/${encodeURIComponent(propertyId)}/history/${encodeURIComponent(eventId)}/export?format=${format}`),
  save: (propertyId: string, body: PropertyReviewInput) =>
    apiClient.put<{ review: PropertyReviewState }>(`${endpoint}/${encodeURIComponent(propertyId)}`, body),
};

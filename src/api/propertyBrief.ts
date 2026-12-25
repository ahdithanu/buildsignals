import { apiClient } from './client';
import type { PropertyEvidenceView } from './propertyEvidence';
import type { PropertyReviewState } from './propertyReview';

export interface PropertyBriefStep {
  code: string;
  explanation: string;
  fact_key: string | null;
  claim_ids: string[];
}
export interface PropertyBriefView {
  evidence: PropertyEvidenceView;
  review: PropertyReviewState;
  next_steps: PropertyBriefStep[];
  method: 'property-brief-v1';
  snapshot_fingerprint: string;
}
export type PropertyBriefFormat = 'markdown' | 'json';
const endpoint = (propertyId: string) => `/property-brief/${encodeURIComponent(propertyId)}`;
export const propertyBriefApi = {
  get: (propertyId: string) => apiClient.get<PropertyBriefView>(endpoint(propertyId)),
  export: (propertyId: string, fingerprint: string, format: PropertyBriefFormat = 'markdown') =>
    apiClient.download(`${endpoint(propertyId)}/export?expected_fingerprint=${encodeURIComponent(fingerprint)}&format=${format}`),
};

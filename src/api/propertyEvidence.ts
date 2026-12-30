import { apiClient } from './client';
import type { ResearchProperty } from './propertyIntake';
import type { PropertyBuyBox, PropertyFit } from './propertyBuyBox';

export const evidenceFactKeys = ['address', 'city', 'state', 'zip_code', 'county', 'parcel_id', 'unit_count', 'owner_of_record'] as const;
export type EvidenceFactKey = typeof evidenceFactKeys[number];
export interface EvidenceClaimInput {
  fact_key: EvidenceFactKey;
  value: string | number;
  source_name: string | null;
  source_reference: string | null;
  checked_date: string | null;
  as_of_date: string | null;
  note: string | null;
  property_match: 'unconfirmed' | 'analyst_asserted';
}
export interface EvidenceClaim extends EvidenceClaimInput {
  id: string;
  origin: 'csv_import' | 'manual';
  created_at: string;
  created_by: string | null;
  independently_verified: false;
  withdrawn_at: string | null;
  withdrawn_by: string | null;
  withdrawal_reason: string | null;
  warnings: string[];
}
export interface EvidenceFact {
  fact_key: EvidenceFactKey;
  label: string;
  status: 'recorded' | 'missing' | 'conflict' | 'incomplete';
  values: { value: string | number; claim_ids: string[] }[];
  warnings: string[];
}
export interface PropertyEvidenceView {
  property: ResearchProperty;
  buy_box: PropertyBuyBox | null;
  recorded_fit: PropertyFit;
  facts: EvidenceFact[];
  claims: EvidenceClaim[];
  summary: {
    missing_fact_keys: string[];
    conflicting_fact_keys: string[];
    unconfirmed_fact_keys: string[];
    recheck_due_claim_ids: string[];
    active_claim_count: number;
    withdrawn_claim_count: number;
  };
  coverage: Record<'development' | 'financing', { status: 'not_connected'; explanation: string }>;
  read_contract: string;
  recheck_after_days: number;
  as_of_date: string;
  method: 'property-evidence-v1';
  snapshot_fingerprint: string;
  coverage_complete: boolean;
}
export interface EvidenceClaimResult { claim: EvidenceClaim; created: boolean }
export interface EvidenceWithdrawalResult { claim: EvidenceClaim; changed: boolean }
const endpoint = (propertyId: string) => `/property-evidence/${encodeURIComponent(propertyId)}`;
export const propertyEvidenceApi = {
  get: (propertyId: string) => apiClient.get<PropertyEvidenceView>(endpoint(propertyId)),
  add: (propertyId: string, data: EvidenceClaimInput) => apiClient.post<EvidenceClaimResult>(`${endpoint(propertyId)}/claims`, data),
  withdraw: (propertyId: string, claimId: string, reason: string) => apiClient.post<EvidenceWithdrawalResult>(`${endpoint(propertyId)}/claims/${encodeURIComponent(claimId)}/withdraw`, { reason }),
  export: (propertyId: string, fingerprint: string) => apiClient.download(`${endpoint(propertyId)}/export?expected_fingerprint=${encodeURIComponent(fingerprint)}`),
};

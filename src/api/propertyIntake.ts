import { apiClient } from './client';

export interface ResearchProperty {
  id: string;
  address: string;
  city: string;
  state: string;
  zip_code: string | null;
  county: string | null;
  parcel_id: string | null;
  unit_count: number | null;
  owner_of_record: string | null;
  source_name: string | null;
  source_record_id: string | null;
  source_reference: string | null;
  checked_date: string | null;
  evidence_status: 'unreviewed';
  independently_verified: false;
  created_at: string;
}

export type IntakeStatus = 'new' | 'duplicate' | 'conflict' | 'invalid';
export interface IntakeRow {
  row_number: number;
  status: IntakeStatus;
  messages: string[];
  property: Partial<ResearchProperty> | null;
  existing_property_id?: string | null;
}
export interface IntakePreview {
  file_sha256: string;
  preview_fingerprint: string;
  rows: IntakeRow[];
  summary: Record<IntakeStatus, number>;
}
export interface IntakeCommit extends IntakePreview { imported: number }
export interface PropertyIntakeList {
  items: ResearchProperty[];
  has_more: boolean;
  limit: number;
  offset: number;
  next_offset: number | null;
}

function csvForm(file: File, previewFingerprint?: string) {
  const form = new FormData();
  form.append('file', file);
  if (previewFingerprint) form.append('preview_fingerprint', previewFingerprint);
  return form;
}

const endpoint = '/property-intake';
export const propertyIntakeApi = {
  list: (offset = 0) => apiClient.get<PropertyIntakeList>(endpoint, { limit: 100, offset }),
  preview: (file: File) => apiClient.postForm<IntakePreview>(`${endpoint}/preview`, csvForm(file)),
  commit: (file: File, previewFingerprint: string) =>
    apiClient.postForm<IntakeCommit>(`${endpoint}/commit`, csvForm(file, previewFingerprint)),
  template: () => apiClient.download(`${endpoint}/template`),
  export: (offset = 0) => apiClient.download(`${endpoint}/export?limit=100&offset=${offset}`),
};

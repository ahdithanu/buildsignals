import { apiClient } from './client';
import type { ResearchProperty } from './propertyIntake';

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
export interface PropertyReviewInput {
  status: PropertyReviewStatus;
  expected_version: number;
  note: string | null;
  follow_up_date: string | null;
}
const endpoint = '/property-review';
export const propertyReviewApi = {
  list: (status: PropertyReviewFilter = 'all', offset = 0) =>
    apiClient.get<PropertyReviewList>(endpoint, { status, limit: 50, offset }),
  save: (propertyId: string, body: PropertyReviewInput) =>
    apiClient.put<{ review: PropertyReviewState }>(`${endpoint}/${encodeURIComponent(propertyId)}`, body),
};

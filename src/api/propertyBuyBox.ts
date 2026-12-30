import { apiClient } from './client';
import type { ResearchProperty } from './propertyIntake';

export interface PropertyBuyBox {
  id: string;
  name: string;
  state: string | null;
  county: string | null;
  min_units: number | null;
  max_units: number | null;
  version: number;
  created_at: string;
  updated_at: string;
}
export interface PropertyBuyBoxInput {
  name: string;
  state: string | null;
  county: string | null;
  min_units: number | null;
  max_units: number | null;
  expected_version: number;
}
export interface PropertyBuyBoxResponse { buy_box: PropertyBuyBox | null }
export type PropertyFitStatus = 'fit' | 'excluded' | 'unknown' | 'not_configured';
export interface PropertyFitCheck {
  criterion: 'state' | 'county' | 'unit_count';
  status: 'match' | 'excluded' | 'unknown' | 'not_applied';
  explanation: string;
  actual: string | number | null;
  expected: string;
}
export interface PropertyFit {
  status: PropertyFitStatus;
  checks: PropertyFitCheck[];
  buy_box_id: string | null;
  buy_box_version: number | null;
  method: 'property-buy-box-v1';
}
export interface PropertyFitList extends PropertyBuyBoxResponse {
  items: { property: ResearchProperty; fit: PropertyFit }[];
  has_more: boolean;
  limit: number;
  offset: number;
  next_offset: number | null;
}
const endpoint = '/property-buy-box';
export const propertyBuyBoxApi = {
  get: () => apiClient.get<PropertyBuyBoxResponse>(endpoint),
  save: (body: PropertyBuyBoxInput) => apiClient.put<PropertyBuyBoxResponse>(endpoint, body),
  properties: (offset = 0) => apiClient.get<PropertyFitList>(`${endpoint}/properties`, { limit: 100, offset }),
  export: (offset = 0, expectedVersion = 0) => apiClient.download(`${endpoint}/export?limit=100&offset=${offset}&expected_version=${expectedVersion}`),
};

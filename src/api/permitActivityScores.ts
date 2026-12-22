import { apiClient } from './client';

export const permitActivityStates = [
  ['AL', 'Alabama'], ['AK', 'Alaska'], ['AZ', 'Arizona'], ['AR', 'Arkansas'],
  ['CA', 'California'], ['CO', 'Colorado'], ['CT', 'Connecticut'], ['DE', 'Delaware'],
  ['DC', 'District of Columbia'], ['FL', 'Florida'], ['GA', 'Georgia'], ['HI', 'Hawaii'],
  ['ID', 'Idaho'], ['IL', 'Illinois'], ['IN', 'Indiana'], ['IA', 'Iowa'],
  ['KS', 'Kansas'], ['KY', 'Kentucky'], ['LA', 'Louisiana'], ['ME', 'Maine'],
  ['MD', 'Maryland'], ['MA', 'Massachusetts'], ['MI', 'Michigan'], ['MN', 'Minnesota'],
  ['MS', 'Mississippi'], ['MO', 'Missouri'], ['MT', 'Montana'], ['NE', 'Nebraska'],
  ['NV', 'Nevada'], ['NH', 'New Hampshire'], ['NJ', 'New Jersey'], ['NM', 'New Mexico'],
  ['NY', 'New York'], ['NC', 'North Carolina'], ['ND', 'North Dakota'], ['OH', 'Ohio'],
  ['OK', 'Oklahoma'], ['OR', 'Oregon'], ['PA', 'Pennsylvania'], ['RI', 'Rhode Island'],
  ['SC', 'South Carolina'], ['SD', 'South Dakota'], ['TN', 'Tennessee'], ['TX', 'Texas'],
  ['UT', 'Utah'], ['VT', 'Vermont'], ['VA', 'Virginia'], ['WA', 'Washington'],
  ['WV', 'West Virginia'], ['WI', 'Wisconsin'], ['WY', 'Wyoming'],
] as const;

export interface PermitActivityScore {
  state: string;
  jurisdiction: string;
  total: number;
  dated: number;
  recent: number;
  undated: number;
  future_dated: number;
  score: number | null;
  status: 'available' | 'missing_dates' | 'unknown_geography';
}

export interface PermitActivityScoreResponse {
  model_version: 'permit-recency-v1';
  measured_at: string;
  window_start: string;
  window_days: 180;
  state: string | null;
  limit: number;
  offset: number;
  next_offset: number | null;
  previous_offset: number | null;
  items: PermitActivityScore[];
}

export interface PermitActivityRegionsResponse {
  measured_at: string;
  total_records: number;
  total_jurisdictions: number;
  regions: { state: string; total: number; jurisdictions: number }[];
}

export const permitActivityScoresApi = {
  regions: (): Promise<PermitActivityRegionsResponse> =>
    apiClient.get<PermitActivityRegionsResponse>('/permit-activity-regions'),
  get: ({ state, offset = 0 }: { state?: string; offset?: number } = {}): Promise<PermitActivityScoreResponse> =>
    apiClient.get<PermitActivityScoreResponse>('/permit-activity-scores', { state: state || undefined, limit: 25, offset }),
};

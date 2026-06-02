export interface ApiErrorBody {
  code: string;
  message: string;
}

export interface ApiResponse<T> {
  success: boolean;
  data: T;
  error: ApiErrorBody | null;
}

export interface PageResponse<T> {
  items: T[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

export type ErrorCode =
  | 'AUTH_001'
  | 'AUTH_002'
  | 'MFA_004'
  | 'CLIENT_005'
  | 'CLIENT_008'
  | 'SITE_006'
  | 'SEC_001'
  | 'SEC_002'
  | string;

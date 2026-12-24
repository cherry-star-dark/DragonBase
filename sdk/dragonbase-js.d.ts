export interface DragonBaseOptions { url: string; apiKey: string; accessToken?: string | null }
export interface DragonBaseResponse<T = unknown> { items: T[]; limit?: number; offset?: number }
export interface DragonBaseReportInput {
  organization?: string;
  report_title: string;
  period_label?: string;
  classification?: 'CONFIDENCIAL' | 'INTERNO' | 'PUBLICO';
  schema_name?: 'public';
  table_name: string;
  columns?: string[];
  summary?: string;
  date_column?: string | null;
  date_from?: string | null;
  date_to?: string | null;
  max_rows?: number;
}
export interface DragonBaseSecureReportInput extends DragonBaseReportInput {
  owner_name: string;
  owner_email: string;
  recipient_email: string;
  recipient?: string;
  access_hours: 24 | 48;
}

export interface DragonBaseReportResult {
  blob: Blob;
  reportId: string | null;
  sha256: string | null;
  contentDisposition: string | null;
}
export declare function createDragonBase(options: DragonBaseOptions): {
  setProject(id: string): any;
  setAccessToken(token: string | null): any;
  health(): Promise<Record<string, unknown>>;
  auth: {
    signUp(project: string, input: { email: string; password: string; displayName: string }): Promise<Record<string, unknown>>;
    signIn(project: string, input: { email: string; password: string }): Promise<Record<string, unknown>>;
    refresh(project: string, refreshToken: string): Promise<Record<string, unknown>>;
    signOut(project: string, refreshToken: string): Promise<Record<string, unknown>>;
    me(): Promise<Record<string, unknown>>;
  };
  from(table: string, schema?: string): {
    select(options?: { limit?: number; offset?: number }): Promise<DragonBaseResponse>;
    insert(values: Record<string, unknown>): Promise<Record<string, unknown>>;
    update(id: string | number, values: Record<string, unknown>): Promise<Record<string, unknown>>;
    delete(id: string | number): Promise<Record<string, unknown>>;
  };
  storage: { from(bucket: string): Record<string, (...args: any[]) => Promise<any>> };
  documents: { from(collection: string): Record<string, (...args: any[]) => Promise<any>> };
  reports: { requestSecure(payload: DragonBaseSecureReportInput): Promise<{ report_id: string; status: string; owner_email: string; recipient_email: string; access_valid_hours: 24 | 48 }>; generate(): Promise<never> };
  realtime(onMessage?: (event: Record<string, unknown>) => void): Promise<WebSocket>;
};

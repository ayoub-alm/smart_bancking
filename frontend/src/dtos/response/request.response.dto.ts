export interface AccountResponseDto {
  id: string;
  number: string;
  label: string;
  base_limit: number;
  current_limit: number;
}

export interface MeResponseDto {
  id: string;
  username: string;
  full_name: string;
  roles: string[];
  client_id: string | null;
  dossier_complete: boolean | null;
  dossier_note: string | null;
  accounts: AccountResponseDto[];
}

export interface RequestSummaryResponseDto {
  id: string;
  reference: string | null;
  status: string;
  amount: number | null;
  duration_days: number | null;
  reason: string | null;
  revision: number;
  lock_version: number;
  account_number: string;
  client_name: string;
  requires_supervisor: boolean;
  document_required: boolean;
  activation_state: string | null;
  submitted_at: string | null;
  activated_at: string | null;
  expires_at: string | null;
  updated_at: string;
}

export interface FieldErrorDto {
  field: string;
  code: string;
  message: string;
}

export interface RequestDetailResponseDto extends RequestSummaryResponseDto {
  base_limit: number;
  current_limit: number;
  documents: { id: string; filename: string; content_type: string; size_bytes: number; created_at: string }[];
  revisions: {
    revision: number;
    amount: number;
    duration_days: number;
    reason: string;
    document_ids: string[];
    client_note: string | null;
    submitted_at: string;
  }[];
  decisions: { revision: number; kind: string; actor_name: string; actor_role: string; reason: string; created_at: string }[];
  attempts: {
    kind: string;
    attempt_no: number;
    outcome: string;
    error: string | null;
    bank_operation_id: string | null;
    started_at: string;
    finished_at: string | null;
  }[];
  timeline: {
    at: string;
    actor: string;
    role: string | null;
    channel: string;
    action: string;
    outcome: string;
    revision: number | null;
    reason: string | null;
  }[];
  allowed_actions: string[];
  my_roles_on_request: string[];
  submission_blockers: FieldErrorDto[];
}

export interface PageResponseDto<T> {
  items: T[];
  total: number;
}

export interface ConfirmationResponseDto {
  confirmation_id: string;
  expires_at: string;
  params: {
    amount: number;
    duration_days: number;
    reason: string;
    account_number: string;
    document_ids: string[];
    next_revision: number;
    lock_version: number;
  };
}

export interface RulesResponseDto {
  initial_limit: number;
  max_limit: number;
  advisor_decision_max: number;
  document_required_above: number;
  min_days: number;
  max_days: number;
  currency: string;
}

export interface ProblemDto {
  code: string;
  detail: string;
  status: number;
  errors?: FieldErrorDto[];
  request_id?: string;
  current_lock_version?: number;
}

export interface ClientSummaryResponseDto {
  id: string;
  full_name: string;
  username: string;
  advisor_name: string;
  team_name: string | null;
  dossier_complete: boolean;
  dossier_note: string | null;
  account_number: string | null;
  base_limit: number | null;
  current_limit: number | null;
  open_request_reference: string | null;
  open_request_status: string | null;
  requests_count: number;
  last_activity: string | null;
}

export interface ClientDetailResponseDto extends ClientSummaryResponseDto {
  accounts: AccountResponseDto[];
  requests: RequestSummaryResponseDto[];
}

export interface DraftRequestDto {
  account_id?: string | null;
  amount?: number | null;
  duration_days?: number | null;
  reason?: string | null;
}

export interface DecisionRequestDto {
  kind: string;
  reason: string;
}

export interface SubmitRequestDto {
  confirmation_id: string;
  client_note?: string | null;
}

export interface ChatHistoryItemDto {
  role: 'user' | 'assistant';
  text: string;
}

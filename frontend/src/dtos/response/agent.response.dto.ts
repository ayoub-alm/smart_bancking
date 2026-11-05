export type AgentBlockType = 'system_data' | 'explanation' | 'action_done' | 'confirmation_required' | 'error';

export interface AgentBlockDto {
  type: AgentBlockType;
  title?: string;
  text?: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data?: any;
}

export interface AgentChatResponseDto {
  provider: string;
  blocks: AgentBlockDto[];
}

export interface AgentHealthResponseDto {
  available: boolean;
  provider: string;
  model: string | null;
}

export interface ConfirmationCardDto {
  confirmation_id: string;
  request_id: string;
  lock_version: number;
  expires_at: string;
  params: { amount: number; duration_days: number; reason: string; account_number: string; document_ids: string[] };
}

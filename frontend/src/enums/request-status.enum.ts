export enum RequestStatus {
  DRAFT = 'DRAFT',
  SUBMITTED = 'SUBMITTED',
  INFO_REQUESTED = 'INFO_REQUESTED',
  RECOMMENDED = 'RECOMMENDED',
  APPROVED = 'APPROVED',
  ACTIVE = 'ACTIVE',
  EXPIRED = 'EXPIRED',
  REJECTED = 'REJECTED',
  CANCELLED = 'CANCELLED',
}

export enum AppRole {
  CLIENT = 'client',
  ADVISOR = 'advisor',
  SUPERVISOR = 'supervisor',
}

/** MA_CRM pastel chip classes. */
export const STATUS_CHIP_CLASS: Record<string, string> = {
  DRAFT: 'status-draft',
  SUBMITTED: 'status-new',
  RECOMMENDED: 'status-new',
  INFO_REQUESTED: 'status-interested',
  APPROVED: 'status-pending',
  ACTIVE: 'status-qualified',
  REJECTED: 'status-disqualified',
  CANCELLED: 'status-lost',
  EXPIRED: 'status-lost',
};

export const STATUS_ICON: Record<string, string> = {
  DRAFT: 'edit_note',
  SUBMITTED: 'send',
  RECOMMENDED: 'forward_to_inbox',
  INFO_REQUESTED: 'help_outline',
  APPROVED: 'hourglass_top',
  ACTIVE: 'check_circle',
  REJECTED: 'cancel',
  CANCELLED: 'block',
  EXPIRED: 'history',
};

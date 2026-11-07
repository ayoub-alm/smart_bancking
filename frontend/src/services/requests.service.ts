import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../environments/environment';
import { DecisionRequestDto, DraftRequestDto, SubmitRequestDto } from '../dtos/request/request.request.dto';
import {
  ClientDetailResponseDto,
  ClientSummaryResponseDto,
  ConfirmationResponseDto,
  MeResponseDto,
  PageResponseDto,
  RequestDetailResponseDto,
  RequestSummaryResponseDto,
  RulesResponseDto,
} from '../dtos/response/request.response.dto';

/** Mutations always carry the version the user saw (If-Match) so stale screens are rejected (409). */
@Injectable({ providedIn: 'root' })
export class RequestsService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.baseUrl}/api/v1`;

  static newIdempotencyKey(): string {
    return crypto.randomUUID();
  }

  private versioned(version: number, idempotencyKey?: string): { headers: HttpHeaders } {
    let headers = new HttpHeaders({ 'If-Match': String(version) });
    if (idempotencyKey) {
      headers = headers.set('Idempotency-Key', idempotencyKey);
    }
    return { headers };
  }

  me(): Observable<MeResponseDto> {
    return this.http.get<MeResponseDto>(`${this.baseUrl}/me`);
  }

  rules(): Observable<RulesResponseDto> {
    return this.http.get<RulesResponseDto>(`${this.baseUrl}/rules`);
  }

  list(view: string, opts: { status?: string[]; q?: string; limit?: number; offset?: number } = {}) {
    let params = new HttpParams().set('view', view).set('limit', opts.limit ?? 25).set('offset', opts.offset ?? 0);
    (opts.status ?? []).forEach((s) => (params = params.append('status', s)));
    if (opts.q) {
      params = params.set('q', opts.q);
    }
    return this.http.get<PageResponseDto<RequestSummaryResponseDto>>(`${this.baseUrl}/requests`, { params });
  }

  clients(view: string, opts: { q?: string; dossier?: 'complete' | 'incomplete' } = {}) {
    let params = new HttpParams().set('view', view);
    if (opts.q) params = params.set('q', opts.q);
    if (opts.dossier) params = params.set('dossier', opts.dossier);
    return this.http.get<PageResponseDto<ClientSummaryResponseDto>>(`${this.baseUrl}/clients`, { params });
  }

  client(id: string, view: string): Observable<ClientDetailResponseDto> {
    return this.http.get<ClientDetailResponseDto>(`${this.baseUrl}/clients/${id}`, { params: { view } });
  }

  get(id: string): Observable<RequestDetailResponseDto> {
    return this.http.get<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}`);
  }

  createDraft(body: DraftRequestDto, idempotencyKey: string): Observable<RequestSummaryResponseDto> {
    return this.http.post<RequestSummaryResponseDto>(`${this.baseUrl}/requests`, body, {
      headers: new HttpHeaders({ 'Idempotency-Key': idempotencyKey }),
    });
  }

  update(id: string, version: number, body: DraftRequestDto): Observable<RequestDetailResponseDto> {
    return this.http.patch<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}`, body, this.versioned(version));
  }

  uploadDocument(id: string, version: number, file: File): Observable<RequestDetailResponseDto> {
    const form = new FormData();
    form.append('file', file);
    return this.http.post<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}/documents`, form, this.versioned(version));
  }

  prepareConfirmation(id: string): Observable<ConfirmationResponseDto> {
    return this.http.post<ConfirmationResponseDto>(`${this.baseUrl}/requests/${id}/confirmations`, {});
  }

  submit(id: string, version: number, body: SubmitRequestDto, idempotencyKey: string): Observable<RequestSummaryResponseDto> {
    return this.http.post<RequestSummaryResponseDto>(
      `${this.baseUrl}/requests/${id}/submit`,
      body,
      this.versioned(version, idempotencyKey),
    );
  }

  cancel(id: string, version: number, reason: string | null): Observable<RequestDetailResponseDto> {
    return this.http.post<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}/cancel`, { reason }, this.versioned(version));
  }

  decide(id: string, version: number, body: DecisionRequestDto): Observable<RequestDetailResponseDto> {
    return this.http.post<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}/decisions`, body, this.versioned(version));
  }

  retryActivation(id: string, version: number): Observable<RequestDetailResponseDto> {
    return this.http.post<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}/activation/retry`, {}, this.versioned(version));
  }

  demoExpireNow(id: string): Observable<RequestDetailResponseDto> {
    return this.http.post<RequestDetailResponseDto>(`${this.baseUrl}/requests/${id}/demo/expire-now`, {});
  }
}

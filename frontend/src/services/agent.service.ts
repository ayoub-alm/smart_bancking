import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../environments/environment';
import { ChatHistoryItemDto } from '../dtos/request/request.request.dto';
import { AgentChatResponseDto, AgentHealthResponseDto } from '../dtos/response/agent.response.dto';

/** The browser only talks to our API; the LLM key and provider stay server-side. */
@Injectable({ providedIn: 'root' })
export class AgentService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.baseUrl}/api/v1/agent`;

  health(): Observable<AgentHealthResponseDto> {
    return this.http.get<AgentHealthResponseDto>(`${this.baseUrl}/health`);
  }

  chat(message: string, history: ChatHistoryItemDto[]): Observable<AgentChatResponseDto> {
    return this.http.post<AgentChatResponseDto>(`${this.baseUrl}/chat`, { message, history });
  }
}

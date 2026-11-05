import { Injectable } from '@angular/core';
import { Subject } from 'rxjs';

/** Lets the AI chat tell open pages that a request changed (e.g. a draft was prepared). */
@Injectable({ providedIn: 'root' })
export class RequestEventsService {
  readonly changed$ = new Subject<string | null>();

  notify(requestId: string | null = null): void {
    this.changed$.next(requestId);
  }
}

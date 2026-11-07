import { Injectable, inject } from '@angular/core';
import { BreakpointObserver } from '@angular/cdk/layout';
import { toSignal } from '@angular/core/rxjs-interop';
import { map } from 'rxjs';

/** Responsive breakpoints (aligned with Bootstrap) exposed as signals. */
@Injectable({ providedIn: 'root' })
export class LayoutService {
  private readonly observer = inject(BreakpointObserver);

  private watch(query: string) {
    return toSignal(this.observer.observe(query).pipe(map((s) => s.matches)), {
      initialValue: this.observer.isMatched(query),
    });
  }

  /** < 992px (below Bootstrap "lg"): navigation becomes an overlay drawer. */
  readonly isCompact = this.watch('(max-width: 991.98px)');
  /** < 576px (phones): fewer table columns, full-screen chat panel. */
  readonly isPhone = this.watch('(max-width: 575.98px)');
}

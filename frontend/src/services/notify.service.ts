import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ProblemDto } from '../dtos/response/request.response.dto';

/** Snackbar notifications + RFC 7807 problem parsing. */
@Injectable({ providedIn: 'root' })
export class NotifyService {
  private readonly snackBar = inject(MatSnackBar);

  success(message: string): void {
    this.snackBar.open(message, 'Fermer', { duration: 3000, panelClass: 'snackbar-success' });
  }

  warning(message: string): void {
    this.snackBar.open(message, 'Fermer', { duration: 5000, panelClass: 'snackbar-warning' });
  }

  error(err: unknown): ProblemDto | null {
    const problem = NotifyService.problem(err);
    const message = problem
      ? [problem.detail, ...(problem.errors ?? []).map((e) => e.message)].join(' ')
      : 'Erreur inattendue, réessayez.';
    this.snackBar.open(message, 'Fermer', { duration: 6000, panelClass: 'snackbar-error' });
    return problem;
  }

  static problem(err: unknown): ProblemDto | null {
    if (err instanceof HttpErrorResponse && err.error && typeof err.error === 'object' && 'code' in err.error) {
      return err.error as ProblemDto;
    }
    return null;
  }
}

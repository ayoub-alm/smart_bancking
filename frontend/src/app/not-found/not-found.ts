import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

@Component({
  selector: 'app-not-found',
  imports: [RouterLink, MatButtonModule, MatIconModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="container-fluid bg-white h-100 rounded-4 mat-elevation-z2 d-flex flex-column align-items-center justify-content-center p-5 text-secondary">
      <mat-icon class="mb-2 big-icon">{{ forbidden ? 'lock' : 'search_off' }}</mat-icon>
      <p>{{ forbidden ? 'Votre rôle ne donne pas accès à cette page.' : 'Page introuvable.' }}</p>
      <a mat-button routerLink="/">Retour à l'accueil</a>
    </div>
  `,
  styles: `.big-icon { font-size: 48px; width: 48px; height: 48px; }`,
})
export class NotFound {
  protected readonly forbidden = !!inject(ActivatedRoute).snapshot.data['forbidden'];
}

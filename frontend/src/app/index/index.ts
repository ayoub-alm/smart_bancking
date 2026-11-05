import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatListModule } from '@angular/material/list';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatMenuModule } from '@angular/material/menu';
import { TranslatePipe } from '@ngx-translate/core';
import { AuthService } from '../../services/auth.service';
import { LoadingService } from '../../services/loading.service';
import { AppRole } from '../../enums/request-status.enum';
import { AiChat } from '../utils/ai-chat/ai-chat';

interface MenuItem {
  name: string;
  icon: string;
  route: string;
  role: AppRole;
}

const MENU: MenuItem[] = [
  { name: 'MENU.CLIENT', icon: 'account_balance_wallet', route: '/client', role: AppRole.CLIENT },
  { name: 'MENU.ADVISOR', icon: 'folder_shared', route: '/advisor', role: AppRole.ADVISOR },
  { name: 'MENU.SUPERVISOR', icon: 'verified_user', route: '/supervisor', role: AppRole.SUPERVISOR },
];

const ROLE_LABELS: Record<string, string> = { client: 'Client', advisor: 'Conseiller', supervisor: 'Superviseur' };

/** Application shell: same structure as MA_CRM IndexComponent (left nav, icon rail, toolbar, AI drawer). */
@Component({
  selector: 'app-index',
  imports: [
    RouterOutlet, RouterLink, RouterLinkActive, TranslatePipe, MatSidenavModule, MatToolbarModule, MatListModule,
    MatIconModule, MatButtonModule, MatTooltipModule, MatProgressBarModule, MatMenuModule, AiChat,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './index.html',
  styleUrl: './index.css',
})
export class Index {
  protected readonly auth = inject(AuthService);
  protected readonly loading = inject(LoadingService).loading;

  protected readonly menuItems = computed(() => MENU.filter((i) => this.auth.roles().includes(i.role)));
  protected readonly isClient = computed(() => this.auth.roles().includes(AppRole.CLIENT));
  protected readonly roleLabel = computed(() => this.auth.roles().map((r) => ROLE_LABELS[r]).join(' · '));

  protected logout(): void {
    this.auth.logout();
  }
}

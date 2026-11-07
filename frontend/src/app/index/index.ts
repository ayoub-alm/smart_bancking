import { ChangeDetectionStrategy, Component, computed, inject, linkedSignal, signal } from '@angular/core';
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
import { LayoutService } from '../../services/layout.service';
import { AppRole } from '../../enums/request-status.enum';
import { AiChat } from '../utils/ai-chat/ai-chat';

interface MenuItem {
  name: string;
  icon: string;
  route: string;
  role: AppRole;
  /** exact match: '/advisor' must not stay active on '/advisor/clients' */
  exact?: boolean;
}

interface MenuSection {
  title: string;
  role: AppRole;
  items: MenuItem[];
}

const SECTIONS: MenuSection[] = [
  {
    title: 'MENU.SECTION_CLIENT',
    role: AppRole.CLIENT,
    items: [{ name: 'MENU.CLIENT', icon: 'account_balance_wallet', route: '/client', role: AppRole.CLIENT }],
  },
  {
    title: 'MENU.SECTION_ADVISOR',
    role: AppRole.ADVISOR,
    items: [
      { name: 'MENU.ADVISOR', icon: 'folder_shared', route: '/advisor', role: AppRole.ADVISOR, exact: true },
      { name: 'MENU.ADVISOR_CLIENTS', icon: 'groups', route: '/advisor/clients', role: AppRole.ADVISOR },
    ],
  },
  {
    title: 'MENU.SECTION_SUPERVISOR',
    role: AppRole.SUPERVISOR,
    items: [
      { name: 'MENU.SUPERVISOR', icon: 'verified_user', route: '/supervisor', role: AppRole.SUPERVISOR, exact: true },
      { name: 'MENU.SUPERVISOR_CLIENTS', icon: 'diversity_3', route: '/supervisor/clients', role: AppRole.SUPERVISOR },
    ],
  },
];

const ROLE_LABELS: Record<string, string> = { client: 'Client', advisor: 'Conseiller', supervisor: 'Superviseur' };

/** Application shell (MA_CRM IndexComponent structure): responsive left nav, icon rail, toolbar, floating AI assistant. */
@Component({
  selector: 'app-index',
  imports: [
    RouterOutlet, RouterLink, RouterLinkActive, TranslatePipe, MatSidenavModule, MatToolbarModule, MatListModule,
    MatIconModule, MatButtonModule, MatTooltipModule, MatProgressBarModule, MatMenuModule, AiChat,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown.escape)': 'chatOpen.set(false)' },
  templateUrl: './index.html',
  styleUrl: './index.css',
})
export class Index {
  protected readonly auth = inject(AuthService);
  protected readonly loading = inject(LoadingService).loading;
  protected readonly compact = inject(LayoutService).isCompact;

  protected readonly sections = computed(() => SECTIONS.filter((s) => this.auth.roles().includes(s.role)));
  protected readonly menuItems = computed(() => this.sections().flatMap((s) => s.items));
  protected readonly isClient = computed(() => this.auth.roles().includes(AppRole.CLIENT));
  protected readonly roleLabel = computed(() => this.auth.roles().map((r) => ROLE_LABELS[r]).join(' · '));

  /** Side menu: open by default on desktop, closed (overlay) on tablets and phones. */
  protected readonly menuOpen = linkedSignal(() => !this.compact());
  protected readonly chatOpen = signal(false);

  /** On small screens the overlay menu closes once a destination is chosen. */
  protected onNavigate(): void {
    if (this.compact()) this.menuOpen.set(false);
  }

  protected logout(): void {
    this.auth.logout();
  }
}

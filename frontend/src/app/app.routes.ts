import { inject } from '@angular/core';
import { Router, Routes } from '@angular/router';
import { AuthService } from '../services/auth.service';
import { AppRole } from '../enums/request-status.enum';
import { roleGuard } from './guards/role.guard';
import { Index } from './index/index';

/** Landing page depends on the role carried by the Keycloak token. */
const homeRedirect = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.hasRole(AppRole.CLIENT)) return router.parseUrl('/client');
  if (auth.hasRole(AppRole.ADVISOR)) return router.parseUrl('/advisor');
  if (auth.hasRole(AppRole.SUPERVISOR)) return router.parseUrl('/supervisor');
  return router.parseUrl('/forbidden');
};

export const routes: Routes = [
  {
    path: '',
    component: Index,
    children: [
      { path: '', pathMatch: 'full', canActivate: [homeRedirect], children: [] },
      {
        path: 'client',
        canActivate: [roleGuard(AppRole.CLIENT)],
        loadComponent: () => import('./client/client-home/client-home').then((m) => m.ClientHome),
      },
      {
        path: 'advisor',
        canActivate: [roleGuard(AppRole.ADVISOR)],
        data: { view: AppRole.ADVISOR },
        loadComponent: () => import('./requests/request-queue/request-queue').then((m) => m.RequestQueue),
      },
      {
        path: 'supervisor',
        canActivate: [roleGuard(AppRole.SUPERVISOR)],
        data: { view: AppRole.SUPERVISOR },
        loadComponent: () => import('./requests/request-queue/request-queue').then((m) => m.RequestQueue),
      },
      {
        path: 'advisor/clients',
        canActivate: [roleGuard(AppRole.ADVISOR)],
        data: { view: AppRole.ADVISOR },
        loadComponent: () => import('./clients/client-list/client-list').then((m) => m.ClientList),
      },
      {
        path: 'advisor/clients/:id',
        canActivate: [roleGuard(AppRole.ADVISOR)],
        data: { view: AppRole.ADVISOR },
        loadComponent: () => import('./clients/client-detail/client-detail').then((m) => m.ClientDetail),
      },
      {
        path: 'supervisor/clients',
        canActivate: [roleGuard(AppRole.SUPERVISOR)],
        data: { view: AppRole.SUPERVISOR },
        loadComponent: () => import('./clients/client-list/client-list').then((m) => m.ClientList),
      },
      {
        path: 'supervisor/clients/:id',
        canActivate: [roleGuard(AppRole.SUPERVISOR)],
        data: { view: AppRole.SUPERVISOR },
        loadComponent: () => import('./clients/client-detail/client-detail').then((m) => m.ClientDetail),
      },
      {
        path: 'requests/:id',
        loadComponent: () => import('./requests/request-detail/request-detail').then((m) => m.RequestDetail),
      },
      {
        path: 'forbidden',
        data: { forbidden: true },
        loadComponent: () => import('./not-found/not-found').then((m) => m.NotFound),
      },
      { path: '**', loadComponent: () => import('./not-found/not-found').then((m) => m.NotFound) },
    ],
  },
];

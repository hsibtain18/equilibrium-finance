import { Routes } from '@angular/router';

import { authGuard, guestGuard } from './core/guards/auth.guard';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'home' },
  {
    path: 'auth/login',
    canActivate: [guestGuard],
    loadComponent: () =>
      import('./features/auth/login/login.component').then((m) => m.LoginComponent),
  },
  {
    path: 'auth/register',
    canActivate: [guestGuard],
    loadComponent: () =>
      import('./features/auth/register/register.component').then((m) => m.RegisterComponent),
  },
  {
    path: '',
    canActivate: [authGuard],
    loadComponent: () => import('./layout/shell/shell.component').then((m) => m.ShellComponent),
    children: [
      {
        path: 'home',
        loadComponent: () => import('./features/home/home.component').then((m) => m.HomeComponent),
      },
      {
        path: 'accounts',
        loadComponent: () =>
          import('./features/accounts/accounts-list/accounts-list.component').then(
            (m) => m.AccountsListComponent,
          ),
      },
      {
        path: 'accounts/new',
        loadComponent: () =>
          import('./features/accounts/account-create/account-create.component').then(
            (m) => m.AccountCreateComponent,
          ),
      },
      {
        path: 'expenses/new',
        loadComponent: () =>
          import('./features/transactions/expense-create/expense-create.component').then(
            (m) => m.ExpenseCreateComponent,
          ),
      },
      {
        path: 'transactions/new',
        loadComponent: () =>
          import('./features/transactions/transaction-create/transaction-create.component').then(
            (m) => m.TransactionCreateComponent,
          ),
      },
      {
        path: 'categories/new',
        loadComponent: () =>
          import('./features/categories/category-create/category-create.component').then(
            (m) => m.CategoryCreateComponent,
          ),
      },
    ],
  },
  { path: '**', redirectTo: 'home' },
];

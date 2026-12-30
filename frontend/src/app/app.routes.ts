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
    path: 'auth/social/callback',
    loadComponent: () =>
      import('./features/auth/social-callback/social-callback.component').then(
        (m) => m.SocialCallbackComponent,
      ),
  },
  {
    path: 'auth/forgot',
    canActivate: [guestGuard],
    loadComponent: () => import('./features/auth/forgot/forgot.component').then((m) => m.ForgotComponent),
  },
  {
    path: 'auth/verify',
    canActivate: [authGuard],
    loadComponent: () => import('./features/auth/verify/verify.component').then((m) => m.VerifyComponent),
  },
  {
    path: 'auth/setup',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/auth/setup/setup.component').then((m) => m.SetupComponent),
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
        path: 'import',
        loadComponent: () =>
          import('./features/statement-import/statement-import.component').then((m) => m.StatementImportComponent),
      },
      {
        path: 'transfers/new',
        loadComponent: () =>
          import('./features/transfers/transfer-create/transfer-create.component').then(
            (m) => m.TransferCreateComponent,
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
        path: 'expenses/:id/edit',
        loadComponent: () =>
          import('./features/transactions/expense-create/expense-create.component').then(
            (m) => m.ExpenseCreateComponent,
          ),
      },
      {
        path: 'expenses/ai',
        loadComponent: () =>
          import('./features/transactions/ai-expense/ai-expense.component').then(
            (m) => m.AiExpenseComponent,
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
        // The detail opens as a panel over the list, so going back keeps filters and scroll.
        path: 'transactions',
        loadComponent: () =>
          import('./features/transactions/transactions-list/transactions-list.component').then(
            (m) => m.TransactionsListComponent,
          ),
        children: [
          {
            path: ':id',
            loadComponent: () =>
              import('./features/transactions/transaction-detail/transaction-detail.component').then(
                (m) => m.TransactionDetailComponent,
              ),
          },
        ],
      },
      {
        path: 'groups/:id',
        loadComponent: () =>
          import('./features/groups/group-detail/group-detail.component').then(
            (m) => m.GroupDetailComponent,
          ),
      },
      {
        path: 'categories/new',
        loadComponent: () =>
          import('./features/categories/category-create/category-create.component').then(
            (m) => m.CategoryCreateComponent,
          ),
      },
      {
        path: 'friends',
        loadComponent: () =>
          import('./features/friends/friends.component').then((m) => m.FriendsComponent),
      },
      {
        path: 'friends/add',
        loadComponent: () =>
          import('./features/friends/add-friend/add-friend.component').then((m) => m.AddFriendComponent),
      },
      {
        path: 'friends/:id',
        loadComponent: () =>
          import('./features/friends/friend-detail/friend-detail.component').then(
            (m) => m.FriendDetailComponent,
          ),
      },
      {
        path: 'groups',
        loadComponent: () =>
          import('./features/groups/groups.component').then((m) => m.GroupsComponent),
      },
      {
        path: 'budgets',
        loadComponent: () =>
          import('./features/budgets/budgets.component').then((m) => m.BudgetsComponent),
      },
      {
        path: 'reports',
        loadComponent: () =>
          import('./features/reports/reports.component').then((m) => m.ReportsComponent),
      },
      {
        path: 'recurring',
        loadComponent: () =>
          import('./features/recurring/recurring.component').then((m) => m.RecurringComponent),
      },
      {
        path: 'more',
        loadComponent: () => import('./features/more/more.component').then((m) => m.MoreComponent),
      },
      {
        path: 'plan',
        loadComponent: () => import('./features/plan/plan.component').then((m) => m.PlanComponent),
      },
      {
        path: 'settings',
        loadComponent: () =>
          import('./features/settings/settings.component').then((m) => m.SettingsComponent),
      },
    ],
  },
  { path: '**', redirectTo: 'home' },
];

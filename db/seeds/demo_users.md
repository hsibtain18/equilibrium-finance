# Demo seed (`backend/scripts/seed.py`)

## Users

| Email | Password | Name |
|---|---|---|
| `demo@equilibrium.finance` | `EquilibriumDemo1!` | Demo User |
| `sara@equilibrium.finance` | `EquilibriumDemo1!` | Sara Khan |
| `ali@equilibrium.finance` | `EquilibriumDemo1!` | Ali Raza |

## Demo ledger (primary user)

Accounts: HBL Current, Cash, SadaPay, Meezan Credit  
Categories: Food, Transport, Shopping, Bills, Salary  
Transactions: sample income + expenses for the home feed

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
python scripts/seed.py
```

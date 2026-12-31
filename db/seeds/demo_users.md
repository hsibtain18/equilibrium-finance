# Demo seed (`backend/scripts/seed.py`)

## Users

| Email | Password | Name |
|---|---|---|
| `demo@usplit.app` | `UsplitDemo1!` | Demo User |
| `sara@usplit.app` | `UsplitDemo1!` | Sara Khan |
| `ali@usplit.app` | `UsplitDemo1!` | Ali Raza |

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

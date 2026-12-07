"""Conservative rolling spend guard for this repository, not provider billing."""
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path

WINDOW_DAYS=7
WINDOW_CNY=2.80
RUN_CNY=0.80

def allowance(root=Path('.'),now=None):
    now=now or datetime.now(timezone.utc)
    path=Path(root)/'data/automation-costs.json'
    rows=json.loads(path.read_text()).get('runs',[]) if path.exists() else []
    spent=0.0
    for row in rows:
        at=datetime.fromisoformat(row['at'].replace('Z','+00:00'))
        if at<=now-timedelta(days=WINDOW_DAYS):continue
        if 'budgetChargedCny' in row:spent+=row['budgetChargedCny'];continue
        cost=row.get('totalEstimatedCost',{})
        if cost.get('usageComplete'):spent+=cost['maximum']
        else:
            # Legacy missing usage is conservatively charged, never treated as free.
            reserved=row.get('usage',{}).get('reservedTokenBudget')
            spent+=max(cost.get('maximum',0),reserved*8/1_000_000 if reserved is not None else RUN_CNY)
    # Leave room for the bounded connectivity probe outside the extraction client.
    return round(max(0,min(RUN_CNY,WINDOW_CNY-spent)-0.001),8)

"""Durable, bounded catch-up scheduling. All timestamps are UTC."""
import json,os,shutil
from datetime import datetime,timedelta,timezone
from pathlib import Path
from .automation import read,write,run,budget_limits
from .model import Client,main as probe

MODES=('daily','weekly','monthly','near')
UTC=timezone.utc
def parse(value):return datetime.fromisoformat(value.replace('Z','+00:00'))
def slots(now):
    day=now.replace(hour=0,minute=0,second=0,microsecond=0)
    daily=day+timedelta(hours=2,minutes=17)
    if daily>now:daily-=timedelta(days=1)
    weekly=day-timedelta(days=(day.weekday()+1)%7)+timedelta(hours=3,minutes=37)
    if weekly>now:weekly-=timedelta(days=7)
    monthly=day.replace(day=1)+timedelta(hours=4,minutes=47)
    if monthly>now:monthly=(day.replace(day=1)-timedelta(days=1)).replace(day=1)+timedelta(hours=4,minutes=47)
    near=max(day+timedelta(days=d,hours=h,minutes=17) for d in [-1,0] for h in [8,14,20] if day+timedelta(days=d,hours=h,minutes=17)<=now)
    return dict(daily=daily,weekly=weekly,monthly=monthly,near=near)

def next_slot(mode,slot):
    if mode=='daily':return slot+timedelta(days=1)
    if mode=='weekly':return slot+timedelta(days=7)
    if mode=='near':return slot+timedelta(hours=12 if slot.hour==20 else 6)
    return (slot.replace(day=28)+timedelta(days=4)).replace(day=1)

def prepare(root=Path('.'),now=None):
    now=now or datetime.now(UTC);path=root/'data/scheduler-status.json'
    state=read(path) if path.exists() else {'schemaVersion':1,'tasks':{}}
    state.update(lastHeartbeatAt=now.isoformat(),runUrl=os.getenv('AUTOMATION_RUN_URL'))
    due=[]
    for mode,slot in slots(now).items():
        task=state['tasks'].get(mode,{})
        if task.get('slot')!=slot.isoformat():task={'slot':slot.isoformat(),'attempts':0,'status':'pending'}
        task['nextDueAt']=next_slot(mode,slot).isoformat()
        # A full daily check also covers an earlier near-deadline slot.
        daily=state['tasks'].get('daily',{})
        if mode=='near' and daily.get('status')=='completed' and parse(daily['slot'])>=slot:
            task.update(status='covered',completedAt=daily.get('completedAt'))
        if task['status'] not in ('completed','covered','exhausted'):
            retry=parse(task['startedAt'])+timedelta(hours=1) if task.get('startedAt') else now
            if now>=retry:
                if task['attempts']>=2:task['status']='exhausted'
                else:due.append(mode)
        state['tasks'][mode]=task
    from .budget import allowance
    available=allowance(root,now)
    state['budget']={'rollingDays':7,'limitCny':2.8,'perRunLimitCny':0.8,'availableCny':available}
    selected=next((mode for mode in MODES if mode in due),None) if available>=0.06 else None
    if selected:
        state['tasks'][selected].update(status='running',startedAt=now.isoformat(),attempts=state['tasks'][selected]['attempts']+1,runUrl=state['runUrl'])
    state['pendingModes']=[m for m in MODES if state['tasks'][m]['status'] not in ('completed','covered')]
    write(path,state)
    plan={'mode':selected,'slot':state['tasks'][selected]['slot'] if selected else None}
    write(root/'work/scheduler-plan.json',plan)
    return plan

def execute(root=Path('.'),runner=None,now=None):
    plan=read(root/'work/scheduler-plan.json');mode=plan['mode']
    if mode is None:print('No due task; no model request.');return True
    path=root/'data/scheduler-status.json';state=read(path);task=state['tasks'][mode]
    if task['slot']!=plan['slot'] or task['status']!='running':raise ValueError('Stale scheduler claim')
    try:
        if runner is None:
            # Remove old trial artifacts so cost accounting belongs to this invocation.
            for name in ['round-1.json','round-2.json','api-probe.json']:(root/'work'/name).unlink(missing_ok=True)
            probe()
            calls,tokens=budget_limits(mode)
            report=run(mode,root=root,model=Client(max_calls=calls,max_tokens=tokens))
        else:report=runner(mode)
        complete=not report.get('deferredMonthlySeries') if mode=='monthly' else report['coverage']['allAttempted'] and not report['coverage']['budgetDeferred']
        task.update(status='completed' if complete else 'retry',completedAt=(now or datetime.now(UTC)).isoformat(),coverage=report.get('coverage'),reviewItems=len(report.get('candidates',[])))
        if not complete and task['attempts']>=2:task['status']='exhausted'
        shutil.copyfile(root/'work/automation-review.json',root/f'work/scheduled-{mode}.json') if (root/'work/automation-review.json').exists() else None
        success=complete
    except Exception as exc:
        task.update(status='exhausted' if task['attempts']>=2 else 'retry',errorType=type(exc).__name__)
        print('::error::Scheduled task failed; see scheduler status and run logs.')
        success=False
    state['pendingModes']=[m for m,t in state['tasks'].items() if t['status'] not in ('completed','covered')]
    write(path,state);print(json.dumps({'mode':mode,'status':task['status'],'attempts':task['attempts']}))
    return success

if __name__=='__main__':raise SystemExit(0 if execute() else 1)

"""Versioned public-price estimates, never a claim about actual account debits."""
from urllib.parse import urlsplit

PRICE_SOURCE='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'
PRICE_CHECKED='2026-12-07'
# CNY per million tokens: cache hit, cache miss, output. No paid search tools used.
FLASH={'offPeak':(0.02,1.0,4.0),'peak':(0.04,2.0,8.0)}

def estimate(usage, *, official=True):
    if not official or usage.get('requestedModel')!='deepseek-flash':
        return {'available':False,'reason':'No verified pricing for this provider/model'}
    total=usage.get('inputTokens',0);out=usage.get('outputTokens',0)
    hit=usage.get('cacheHitTokens',0);miss=total-hit
    known=usage.get('cacheBreakdownComplete',False)
    # If cache information is absent, retain a conservative range rather than invent it.
    lower=(hit*FLASH['offPeak'][0]+miss*FLASH['offPeak'][1]+out*FLASH['offPeak'][2])/1_000_000 if known else (total*FLASH['offPeak'][0]+out*FLASH['offPeak'][2])/1_000_000
    upper=(hit*FLASH['peak'][0]+miss*FLASH['peak'][1]+out*FLASH['peak'][2])/1_000_000 if known else (total*FLASH['peak'][1]+out*FLASH['peak'][2])/1_000_000
    return {'available':True,'currency':'CNY','minimum':round(lower,8),'maximum':round(upper,8),
            'priceCheckedAt':PRICE_CHECKED,'priceSource':PRICE_SOURCE,
            'usageComplete':usage.get('reportedUsageCalls',0)==usage.get('calls',0),
            'basis':'Reported token usage, official peak/off-peak price range; not account billing. Failed requests without usage are excluded.',
            'cacheBreakdownComplete':known}

def record(root,report,total_series):
    from .automation import read,write
    target=root/'data/automation-costs.json'
    ledger=read(target) if target.exists() else {'schemaVersion':1,'runs':[],'nextFullQuery':None}
    usage=report['usage'];probe_path=root/'work/api-probe.json'
    probe=read(probe_path) if probe_path.exists() else None
    rounds=[]
    for name in ['round-1.json','round-2.json']:
        p=root/'work'/name
        if p.exists():rounds.append(read(p))
    # Record the current invocation once; trial rounds retain distinct timestamps.
    rows=[*rounds,report];unique={r['startedAt']:r for r in rows}
    for r in unique.values():
        checks=r['checks'];ids=set(r.get('selectedSeries',[]))
        issues=[c for c in checks if c.get('outcome') in ('model-or-evidence-failed','no-source','no-verifiable-edition','budget-deferred','fetched-without-model')]
        entry={'at':r['startedAt'],'mode':r['mode'],'seriesCount':len(ids),
               'allConferencesRequested':len(ids)==total_series,'incompleteChecks':len(issues),
               'fullAnalysisComplete':len(ids)==total_series and not issues,
               'confirmedEditions':r['confirmedEditions'],'coverage':r.get('coverage'),'usage':r['usage'],
               'connectivityProbe':probe if r==rows[0] else None,
               'runUrl':r.get('runUrl')}
        costs=[r['usage'].get('estimatedCost',{})]
        if entry['connectivityProbe']:costs.append(entry['connectivityProbe'].get('estimatedCost',{}))
        if all(c.get('available') for c in costs):
            entry['totalEstimatedCost']={'currency':'CNY','minimum':round(sum(c['minimum'] for c in costs),8),'maximum':round(sum(c['maximum'] for c in costs),8),'usageComplete':all(c['usageComplete'] for c in costs),'includesProbe':bool(entry['connectivityProbe'])}
        if 'budgetChargedCny' in r['usage']:
            entry['budgetChargedCny']=round(r['usage']['budgetChargedCny']+(entry['connectivityProbe'] or {}).get('budgetChargedCny',0),8)
        ledger['runs']=[entry,*[e for e in ledger['runs'] if e['at']!=entry['at']]][:500]
        if entry['allConferencesRequested'] and r['mode']=='daily' and ledger.get('nextFullQuery') is None:
            ledger['nextFullQuery']=entry
    write(target,ledger)

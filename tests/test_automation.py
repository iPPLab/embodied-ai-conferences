import copy,json,os,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from pipeline.automation import (run,near,choose_mode,normalize_editions,recheck,stats_candidates,extract_dates,coverage,budget_limits)
from pipeline.model import Client,ModelError,BudgetExceeded
from pipeline.plan import plan

NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)
class FakeClient:
 def __init__(self,value):self.value=value;self.calls=0
 def ask(self,*args,**kwargs):self.calls+=1;return copy.deepcopy(self.value)
 def usage(self):return {'calls':self.calls}

class AutomationTests(unittest.TestCase):
 def setUp(self):
  self.catalog=json.loads(Path('data/catalog.json').read_text());self.series=next(s for s in self.catalog['series'] if s['id']=='cvpr')
  self.old=copy.deepcopy(self.series['editions'][0]);self.row=copy.deepcopy(self.old)
  self.row.update(submissionProcess='direct',proofs=[{'source':'1','field':p['field'],'quote':p['quote']} for p in self.old['sourceProofs']])
  self.page={'id':'1','url':self.old['source'],'text':' '.join(p['quote'] for p in self.old['sourceProofs']),'html':''}
 def root(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=Path(temp.name);(root/'data').mkdir()
  for f in ['catalog.json','registry.json']:(root/'data'/f).write_text(Path('data',f).read_text())
  return root
 def test_schedule_and_near_boundaries(self):
  self.assertEqual(choose_mode('17 2 * * *'),'daily');self.assertEqual(choose_mode('37 3 * * 0'),'weekly');self.assertEqual(choose_mode('47 4 1 * *'),'monthly')
  self.assertTrue(near({'editions':[{'abstract':'2026-12-06T23:59:00-12:00'}]},NOW))
  self.assertFalse(near({'editions':[{'paper':'2026-12-01T23:59:00-12:00'}]},NOW))
  # AoE date-only deadline can still be open during the next UTC date.
  self.assertTrue(near({'editions':[{'paperDay':'2026-12-05'}]},NOW))
 def test_missing_rules_get_one_bounded_evidence_repair(self):
  good=copy.deepcopy(self.row);bad=copy.deepcopy(good);bad['proofs']=[p for p in bad['proofs'] if p['field']!='rules']
  class Sequence(FakeClient):
   def ask(self,*a,**k):self.calls+=1;return {'editions':[bad if self.calls==1 else good]}
  model=Sequence({});rows=extract_dates(model,[self.page],self.series,'2026-12-05')
  self.assertEqual(model.calls,2);self.assertEqual(rows[0]['entryKey'],'abstract')
 def test_full_scan_selects_all_and_does_not_change_scheduled_limits(self):
  config={'mode':'full','expiresAt':(NOW+timedelta(hours=1)).isoformat()}
  p=plan('push','','','',config,NOW)
  self.assertEqual(p['series'],'');self.assertEqual(p['mode'],'daily');self.assertEqual(p['fullScan'],'true')
  self.assertEqual(plan('schedule','17 2 * * *','','',config,NOW)['fullScan'],'false')
 def test_scheduled_date_budget_covers_full_scan_and_trial_can_be_disabled(self):
  config={'enabled':False,'mode':'full','expiresAt':(NOW+timedelta(hours=1)).isoformat()}
  self.assertEqual(plan('push','','','',config,NOW)['enabled'],'false')
  for cron in ['17 2 * * *','17 8,14,20 * * *','37 3 * * 0']:
   p=plan('schedule',cron,'','',config,NOW)
   self.assertEqual(p['enabled'],'true');self.assertEqual(p['maxCalls'],'64');self.assertEqual(p['maxTokens'],'3000000');self.assertEqual(p['fullScan'],'false')
  self.assertEqual(plan('schedule','17,47 * * * *','','',config,NOW)['mode'],'catchup')
  self.assertEqual(budget_limits('monthly'),(96,4000000));self.assertEqual(budget_limits('trial'),(4,240000))
 def test_coverage_distinguishes_complete_attempt_from_verified_data(self):
  c=coverage(['a','b','c'],[{'id':'a','outcome':'reconfirmed'},{'id':'b','outcome':'review-required'},{'id':'c','outcome':'model-or-evidence-failed'}])
  self.assertTrue(c['allAttempted']);self.assertFalse(c['allVerified']);self.assertEqual(c['failed'],1)
  self.assertFalse(coverage(['a','b'],[{'id':'a','outcome':'reconfirmed'}])['allAttempted'])
 def test_trial_expires_and_is_limited(self):
  config={'expiresAt':(NOW+timedelta(hours=1)).isoformat()}
  self.assertEqual(plan('push','','','',config,NOW)['series'],'corl,cvpr')
  self.assertEqual(plan('push','','','',config,NOW+timedelta(hours=2))['enabled'],'false')
  with self.assertRaises(ValueError):plan('workflow_dispatch','','daily','cvpr\nEVIL=1',config,NOW)
 def test_invalid_quotes_and_ratings_are_not_promoted(self):
  value={'editions':[copy.deepcopy(self.row)]};value['editions'][0]['rank']='A'
  editions=normalize_editions(value,[self.page],self.series,'2026-12-05');self.assertNotIn('rank',editions[0])
  value['editions'][0]['proofs'][0]['quote']='Fabricated CVPR 2027 quotation'
  with self.assertRaises(ValueError):normalize_editions(value,[self.page],self.series,'2026-12-05')
 def test_unchanged_facts_reconfirmed_changed_dates_reviewed(self):
  rows=normalize_editions({'editions':[self.row]},[self.page],self.series,'2026-12-05')
  applied,review=recheck(self.catalog,'cvpr',rows,NOW);self.assertEqual(applied,[2027]);self.assertEqual(review,[])
  current=next(s for s in self.catalog['series'] if s['id']=='cvpr')['editions'][0]
  self.assertEqual(current['abstractDay'],self.old['abstractDay']);self.assertEqual(current['verificationMethod'],'automated-source-check')
  changed=copy.deepcopy(rows);changed[0]['paperDay']='2026-11-12';before=copy.deepcopy(self.catalog)
  applied,review=recheck(self.catalog,'cvpr',changed,NOW)
  self.assertEqual(applied,[]);self.assertEqual(review[0]['reason'],'date-change');self.assertEqual(before,self.catalog)
 def test_two_rounds_cache_then_force_real_inference(self):
  root=self.root();client=FakeClient({'editions':[self.row]})
  fetcher=lambda *args,**kwargs:copy.deepcopy(self.page)
  run('trial',series_ids=['cvpr'],model=client,fetcher=fetcher,root=root,now=NOW)
  self.assertEqual(client.calls,1)
  run('trial',series_ids=['cvpr'],model=client,fetcher=fetcher,root=root,now=NOW+timedelta(minutes=5))
  self.assertEqual(client.calls,1)
  run('trial',series_ids=['cvpr'],model=client,fetcher=fetcher,root=root,now=NOW+timedelta(minutes=10),force=True)
  self.assertEqual(client.calls,2)
  saved=json.loads((root/'data/catalog.json').read_text());self.assertEqual(saved['revision'],self.catalog['revision']+3)
 def test_source_failure_preserves_catalog_bytes_and_success_timestamp(self):
  root=self.root();original=(root/'data/catalog.json').read_bytes()
  (root/'data/automation-status.json').write_text(json.dumps({'lastSuccessfulCheckAt':'2026-12-01T00:00:00+00:00'}))
  def fail(*args,**kwargs):raise RuntimeError('network failure')
  run('trial',series_ids=['cvpr'],model=FakeClient({}),fetcher=fail,root=root,now=NOW)
  self.assertEqual((root/'data/catalog.json').read_bytes(),original)
  status=json.loads((root/'data/automation-status.json').read_text());self.assertEqual(status['lastSuccessfulCheckAt'],'2026-12-01T00:00:00+00:00');self.assertEqual(status['outcome'],'failed')
 def test_empty_near_check_is_noop_and_preserves_catalog_and_last_success(self):
  root=self.root();original=(root/'data/catalog.json').read_bytes()
  previous='2026-12-01T00:00:00+00:00'
  (root/'data/automation-status.json').write_text(json.dumps({'lastSuccessfulCheckAt':previous}))
  def unexpected(*args,**kwargs):raise AssertionError('Empty selection must not fetch')
  client=FakeClient({})
  with patch('pipeline.automation.near',return_value=False):
   run('near',model=client,fetcher=unexpected,root=root,now=NOW)
  status=json.loads((root/'data/automation-status.json').read_text())
  self.assertEqual(status['outcome'],'no-op');self.assertEqual(status['coverage']['requested'],0)
  self.assertEqual(status['lastSuccessfulCheckAt'],previous)
  self.assertEqual((root/'data/catalog.json').read_bytes(),original)
  self.assertEqual(client.calls,0)
 def test_invalid_model_output_preserves_catalog(self):
  root=self.root();original=(root/'data/catalog.json').read_bytes()
  run('trial',series_ids=['cvpr'],model=FakeClient({'editions':[{'year':2099}]}),fetcher=lambda *a,**k:copy.deepcopy(self.page),root=root,now=NOW)
  self.assertEqual((root/'data/catalog.json').read_bytes(),original)
 def test_monthly_budget_deferral_resumes_on_daily_check(self):
  root=self.root();(root/'data/preferences.json').write_text(json.dumps({'series':{'cvpr':[]}}))
  (root/'data/acceptance.json').write_text(json.dumps({'cvpr':[{'year':2026,'source':self.old['source']}]}))
  class Exhausted(FakeClient):
   def ask(self,*args,**kwargs):raise BudgetExceeded('budget')
  report=run('monthly',series_ids=['cvpr'],model=Exhausted({}),fetcher=lambda *a,**k:copy.deepcopy(self.page),root=root,now=NOW)
  self.assertEqual(report['deferredMonthlySeries'],['cvpr'])
  self.assertIn('budget-deferred',[x['outcome'] for x in report['checks']])
  with patch('pipeline.automation.refresh_research',return_value=True) as refresh:
   report=run('daily',series_ids=['cvpr'],model=FakeClient({'editions':[self.row]}),fetcher=lambda *a,**k:copy.deepcopy(self.page),root=root,now=NOW+timedelta(days=1))
   self.assertEqual(refresh.call_args.kwargs['monthly'],True)
  self.assertEqual(report['deferredMonthlySeries'],[])
 def test_monthly_coverage_counts_research_and_budget_deferral(self):
  root=self.root()
  def deferred(root,r,report,*args,**kwargs):
   report['checks'].append({'id':r['id'],'kind':'statistics','outcome':'budget-deferred'})
   return False
  with patch('pipeline.automation.refresh_research',side_effect=deferred):
   report=run('monthly',series_ids=['cvpr'],model=FakeClient({}),root=root,now=NOW)
  self.assertEqual(report['coverage']['processed'],1)
  self.assertTrue(report['coverage']['allAttempted'])
  self.assertEqual(report['coverage']['budgetDeferred'],1)
  self.assertFalse(report['coverage']['allVerified'])
 def test_daily_recovers_monthly_backlog_without_actions_cache(self):
  root=self.root()
  (root/'data/automation-status.json').write_text(json.dumps({'deferredMonthlySeries':['cvpr']}))
  (root/'work').mkdir()
  (root/'work/automation-cache.json').write_text(json.dumps({'_monthlyPending':[]}))
  with patch('pipeline.automation.refresh_research',return_value=True) as refresh:
   report=run('daily',series_ids=['cvpr'],model=FakeClient({'editions':[self.row]}),fetcher=lambda *a,**k:copy.deepcopy(self.page),root=root,now=NOW)
  refresh.assert_called_once()
  self.assertEqual(report['deferredMonthlySeries'],[])
 def test_statistics_require_literal_counts(self):
  page={'id':'1','url':'https://cvpr.thecvf.com/','text':'CVPR 2025 received 100 submissions and accepted 25 papers.'}
  row={'year':2025,'submitted':100,'accepted':25,'rate':None,'proofs':[{'source':'1','quote':page['text']}]}
  self.assertEqual(len(stats_candidates({'statistics':[row]},[page],[2025])),1)
  row['accepted']=26
  with self.assertRaises(ValueError):stats_candidates({'statistics':[row]},[page],[2025])

class ClientTests(unittest.TestCase):
 @patch.dict(os.environ,{'DEEPSEEK_API_KEY':'synthetic-test-key'},clear=True)
 def test_http_error_redaction_and_no_unbounded_retries(self):
  class Opener:
   def open(self,*args,**kwargs):raise HTTPError('https://api.deepseek.com/',401,'private body',{},None)
  c=Client(max_calls=1,max_tokens=2000,opener=Opener())
  with self.assertRaisesRegex(ModelError,'API HTTP 401'):c.ask('JSON',{},output_tokens=64)
  self.assertEqual(c.calls,1)
  with self.assertRaises(BudgetExceeded):c.ask('JSON',{},output_tokens=64)
 @patch.dict(os.environ,{'DEEPSEEK_API_KEY':'synthetic-test-key'},clear=True)
 def test_budget_checked_before_request(self):
  c=Client(max_tokens=500)
  with self.assertRaises(BudgetExceeded):c.ask('JSON',{'text':'x'*1000},output_tokens=64)
  self.assertEqual(c.calls,0)
 @patch.dict(os.environ,{'DEEPSEEK_API_KEY':'synthetic-test-key','DEEPSEEK_BASE_URL':'http://example.com'},clear=True)
 def test_reject_insecure_endpoint(self):
  with self.assertRaises(ModelError):Client()
if __name__=='__main__':unittest.main()

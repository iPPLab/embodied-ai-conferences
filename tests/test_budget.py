import json,os,tempfile,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from urllib.error import HTTPError
from pipeline.budget import allowance
from pipeline.model import Client,BudgetExceeded,ModelError
from pipeline.scheduler import prepare

NOW=datetime(2026,12,7,tzinfo=timezone.utc)
class BudgetTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  (self.root/'data').mkdir()
 def ledger(self,rows):
  (self.root/'data/automation-costs.json').write_text(json.dumps({'runs':rows}))
 def test_rolling_window_and_per_run_limit(self):
  self.assertAlmostEqual(allowance(self.root,NOW),.799)
  self.ledger([{'at':NOW.isoformat(),'budgetChargedCny':2.5},{'at':(NOW-timedelta(days=7)).isoformat(),'budgetChargedCny':5}])
  self.assertAlmostEqual(allowance(self.root,NOW),.299)
 def test_legacy_complete_cost_uses_peak_bound(self):
  self.ledger([{'at':NOW.isoformat(),'totalEstimatedCost':{'minimum':1,'maximum':2.6,'usageComplete':True}}])
  self.assertAlmostEqual(allowance(self.root,NOW),.199)
 def test_missing_usage_is_not_free(self):
  self.ledger([{'at':NOW.isoformat(),'usage':{'reservedTokenBudget':400000}}])
  self.assertEqual(allowance(self.root,NOW),0)
 def test_budget_pause_does_not_consume_retry(self):
  self.ledger([{'at':NOW.isoformat(),'budgetChargedCny':2.8}])
  self.assertIsNone(prepare(self.root,NOW)['mode'])
  state=json.loads((self.root/'data/scheduler-status.json').read_text())
  self.assertTrue(all(t['attempts']==0 for t in state['tasks'].values()))
  self.assertIsNotNone(prepare(self.root,NOW+timedelta(days=7))['mode'])

@patch.dict(os.environ,{'DEEPSEEK_API_KEY':'synthetic','DEEPSEEK_BASE_URL':'https://api.deepseek.com','DEEPSEEK_MODEL':'deepseek-flash'})
class ClientBudgetTests(unittest.TestCase):
 def test_reject_before_network_request(self):
  class Never:
   def open(self,*a,**kw):raise AssertionError('Must not request')
  c=Client(opener=Never(),max_cost=.001)
  with self.assertRaises(BudgetExceeded):c.ask('JSON',{},output_tokens=6000)
  self.assertEqual(c.calls,0)
 def test_success_releases_unused_reservation(self):
  class Response:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self,*args):return json.dumps({'usage':{'prompt_tokens':20,'completion_tokens':5,'prompt_cache_hit_tokens':0},'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}).encode()
  class Opener:
   def open(self,*a,**kw):return Response()
  c=Client(opener=Opener(),max_cost=.06)
  for _ in range(3):c.ask('JSON',{},output_tokens=6000)
  self.assertAlmostEqual(c.usage()['budgetChargedCny'],.00024)
 def test_failed_request_keeps_reservation(self):
  class Failed:
   def open(self,*a,**kw):raise HTTPError('https://api.deepseek.com/',500,'',{},None)
  c=Client(opener=Failed(),max_cost=.06)
  with self.assertRaises(ModelError):c.ask('JSON',{},output_tokens=6000)
  self.assertGreater(c.usage()['budgetChargedCny'],.048)
  with self.assertRaises(BudgetExceeded):c.ask('JSON',{},output_tokens=6000)
  self.assertEqual(c.calls,1)
if __name__=='__main__':unittest.main()

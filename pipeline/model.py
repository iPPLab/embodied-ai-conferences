"""Bounded DeepSeek JSON client. Credentials exist only in the runner environment."""
import json, os, ssl, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from .costs import estimate

class ModelError(RuntimeError): pass
class BudgetExceeded(ModelError): pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ModelError('API redirects are not permitted')

class Client:
    def __init__(self, *, max_calls=12, max_tokens=120000, opener=None, max_cost=None):
        self.key=os.environ.get('DEEPSEEK_API_KEY','').strip()
        if not self.key: raise ModelError('DEEPSEEK_API_KEY is not configured')
        self.base=os.environ.get('DEEPSEEK_BASE_URL','https://api.deepseek.com').rstrip('/')
        u=urlsplit(self.base)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ModelError('API base URL must be HTTPS without credentials or query parameters')
        self.model=os.environ.get('DEEPSEEK_MODEL','deepseek-flash')
        from .budget import allowance
        self.max_cost=allowance() if max_cost is None else max_cost
        self.budget_charged=0.0
        self.max_calls=max_calls; self.max_tokens=max_tokens; self.calls=0; self.reserved=0
        self.input_tokens=0; self.output_tokens=0; self.returned_model=None; self.reported_calls=0; self.cache_hit=0; self.cache_complete=True
        ctx=ssl.create_default_context()
        if Path('/etc/ssl/cert.pem').exists(): ctx.load_verify_locations('/etc/ssl/cert.pem')
        self.opener=opener or build_opener(HTTPSHandler(context=ctx),NoRedirect())

    def ask(self, instructions, context, *, output_tokens=6000):
        content=json.dumps(context,ensure_ascii=False)
        # UTF-8 bytes provide a conservative token reservation, including failed attempts.
        reserve=len((instructions+content).encode())+output_tokens+256
        if self.calls>=self.max_calls or self.reserved+reserve>self.max_tokens:
            raise BudgetExceeded('Per-run API budget reached; remaining work retained for next run')
        if self.model!='deepseek-flash' or urlsplit(self.base).hostname!='api.deepseek.com':
            raise BudgetExceeded('Verified model pricing required for automatic spending')
        money=((reserve-output_tokens)*2+output_tokens*8)/1_000_000
        if self.budget_charged+money>self.max_cost:
            raise BudgetExceeded('Rolling CNY budget reached; remaining work retained')
        payload={'model':self.model,'messages':[{'role':'system','content':instructions},
            {'role':'user','content':content}], 'response_format':{'type':'json_object'},
            'thinking':{'type':'disabled'},'max_tokens':output_tokens,'stream':False}
        request=Request(self.base+'/chat/completions',data=json.dumps(payload).encode(),
            headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'},method='POST')
        self.calls+=1; self.reserved+=reserve; self.budget_charged+=money
        try:
            with self.opener.open(request,timeout=90) as response:
                raw=response.read(2*1024*1024+1)
                if len(raw)>2*1024*1024: raise ModelError('API response exceeds size limit')
                result=json.loads(raw)
        except HTTPError as exc:
            # Never include response bodies, requests or credentials in diagnostics.
            raise ModelError(f'API HTTP {exc.code}') from None
        except (URLError,TimeoutError,OSError,json.JSONDecodeError):
            raise ModelError('API network, TLS, timeout or JSON response error') from None
        usage=result.get('usage',{})
        if 'prompt_tokens' in usage and 'completion_tokens' in usage:self.reported_calls+=1
        if 'prompt_tokens' in usage and 'completion_tokens' in usage:
            hit=usage.get('prompt_cache_hit_tokens',usage.get('prompt_tokens_details',{}).get('cached_tokens',0))
            actual=(hit*0.04+(usage['prompt_tokens']-hit)*2+usage['completion_tokens']*8)/1_000_000
            self.budget_charged+=actual-money
        cached=usage.get('prompt_cache_hit_tokens',usage.get('prompt_tokens_details',{}).get('cached_tokens'))
        if cached is None:self.cache_complete=False
        else:self.cache_hit+=cached
        self.input_tokens+=usage.get('prompt_tokens',0); self.output_tokens+=usage.get('completion_tokens',0)
        self.returned_model=result.get('model')
        try:
            choice=result['choices'][0]
            if choice.get('finish_reason')!='stop':raise ModelError('API output incomplete; no update applied')
            value=json.loads(choice['message']['content'])
            if not isinstance(value,dict):raise ValueError()
            return value
        except (KeyError,IndexError,TypeError,ValueError):
            raise ModelError('API returned an invalid JSON object') from None

    def usage(self):
        value={'calls':self.calls,'inputTokens':self.input_tokens,'outputTokens':self.output_tokens,
                'reservedTokenBudget':self.reserved,'requestedModel':self.model,'returnedModel':self.returned_model,'reportedUsageCalls':self.reported_calls,
                'cacheHitTokens':self.cache_hit,'cacheBreakdownComplete':self.cache_complete}
        value['budgetChargedCny']=round(self.budget_charged,8)
        value['budgetLimitCny']=self.max_cost
        value['estimatedCost']=estimate(value,official=urlsplit(self.base).hostname=='api.deepseek.com')
        return value

def main():
    client=Client(max_calls=1,max_tokens=2000)
    value=client.ask('Return JSON only.',{'task':'Return {"ok":true}.'},output_tokens=64)
    if value.get('ok') is not True: raise ModelError('Unexpected connectivity response')
    result={'connectivity':'passed',**client.usage()}
    Path('work').mkdir(exist_ok=True)
    Path('work/api-probe.json').write_text(json.dumps(result)+'\n')
    print(json.dumps(result))

if __name__=='__main__':
    try: main()
    except ModelError as exc: print(str(exc)); raise SystemExit(1)

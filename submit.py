"""Submit once through n8n. Paid AI requires explicit batch authorization."""
from __future__ import annotations
import argparse,json,time,uuid,sys
from client import load_input,request,ClientError

def main():
    p=argparse.ArgumentParser(description='Submit JSON/TXT through published n8n workflow.')
    p.add_argument('file',nargs='?');p.add_argument('--status');p.add_argument('--mode',choices=['offline','local_ai','hybrid']);p.add_argument('--budget',type=float);p.add_argument('--seconds',type=int,choices=[4,6,8]);p.add_argument('--batch-id');p.add_argument('--rights-confirmed',action='store_true');p.add_argument('--authorize-ai',action='store_true',help='Explicitly authorize AI charges for this batch (including text).');p.add_argument('--wait',action='store_true');p.add_argument('--wait-seconds',type=int,default=3600)
    a=p.parse_args()
    try:
        if a.status:
            bid=a.status;result=request(batch_id=bid)
        else:
            if not a.file:raise ClientError('Provide an input file or --status.')
            b=load_input(a.file)
            for k,v in [('mode',a.mode),('budget_usd',a.budget),('ai_seconds',a.seconds),('batch_id',a.batch_id)]:
                if v is not None:b[k]=v
            b.setdefault('mode','offline');b.setdefault('budget_usd',0)
            if b['mode']!='offline' and not (a.authorize_ai and a.budget is not None and a.budget>0 and a.batch_id and a.rights_confirmed and a.mode):
                raise ClientError('AI batches require explicit --mode, --budget, --batch-id, --rights-confirmed and --authorize-ai. Do not retry with a new ID.')
            if a.rights_confirmed:b['rights_confirmed']=True
            b.setdefault('batch_id','batch-'+uuid.uuid4().hex[:12]);bid=b['batch_id']
            print('Batch ID:',bid,'(save this ID before any retry)',flush=True)
            result=request(body=b)
        print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
        if a.wait:
            deadline=time.monotonic()+max(0,a.wait_seconds)
            while not result.get('done',False) and time.monotonic()<deadline:
                time.sleep(min(10,max(0,deadline-time.monotonic())));result=request(batch_id=bid);print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
            if not result.get('done',False):print('Wait limit reached. n8n owns execution; inspect with --status.',file=sys.stderr);return 2
    except (ClientError,ValueError,OSError) as e:print(str(e),file=sys.stderr);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())

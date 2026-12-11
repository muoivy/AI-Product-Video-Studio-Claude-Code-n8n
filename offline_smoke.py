"""Actual local render through worker API in a temporary database. No Docker or AI calls."""
import argparse,json,os,sys,tempfile,shutil,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',default='demo-output');a=p.parse_args();out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pvs-smoke-') as tmp:
        os.environ.update(PVS_DATA_DIR=tmp,STUDIO_TOKEN='offline-smoke-local-token',ENABLE_LLM='false',ENABLE_PAID_MEDIA='false',AI_PROVIDER='openai',TOTAL_ESTIMATE_CAP_USD='0')
        sys.path.insert(0,str(ROOT/'worker'))
        import app,renderer
        from fastapi.testclient import TestClient
        shutil.copytree(ROOT/'data'/'inbox'/'wallet',app.INBOX/'wallet')
        c=TestClient(app.APP);body=json.loads((ROOT/'examples'/'wallet.json').read_text());body.update(mode='offline',budget_usd=0)
        b=c.post('/batches',json=body,headers={'X-Studio-Token':os.environ['STUDIO_TOKEN']});b.raise_for_status();bid=b.json()['batch_id']
        for _ in range(20):
            b=c.get('/batches/'+bid,headers={'X-Studio-Token':os.environ['STUDIO_TOKEN']}).json()
            if b['done']:break
            j=c.get('/next').json()
            if j['has_job']:
                r=c.post('/step/'+j['stage'],json={'job_id':j['job_id']});r.raise_for_status();print(j['stage'],r.json()['status'],flush=True)
            else:time.sleep(.1)
        j=b['jobs'][0]
        if j['status']!='demo_complete' or b['reserved_estimate_usd']!=0:raise SystemExit(json.dumps(b,ensure_ascii=False))
        base=app.jobdir(j['job_id'])
        shutil.copyfile(app.DATA/j['output'],out/'wallet-demo.mp4')
        for name in ['product.json','script.json','timeline.json','manifest.json']:
            shutil.copyfile(base/name,out/name)
        if (base/'output'/'captions.srt').exists():shutil.copyfile(base/'output'/'captions.srt',out/'captions.srt')
        (out/'result.json').write_text(json.dumps({'status':j['status'],'reserved_estimate_usd':0,'metadata':renderer.probe(out/'wallet-demo.mp4'),'note':'Worker smoke only, not n8n or AI QA; local scene audio is silent.'},indent=2))
        print('Output:',out/'wallet-demo.mp4')
if __name__=='__main__':main()

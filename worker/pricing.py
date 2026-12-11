"""Pilot estimate catalog, USD micro-units. Not a provider invoice or billing cap."""
CATALOG_DATE = '2026-12-11'
RATE = {'image':40000,'video_second':50000,'analysis':20000,'image_qa':20000,'final_qa':20000,'final_qa_local':20000,'transcription':2000}

def quote(mode='hybrid',seconds=8,count=1,provider='openai',fallback=False):
    if mode not in ('offline','local_ai','hybrid') or seconds not in (4,6,8) or not 1<=count<=100 or provider not in ('openai','gemini'):
        raise ValueError('Invalid quote parameters')
    stages={}
    if mode!='offline':stages={'analysis':RATE['analysis'],'final_qa':RATE['final_qa']}
    if mode=='hybrid':
        stages.update(image=RATE['image'],image_qa=RATE['image_qa'],video=seconds*RATE['video_second'])
        if provider=='openai':stages['transcription']=RATE['transcription']
        if fallback:stages['final_qa_local']=RATE['final_qa_local']
    media=(stages.get('image',0)+stages.get('video',0))/1e6
    return {'catalog_date':CATALOG_DATE,'mode':mode,'provider':provider,'ai_seconds':seconds,'count':count,'stages_usd':{k:v/1e6 for k,v in stages.items()},'media_estimate_per_product':media,'reserved_estimate_per_product':sum(stages.values())/1e6,'reserved_estimate_total':sum(stages.values())*count/1e6,'includes_fallback_qa':fallback and mode=='hybrid','note':'Conservative local reservation, not actual provider billing. Excludes taxes, source API, electricity and subscription. No automatic media retry.'}

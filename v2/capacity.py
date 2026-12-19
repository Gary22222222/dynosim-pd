"""Necessary co-residency checks; passing does not guarantee scheduler batch coverage."""
import math

def extract_limits(info):
    states=info.get('internal_states') or []
    candidates=[info]+[s for s in states if isinstance(s,dict)]
    def read(*keys):
        for key in keys:
            for obj in candidates:
                value=obj.get(key)
                if isinstance(value,(int,float)) and value>0:return int(value)
        return None
    result={'attention_tokens':read('max_total_num_tokens','max_total_tokens'),'state_slots':read('max_mamba_cache_size'),'request_slots':read('effective_max_running_requests_per_dp','max_running_requests'),'chunk_tokens':read('chunked_prefill_size'),'context_tokens':read('context_length'),'page_size':read('page_size') or 1}
    if result['attention_tokens'] is None:raise ValueError('Actual attention capacity unavailable; refusing blind calibration')
    return result

def check(point,limits):
    b=point['batch'];prefill=point['kind']=='prefill'
    if prefill:
        if point['new_tokens']%b:raise ValueError('Nonintegral equal request lengths')
        length=point['prefix']+point['new_tokens']//b;output=1
    else:length=point['context'];output=2
    page=limits['page_size'];required=b*math.ceil((length+output)/page)*page
    reasons=[]
    if required>limits['attention_tokens']:reasons.append('attention_capacity_infeasible')
    if limits.get('state_slots') is not None and b>limits['state_slots']:reasons.append('state_capacity_infeasible')
    if limits.get('request_slots') is not None and b>limits['request_slots']:reasons.append('request_limit_infeasible')
    if limits.get('context_tokens') is not None and length+output>limits['context_tokens']:reasons.append('context_infeasible')
    return {'feasible_lower_bound':not reasons,'reasons':reasons,'requested_batch':b,'per_request_prompt_tokens':length,'required_attention_tokens_lower_bound':required,'attention_token_capacity':limits['attention_tokens'],'note':'No inter-request prefix sharing assumed; feasible means necessary bound only, not promised batch.'}
